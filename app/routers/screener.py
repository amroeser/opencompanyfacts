"""Screener, scores and industry peers. Contract: docs/methods/scores.md."""
import re

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import connect
from app.financials.ratios import RATIOS
from app.financials.ratios import label as ratio_label
from app.financials.template import describe
from app.financials.template import label as item_label
from app.i18n import pick, tl
from app.main import _company_id

router = APIRouter(tags=["screener"])

SCORES = {
    "piotroski_f": (("Piotroski F-Score", "Piotroski F-Score"), "score", ("0-9; 7+ strong", "0–9; ab 7 stark")),
    "altman_z": (("Altman Z-Score (book-value variant)", "Altman Z-Score (Buchwert-Variante)"), "score",
                 ("safe / grey / distress zones", "Zonen: sicher / grau / gefährdet")),
    "beneish_m": (("Beneish M-Score", "Beneish M-Score"), "score", ("> -1.78 possible manipulation", "> -1,78 mögliche Bilanzmanipulation")),
    "quality_score": (("Open Company Facts quality score", "Open-Company-Facts-Qualitäts-Score"), "score", ("0-100", "0–100")),
}
OPS = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "eq": "=", "neq": "<>"}
# market metrics: latest stored close (opt-in price provider) x latest annual fundamentals, attached to the latest
# fiscal year (app.prices.market_job). Shown only when the instance loaded prices; never exported.
MARKET = {
    "market_cap": (("Market cap", "Marktkapitalisierung"), "currency", ("latest close × shares outstanding", "letzter Schlusskurs × ausstehende Aktien")),
    "pe": (("P/E (market)", "KGV (Markt)"), "x", ("close / diluted EPS, or market cap / net income; only when earnings > 0",
                                              "Schlusskurs / verwässertes Ergebnis je Aktie, oder Marktkapitalisierung / Jahresüberschuss; nur bei Gewinn > 0")),
    "pb": (("P/B (market)", "KBV (Markt)"), "x", ("market cap / equity attributable to owners",
                                              "Marktkapitalisierung / den Anteilseignern zurechenbares Eigenkapital")),
    "ev": (("Enterprise value (market)", "Unternehmenswert (Markt)"), "currency", ("market cap + net debt", "Marktkapitalisierung + Nettofinanzverschuldung")),
    "ev_ebitda": (("EV/EBITDA (market)", "EV/EBITDA (Markt)"), "x", ("market enterprise value / EBITDA", "Unternehmenswert zu Marktpreisen / EBITDA")),
    "dividend_yield": (("Dividend yield", "Dividendenrendite"), "ratio", ("dividends per share / close", "Dividende je Aktie / Schlusskurs")),
    "fcf_yield": (("FCF yield", "Free-Cashflow-Rendite"), "ratio", ("free cash flow / market cap", "Freier Cashflow / Marktkapitalisierung")),
}
# company_metrics plus market metrics on each company's latest fiscal year
METRICS_SRC = """(select company_id, fiscal_year, code, value, currency from company_metrics
                  union all
                  select mm.company_id, l.fiscal_year, 'mkt_' || mm.code, mm.value, mm.currency
                  from market_metrics mm join company_latest_fy l on l.company_id = mm.company_id)"""
DEFAULT_COLUMNS = ["revenue", "net_income", "operating_margin", "fcf_margin", "roe", "net_debt_to_ebitda", "piotroski_f", "quality_score"]


class Metric(BaseModel):
    code: str
    label: str
    kind: str          # line_item | ratio | score
    unit: str | None
    statement: str | None = None
    description: str | None = None


def catalog(conn) -> dict[str, Metric]:
    out: dict[str, Metric] = {}
    for r in conn.execute("select code, name, statement, description from line_item_definitions").fetchall():
        out[r["code"]] = Metric(code=r["code"], label=item_label(r["code"], r["name"]), kind="line_item", unit="currency", statement=r["statement"],
                                description=describe(r["description"]) or None)
    for code, label, unit, formula, _inputs, _fn in RATIOS:
        out[code] = Metric(code=code, label=ratio_label(code, label), kind="ratio", unit=unit, description=formula)
    for code, (label, unit, desc) in SCORES.items():
        out[code] = Metric(code=code, label=pick(label), kind="score", unit=unit, description=pick(desc))
    for code, (label, unit, desc) in MARKET.items():
        out[f"mkt_{code}"] = Metric(code=f"mkt_{code}", label=pick(label), kind="market", unit=unit,
                                    description=pick(desc) + tl(". Opt-in price data; latest close, not exported.",
                                                                ". Optionale Kursdaten; letzter Schlusskurs, nicht exportiert."))
    return out


