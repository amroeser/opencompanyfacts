"""Strategy and risk-management analysis: are commodity and currency exposures covered? (Röser 2026, section 4.2.4)

1. Retrieval (RAG step): search the passages of the company's latest annual report for commodity and currency
   exposures and hedging language (English and German). Every passage is quoted with filing id and page.
2. Factors: the commodities and currencies the report mentions most (fallback: industry defaults), as monthly
   series. Commodities: World Bank Commodity Price Data ("Pink Sheet", USD, monthly averages). Currencies: ECB
   reference rates; cross rates are triangulated through the euro, e.g. USD per JPY = (USD per EUR) / (JPY per EUR).
   Commodity prices are converted into the share's trading currency the same way.
3. Regression: monthly log returns of the share (monthly average prices) on monthly log changes of each factor,
   last 60 months (at least 24): Pearson r with p-value per factor, then one multiple OLS regression with all
   factors (statsmodels). A factor significant at 5 % is flagged as a *possibly uncovered* risk.

Caveat from the dissertation: in case of good coverage there should be no significant relation between the
share price and the risk factor. Any significant correlation, regardless of magnitude, may point to a risk that
risk management does not fully cover, but it is a hint for further investigation, not proof. Market-wide
movements that affect both series (e.g. a recession) can also produce a correlation.
"""
from __future__ import annotations

import json
import math
import re
import time
from collections import Counter, defaultdict
from datetime import date

import numpy as np

from app.i18n import tl
from app.macro.sources import FX
from app.market_common import DATA

ALPHA = 0.05
MONTHS = 60
MIN_MONTHS = 24
CACHE = DATA / "reference" / "dss"

# commodity id (World Bank Pink Sheet id suffix) -> (label, regex of report terms, English + German)
COMMODITIES = {
    "brent": ("Crude oil (Brent)", r"\bcrude\b|\boil price|\bfuel\b|\bjet fuel|\brohöl|\bölpreis|\bkraftstoff"),
    "ngas_eu": ("Natural gas (Europe)", r"natural gas|\bgas price|\berdgas|\bgaspreis"),
    "coal_au": ("Coal", r"\bcoal\b|\bkohle\b"),
    "gold": ("Gold", r"\bgold\b"),
    "copper": ("Copper", r"\bcopper\b|\bkupfer"),
    "aluminum": ("Aluminium", r"\balumin(i)?um\b"),
    "iron_ore": ("Iron ore (steel input)", r"iron ore|\bsteel\b|\bstahl\b|\beisenerz"),
    "wheat": ("Wheat", r"\bwheat\b|\bweizen"),
    "maize": ("Maize", r"\bmaize\b|\bcorn\b"),
    "soybeans": ("Soybeans", r"\bsoy(bean)?s?\b|\bsoja"),
    "coffee": ("Coffee", r"\bcoffee\b|\bkaffee"),
    "cocoa": ("Cocoa", r"\bcocoa\b|\bkakao"),
}
COMMODITY_DE = {"brent": "Rohöl (Brent)", "ngas_eu": "Erdgas (Europa)", "coal_au": "Kohle", "gold": "Gold", "copper": "Kupfer",
                "aluminum": "Aluminium", "iron_ore": "Eisenerz (Vorprodukt für Stahl)", "wheat": "Weizen", "maize": "Mais",
                "soybeans": "Sojabohnen", "coffee": "Kaffee", "cocoa": "Kakao"}


def commodity_name(k: str) -> str:
    """A commodity's name in the request's language."""
    return tl(COMMODITIES[k][0], COMMODITY_DE.get(k, COMMODITIES[k][0]))