@router.get("/v1/screener/metrics", response_model=list[Metric])
def screener_metrics():
    """Every metric the screener can filter or sort on (standardised line items, ratios, scores)."""
    with connect() as conn:
        present = {r["code"] for r in conn.execute("select distinct code from company_metrics").fetchall()}
        present |= {f"mkt_{r['code']}" for r in conn.execute("select distinct code from market_metrics").fetchall()}
        cat = catalog(conn)
    return [m for c, m in sorted(cat.items(), key=lambda kv: (kv[1].kind, kv[1].label)) if c in present]


class ScreenRow(BaseModel):
    company_id: str
    slug: str
    name: str
    country_code: str | None
    industry: str | None
    fiscal_year: int
    currency: str | None
    values: dict[str, float | None]


class ScreenResult(BaseModel):
    total: int
    columns: list[Metric]
    items: list[ScreenRow]
    notes: list[str]


FILTER_RX = re.compile(r"^([a-z0-9_]+):(gt|gte|lt|lte|eq|neq):(-?\d+(?:\.\d+)?(?:e-?\d+)?)$")


@router.get("/v1/screener", response_model=ScreenResult)
def screener(
    f: list[str] | None = Query(None, description="filter code:op:value, op in gt|gte|lt|lte|eq|neq; repeatable, e.g. f=piotroski_f:gte:7&f=net_debt:lt:0"),
    country: list[str] | None = Query(None),
    industry: str | None = Query(None, max_length=100, description="substring of the industry label"),
    has_type: list[str] | None = Query(None, description="company has at least one filing of these type codes"),
    year: int | None = Query(None, description="fiscal year; default: latest year per company"),
    index: str | None = Query(None, max_length=20, description="only members of this index (code from GET /v1/indices, e.g. DAX)"),
    columns: list[str] | None = Query(None),
    sort: str = "revenue",
    order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0, le=5000),
):
    """Filter companies on standardised line items, ratios and scores. Amounts are in each company's own
    reporting currency (no FX conversion), so absolute-amount filters compare across currencies only roughly;
    ratio and score filters are currency-neutral."""
    with connect() as conn:
        cat = catalog(conn)
        filters = []
        for raw in f or []:
            m = FILTER_RX.match(raw.strip())
            if not m or m.group(1) not in cat:
                raise HTTPException(422, tl(f"invalid filter {raw!r}: use code:op:value with a known metric code",
                                               f"ungültiger Filter {raw!r}: Form code:op:wert mit einem bekannten Kennzahlcode"))
            filters.append((m.group(1), OPS[m.group(2)], float(m.group(3))))
        cols = [c for c in (columns or DEFAULT_COLUMNS) if c in cat]
        if sort not in cat:
            raise HTTPException(422, tl(f"unknown sort metric {sort!r}", f"unbekannte Sortierkennzahl {sort!r}"))
        for code, _op, _v in filters:
            if code not in cols:
                cols.append(code)
        countries = [c.strip().upper() for v in (country or []) for c in v.split(",") if c.strip()] or None
        types = [t.strip().upper() for v in (has_type or []) for t in v.split(",") if t.strip()] or None
        params: dict = {"year": year, "countries": countries, "industry": f"%{industry}%" if industry else None,
                        "types": types, "sort": sort, "limit": limit, "offset": offset,
                        "index": index.upper() if index else None}
        base = """from (select company_id, coalesce(%(year)s::smallint, fiscal_year) as fiscal_year from company_latest_fy) lat
                  join companies c on c.id = lat.company_id
                  where c.merged_into_id is null
                    and (%(countries)s::text[] is null or c.country_code = any(%(countries)s::text[]))
                    and (%(industry)s::text is null or c.industry_label ilike %(industry)s)
                    and (%(index)s::text is null or exists (select 1 from index_members im where im.company_id = c.id
                                                           and im.index_code = %(index)s))
                    and (%(types)s::text[] is null or exists (select 1 from filings fi join filing_types t on t.id = fi.filing_type_id
                                                          where fi.company_id = c.id and t.code = any(%(types)s::text[])))"""
        for i, (code, op, val) in enumerate(filters):
            params[f"fc{i}"], params[f"fv{i}"] = code, val
            base += f""" and exists (select 1 from {METRICS_SRC} m where m.company_id = lat.company_id and m.fiscal_year = lat.fiscal_year
                                    and m.code = %(fc{i})s and m.value {op} %(fv{i})s)"""
        total = conn.execute("select count(*) as n " + base, params).fetchone()["n"]
        rows = conn.execute(
            f"""select c.id::text as company_id, c.slug, c.name, c.country_code, c.industry_label as industry, lat.fiscal_year,
                       (select currency from company_metrics m where m.company_id = c.id and m.fiscal_year = lat.fiscal_year and m.currency is not null limit 1) as currency,
                       s.value as sort_value
                {base.replace('from (select', 'from (select', 1)}
                """.replace("where c.merged_into_id is null", f"left join {METRICS_SRC} s on s.company_id = lat.company_id and s.fiscal_year = lat.fiscal_year and s.code = %(sort)s\n                  where c.merged_into_id is null", 1)
            + f" order by s.value {order} nulls last, c.name limit %(limit)s offset %(offset)s",
            params).fetchall()
        ids = [r["company_id"] for r in rows]
        vals: dict[tuple[str, int], dict[str, float]] = {}
        if ids:
            for r in conn.execute(
                f"""select m.company_id::text as cid, m.fiscal_year, m.code, m.value from {METRICS_SRC} m
                   where m.company_id = any(%s::uuid[]) and m.code = any(%s)""", (ids, cols)).fetchall():
                vals.setdefault((r["cid"], r["fiscal_year"]), {})[r["code"]] = r["value"]
    items = [ScreenRow(company_id=r["company_id"], slug=r["slug"], name=r["name"], country_code=r["country_code"], industry=r["industry"],
                       fiscal_year=r["fiscal_year"], currency=r["currency"],
                       values={c: vals.get((r["company_id"], r["fiscal_year"]), {}).get(c) for c in cols}) for r in rows]
    notes = [tl("Amounts are in each company's reporting currency (no FX conversion).",
                "Beträge in der Berichtswährung des jeweiligen Unternehmens (keine Währungsumrechnung)."),
             tl("Market metrics (mkt_*) use the latest stored close of the opt-in price provider and are not exported.",
                "Marktkennzahlen (mkt_*) beruhen auf dem letzten gespeicherten Schlusskurs des optionalen Kursanbieters und werden nicht exportiert."),
             tl("Default year is each company's latest fiscal year with standardised data.",
                "Standardjahr ist das letzte Geschäftsjahr mit standardisierten Daten des jeweiligen Unternehmens.")]
    return ScreenResult(total=total, columns=[cat[c] for c in cols], items=items, notes=notes)


# ───────────────────────── scores per company ─────────────────────────

class ScoreOut(BaseModel):
    score: str
    value: float | None
    zone: str | None
    zone_label: str | None = None   # the zone as text in the request's language (zone itself is a key)
    model: str | None
    n_inputs: int | None
    applicable: bool
    details: dict


class CompanyScores(BaseModel):
    fiscal_year: int | None
    scores: list[ScoreOut]
    history: dict[str, dict[str, float | None]]   # score -> {year: value}
    sources: dict[str, dict[str, dict]] = {}        # fiscal year -> line item -> filing / method / page (fix:trust)
    filings: dict[str, dict] = {}                   # filing id -> title, release date, source


@router.get("/v1/companies/{key}/scores", response_model=CompanyScores)
def company_scores(key: str, year: int | None = None):
    """Piotroski F, Altman Z, Beneish M and the Open Company Facts quality score, with the full input trace."""
    from app.routers.financials import _values, input_sources

    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            "select fiscal_year, score, value, zone, model, n_inputs, applicable, details from company_scores where company_id = %s order by fiscal_year",
            (cid,)).fetchall()
        if not rows:
            raise HTTPException(404, tl("No scores for this company yet", "Für dieses Unternehmen gibt es noch keine Scores"))
        fy = year or max(r["fiscal_year"] for r in rows)
        # scores compare the fiscal year with the one before: both years' inputs are traced
        sources, filings = input_sources(conn, _values(conn, cid, "annual", fy - 1, fy, None))
    hist: dict[str, dict[str, float | None]] = {}
    for r in rows:
        hist.setdefault(r["score"], {})[str(r["fiscal_year"])] = r["value"]
    from app.scores.models import localize, zone_label
    cur = [ScoreOut(**{k: r[k] for k in ("score", "value", "zone", "model", "n_inputs", "applicable")}, zone_label=zone_label(r["zone"]),
                    details=localize(r["details"]) or {}) for r in rows if r["fiscal_year"] == fy]
    order = ["piotroski", "altman", "quality", "beneish"]
    cur.sort(key=lambda s: order.index(s.score) if s.score in order else 9)
    return CompanyScores(fiscal_year=fy, scores=cur, history=hist, sources=sources, filings=filings)