CURRENCIES = {
    "USD": r"\bUSD\b|U\.?S\.? dollar|US-Dollar",
    "GBP": r"\bGBP\b|pound sterling|britische[ns]? pfund",
    "CNY": r"\bCNY\b|\bRMB\b|renminbi|\byuan\b",
    "JPY": r"\bJPY\b|japanese yen|\byen\b",
    "CHF": r"\bCHF\b|swiss franc|schweizer franken",
    "EUR": r"\bEUR\b|\beuro\b",
    "SEK": r"\bSEK\b|swedish kron", "NOK": r"\bNOK\b|norwegian kron", "DKK": r"\bDKK\b|danish kron",
    "PLN": r"\bPLN\b|polish zloty|\bzloty", "CZK": r"\bCZK\b", "HUF": r"\bHUF\b", "RON": r"\bRON\b",
    "TRY": r"\bTRY\b|turkish lira", "BRL": r"\bBRL\b|brazilian real", "MXN": r"\bMXN\b|mexican peso",
    "INR": r"\bINR\b|indian rupee", "KRW": r"\bKRW\b|korean won", "ZAR": r"\bZAR\b|south african rand",
    "AUD": r"\bAUD\b|australian dollar", "CAD": r"\bCAD\b|canadian dollar",
    # the further quote currencies of the share prices (rates in app.macro.sources.FX); ILS and PHP by name only, as
    # the codes are ordinary words in some texts (French "ils", the PHP language)
    "HKD": r"\bHKD\b|hong kong dollar", "SGD": r"\bSGD\b|singapore dollar", "NZD": r"\bNZD\b|new zealand dollar",
    "ILS": r"israeli (?:new )?shekel|\bNIS\b", "ISK": r"\bISK\b|icelandic kr[oó]n", "IDR": r"\bIDR\b|indonesian rupiah",
    "MYR": r"\bMYR\b|malaysian ringgit|\bringgit\b", "THB": r"\bTHB\b|thai baht|\bbaht\b", "PHP": r"philippine peso",
}
HEDGE = r"hedg|derivative|forward contract|\bswaps?\b|\boptions?\b|absicherung|sicherungs|derivat|termingeschäft|devisentermin"
# fallback commodities by words in the industry label (when the report names none)
INDUSTRY_DEFAULTS = [
    (r"auto|vehicle|motor|fahrzeug", ["aluminum", "iron_ore", "copper"]),
    (r"airline|aviation|luftfahrt", ["brent"]),
    (r"chemic|chemie", ["brent", "ngas_eu"]),
    (r"oil|gas|petrol|energy|energie", ["brent", "ngas_eu"]),
    (r"mining|metal|steel|bergbau", ["iron_ore", "copper", "aluminum"]),
    (r"food|beverage|nahrung|getränk|confection", ["wheat", "cocoa", "coffee"]),
    (r"utilit|versorg|electric", ["ngas_eu", "coal_au"]),
]


def find_exposures(passages: list[dict], home_ccy: str) -> dict:
    """Count commodity / currency mentions in hedging-related passages and pick quotable evidence.

    `passages`: [{chunk_id, filing_id, page_from, content}]. Pure function (tested)."""
    com, cur = Counter(), Counter()
    quotes: list[dict] = []
    for p in passages:
        text = p["content"]
        low = text.lower()
        if not re.search(HEDGE, low):
            continue
        hits_c = {k: len(re.findall(rx, low)) for k, (_, rx) in COMMODITIES.items()}
        hits_x = {k: len(re.findall(rx, text if k != "EUR" else low, flags=re.I)) for k, rx in CURRENCIES.items()}
        hits_c = {k: v for k, v in hits_c.items() if v}
        hits_x = {k: v for k, v in hits_x.items() if v and k != home_ccy}
        com.update(hits_c)
        cur.update(hits_x)
        if hits_c or hits_x:
            m = re.search(HEDGE, low)
            start = max(0, m.start() - 160)
            snippet = re.sub(r"<!-- page \d+ -->", " ", text[start:start + 420])
            snippet = re.sub(r"\s+", " ", snippet).strip()
            quotes.append({"chunk_id": p.get("chunk_id"), "filing_id": p.get("filing_id"), "page": p.get("page_from"),
                           "text": ("…" if start else "") + snippet + "…", "factors": sorted([*hits_c, *hits_x]),
                           "weight": sum(hits_c.values()) + sum(hits_x.values())})
    quotes.sort(key=lambda q: -q["weight"])
    return {"commodities": dict(com.most_common()), "currencies": dict(cur.most_common()), "quotes": quotes[:8]}


def pick_factors(exposures: dict, industry: str | None, max_com: int = 3, max_ccy: int = 3) -> tuple[list[str], list[str], str]:
    com = [k for k, n in exposures["commodities"].items() if n >= 2][:max_com]
    basis = "report"
    if not com and industry:
        for rx, ids in INDUSTRY_DEFAULTS:
            if re.search(rx, industry, flags=re.I):
                com, basis = ids[:max_com], "industry default"
                break
    ccy = [k for k, n in exposures["currencies"].items() if n >= 2][:max_ccy]
    return com, ccy, basis


def monthly_mean(points: list[tuple[date, float]]) -> dict[date, float]:
    acc: dict[date, list[float]] = defaultdict(list)
    for d, v in points:
        if v is not None and v > 0:
            acc[date(d.year, d.month, 1)].append(float(v))
    return {k: sum(v) / len(v) for k, v in sorted(acc.items())}


def log_changes(series: dict[date, float]) -> dict[date, float]:
    ks = sorted(series)
    return {b: math.log(series[b] / series[a]) for a, b in zip(ks, ks[1:]) if _consecutive(a, b)}


def _consecutive(a: date, b: date) -> bool:
    return (b.year - a.year) * 12 + b.month - a.month == 1


def cross_rate(per_eur: dict[str, dict[date, float]], base: str, quote: str) -> dict[date, float]:
    """Units of `base` per one unit of `quote`, triangulated through EUR from 'X per EUR' series (EUR = 1)."""
    def get(ccy):
        return per_eur.get(ccy) if ccy != "EUR" else None
    b, q = get(base), get(quote)
    months = set(b or []) & set(q or []) if (b is not None and q is not None) else set(b or q or [])
    out = {}
    for m in months:
        bv = 1.0 if base == "EUR" else (b or {}).get(m)
        qv = 1.0 if quote == "EUR" else (q or {}).get(m)
        if bv and qv:
            out[m] = bv / qv
    return dict(sorted(out.items()))


def regress(stock: dict[date, float], factors: dict[str, dict[date, float]], months: int = MONTHS) -> dict:
    """Pearson r per factor and a multiple OLS of stock returns on all factor returns (common months only)."""
    from scipy import stats
    import statsmodels.api as sm

    common = sorted(set(stock).intersection(*[set(f) for f in factors.values()]) if factors else [])[-months:]
    if len(common) < MIN_MONTHS:
        return {"available": False, "reason": tl(f"needs {MIN_MONTHS} common months, found {len(common)}",
                                                 f"braucht {MIN_MONTHS} gemeinsame Monate, gefunden {len(common)}"),
                "months": len(common)}
    y = np.array([stock[m] for m in common])
    names = list(factors)
    X = np.column_stack([[factors[n][m] for m in common] for n in names])
    uni = {}
    for i, n in enumerate(names):
        r, p = stats.pearsonr(X[:, i], y)
        fit = sm.OLS(y, sm.add_constant(X[:, i])).fit()
        uni[n] = {"pearson_r": float(r), "p_value": float(p), "beta": float(fit.params[1]), "beta_p": float(fit.pvalues[1])}
    multi = sm.OLS(y, sm.add_constant(X)).fit()
    mult = {n: {"beta": float(multi.params[i + 1]), "p_value": float(multi.pvalues[i + 1])} for i, n in enumerate(names)}
    return {"available": True, "months": len(common), "from": common[0].isoformat(), "to": common[-1].isoformat(),
            "univariate": uni, "multiple": {"factors": mult, "r_squared": float(multi.rsquared),
                                            "adj_r_squared": float(multi.rsquared_adj), "alpha": float(multi.params[0])},
            "flags": {n: bool(uni[n]["p_value"] < ALPHA or mult[n]["p_value"] < ALPHA) for n in names}}


def _caveat() -> str:
    text = " ".join(__doc__.split("Caveat from the dissertation: ", 1)[1].split())
    return tl(text[0].upper() + text[1:],
              "Bei guter Absicherung sollte kein signifikanter Zusammenhang zwischen Aktienkurs und Risikofaktor bestehen. "
              "Jede signifikante Korrelation, gleich welcher Stärke, kann auf ein Risiko hinweisen, das das "
              "Risikomanagement nicht vollständig abdeckt; sie ist aber ein Hinweis für weitere Untersuchungen, kein "
              "Beweis. Marktweite Bewegungen, die beide Reihen betreffen (z. B. eine Rezession), können ebenfalls eine "
              "Korrelation erzeugen.")


# ---------------------------------------------------------------- data loading
def _series(conn, sid: str) -> list[tuple[date, float]]:
    return [(r["period"], float(r["value"])) for r in conn.execute(
        "select period, value from macro_observations where series_id = %s order by period", (sid,)).fetchall()]


def _pink_sheet(conn) -> dict[str, list[tuple[date, float]]]:
    """Commodity series from the macro module or, when not loaded there, our own cached download."""
    out = {k: _series(conn, f"wbcmo.{k}") for k in COMMODITIES}
    if all(out.values()):
        return out
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / "pinksheet.json"
    if not f.exists() or time.time() - f.stat().st_mtime > 7 * 86400:
        try:
            import httpx

            from app.macro.fetch import UA, get
            from app.macro.sources import fetch_cmo

            with httpx.Client(headers={"User-Agent": UA}, timeout=60, follow_redirects=True) as client:
                series = fetch_cmo(client, get, CACHE)
            f.write_text(json.dumps({s["id"].split(".", 1)[1]: [[d.isoformat(), v] for d, v in s["obs"]] for s in series}))
        except Exception:  # noqa: BLE001 - offline: use what we have
            if not f.exists():
                return out
    cached = json.loads(f.read_text())
    return {k: out[k] or [(date.fromisoformat(d), v) for d, v in cached.get(k, [])] for k in COMMODITIES}