# ───────────────────────── industry peers ─────────────────────────

class PeerRow(BaseModel):
    company_id: str
    slug: str
    name: str
    country_code: str | None
    industry: str | None
    fiscal_year: int | None
    currency: str | None
    is_self: bool
    values: dict[str, float | None]


class PeerResult(BaseModel):
    basis: str          # sic2 | industry | country
    basis_label: str
    columns: list[Metric]
    items: list[PeerRow]


PEER_COLUMNS = ["revenue", "operating_margin", "net_margin", "roe", "net_debt_to_ebitda", "fcf_margin", "piotroski_f", "quality_score"]


@router.get("/v1/companies/{key}/peers/industry", response_model=PeerResult)
def industry_peers(key: str, basis: str = Query("auto", pattern="^(auto|industry|country)$"), limit: int = Query(20, le=100)):
    """Peers by industry: same SIC 2-digit group (US filers), else the same industry label (Wikidata), else
    the same country. Companies with standardised figures first; the company itself is included for comparison."""
    with connect() as conn:
        cid = _company_id(conn, key)
        me = conn.execute("select id::text, name, country_code, industry_label, industry_scheme, industry_code from companies where id = %s", (cid,)).fetchone()
        where, label, used = None, None, None
        if basis in ("auto", "industry") and me["industry_scheme"] == "sic" and me["industry_code"]:
            where, label, used = ("c.industry_scheme = 'sic' and left(c.industry_code, 2) = left(%(code)s, 2)",
                                  tl("SIC group", "SIC-Gruppe") + f" {me['industry_code'][:2]} ({me['industry_label']})", "sic2")
        elif basis in ("auto", "industry") and me["industry_label"]:
            where, label, used = "c.industry_label = %(label)s", tl("Industry: ", "Branche: ") + me["industry_label"], "industry"
        if where is None or basis == "country":
            where, label, used = "c.country_code = %(country)s", tl("Country: ", "Land: ") + f"{me['country_code']}", "country"
        params = {"code": me["industry_code"], "label": me["industry_label"], "country": me["country_code"], "cid": cid, "limit": limit}
        rows = conn.execute(
            f"""select c.id::text as company_id, c.slug, c.name, c.country_code, c.industry_label as industry, lat.fiscal_year,
                       (c.id = %(cid)s::uuid) as is_self,
                       (select value from company_metrics r where r.company_id = c.id and r.fiscal_year = lat.fiscal_year and r.code = 'revenue') as rev
                from companies c left join company_latest_fy lat on lat.company_id = c.id
                where c.merged_into_id is null and ({where} or c.id = %(cid)s::uuid)
                order by (c.id = %(cid)s::uuid) desc, (lat.fiscal_year is not null) desc, (c.industry_code = %(code)s) desc, rev desc nulls last, c.name limit %(limit)s""",
            params).fetchall()
        ids = [r["company_id"] for r in rows]
        vals: dict[str, dict[str, float]] = {}
        cur: dict[str, str] = {}
        for r in conn.execute(
            """select m.company_id::text as cid, m.code, m.value, m.currency from company_metrics m join company_latest_fy l
                 on l.company_id = m.company_id and l.fiscal_year = m.fiscal_year
               where m.company_id = any(%s::uuid[]) and m.code = any(%s)""", (ids, PEER_COLUMNS)).fetchall():
            vals.setdefault(r["cid"], {})[r["code"]] = r["value"]
            if r["currency"]:
                cur[r["cid"]] = r["currency"]
        cat = catalog(conn)
    return PeerResult(basis=used, basis_label=label, columns=[cat[c] for c in PEER_COLUMNS if c in cat],
                      items=[PeerRow(company_id=r["company_id"], slug=r["slug"], name=r["name"], country_code=r["country_code"], industry=r["industry"],
                                     fiscal_year=r["fiscal_year"], currency=cur.get(r["company_id"]), is_self=r["is_self"],
                                     values={c: vals.get(r["company_id"], {}).get(c) for c in PEER_COLUMNS}) for r in rows])