def _per_eur(conn) -> dict[str, dict[date, float]]:
    rows = conn.execute(
        """select s.id, o.period, o.value from macro_series s join macro_observations o on o.series_id = s.id
           where s.id like 'ecb.fx_vs_eur.%%' or s.id = 'ecb.eurusd'""").fetchall()
    raw: dict[str, list[tuple[date, float]]] = defaultdict(list)
    for r in rows:
        ccy = "USD" if r["id"] == "ecb.eurusd" else None
        if not ccy:
            cc = r["id"].rsplit(".", 1)[1]
            ccy = None if cc == "US" else FX.get(cc)   # the table of the rate job (app.macro.sources.FX); USD: ecb.eurusd
        if ccy:
            raw[ccy].append((r["period"], float(r["value"])))
    return {k: monthly_mean(v) for k, v in raw.items()}


def latest_report_passages(conn, company_id: str) -> tuple[dict | None, list[dict]]:
    f = conn.execute(
        """select f.id::text, f.title, f.fiscal_year, t.code from filings f join filing_types t on t.id = f.filing_type_id
           where f.company_id = %s and t.code = 'AR' and exists (select 1 from filing_chunks ch where ch.filing_id = f.id)
           order by f.fiscal_year desc nulls last, f.released_at desc limit 1""", (company_id,)).fetchone()
    if not f:
        return None, []
    rows = conn.execute(
        """select id::text as chunk_id, filing_id::text, page_from, content from filing_chunks
           where filing_id = %s and content ~* %s order by ordinal""", (f["id"], HEDGE)).fetchall()
    return dict(f), [dict(r) for r in rows]


def analyse(conn, company_id: str, home_ccy: str | None, industry: str | None,
            stock_points: list[tuple[date, float]]) -> dict:
    report, passages = latest_report_passages(conn, company_id)
    home = home_ccy or "EUR"
    exposures = find_exposures(passages, home) if passages else {"commodities": {}, "currencies": {}, "quotes": []}
    com, ccy, basis = pick_factors(exposures, industry)
    out = {"report": report, "exposures": exposures, "factor_basis": basis, "home_currency": home,
           "caveat": _caveat()}
    if not report:
        out["note"] = tl("No annual report text in this instance yet, so exposures could not be read from the report.",
                         "In dieser Instanz gibt es noch keinen Text eines Geschäftsberichts, daher ließen sich die "
                         "Risikopositionen nicht aus dem Bericht lesen.")
    if not stock_points:
        return {**out, "regression": {"available": False, "reason": tl("no share prices (the price provider is opt-in)",
                                                                       "keine Aktienkurse (der Kursanbieter ist optional)")}}
    if not com and not ccy:
        return {**out, "regression": {"available": False, "reason": tl("no commodity or currency exposure identified",
                                                                       "kein Rohstoff- oder Währungsrisiko erkannt")}}
    per_eur = _per_eur(conn)
    factors: dict[str, dict[date, float]] = {}
    labels: dict[str, str] = {}
    if com:
        pink = _pink_sheet(conn)
        home_per_usd = cross_rate(per_eur, home, "USD") if home != "USD" else None
        for k in com:
            m = monthly_mean(pink.get(k) or [])
            if home_per_usd is not None:
                m = {d: v * home_per_usd[d] for d, v in m.items() if d in home_per_usd}
            if m:
                factors[k] = log_changes(m)
                labels[k] = f"{commodity_name(k)} in {home}"
    for c in ccy:
        m = cross_rate(per_eur, home, c)
        if m:
            factors[c] = log_changes(m)
            labels[c] = tl(f"{home} per {c}", f"{home} je {c}")
    stock = log_changes(monthly_mean(stock_points))
    reg = regress(stock, factors) if factors else {"available": False, "reason": tl("factor series unavailable",
                                                                                    "Faktorreihen nicht verfügbar")}
    return {**out, "factors": labels, "regression": reg,
            "sources": {"commodities": tl("World Bank Commodity Price Data (The Pink Sheet), CC BY 4.0",
                                          "Rohstoffpreisdaten der Weltbank (The Pink Sheet), CC BY 4.0"),
                        "fx": tl("European Central Bank reference rates (monthly averages; cross rates via EUR)",
                                 "Referenzkurse der Europäischen Zentralbank (Monatsdurchschnitte; Kreuzkurse über EUR)")}}
