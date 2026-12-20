"""routes: Fama-French factors, factor exposure, fund holdings (N-PORT), portfolio analytics, headline sentiment."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.db import connect
from app.i18n import tl
from app.factors import CITATION, exposure
from app.funds import SOURCE as NPORT_SOURCE
from app.main import _company_id, _uuid_or_none
from app.portfolio import analytics
from app.sentiment import LEXICON


def _nport() -> str:
    """The N-PORT source note in the request's language."""
    return tl(NPORT_SOURCE, "U.S. SEC, Form-N-PORT-Datensätze (gemeinfrei)")


def _no_fund():
    raise HTTPException(404, tl("Fund not found", "Fonds nicht gefunden"))

router = APIRouter(tags=["research"])


@router.get("/v1/factors")
def factors(region: str = Query("us", pattern="^(us|europe|developed)$"), freq: str = Query("monthly", pattern="^(monthly|daily)$"),
            from_: date | None = Query(None, alias="from"), to: date | None = None, limit: int = Query(600, le=30000)):
    """Fama-French 3 factors + momentum (decimals, e.g. 0.0123 = 1.23 %), newest last."""
    with connect() as conn:
        rows = conn.execute(
            """select date::text, mkt_rf, smb, hml, rf, mom from factor_returns
               where region = %s and freq = %s and (%s::date is null or date >= %s) and (%s::date is null or date <= %s)
               order by date desc limit %s""", (region, freq, from_, from_, to, to, limit)).fetchall()
    return {"region": region, "frequency": freq, "source": CITATION, "unit": "decimal", "rows": list(reversed(rows))}


@router.get("/v1/companies/{key}/factor-exposure")
def factor_exposure(key: str, months: int = Query(60, ge=36, le=120)):
    """Carhart 4-factor regression of monthly excess stock returns (needs prices; null with reason otherwise)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        country = conn.execute("select country_code from companies where id = %s", (cid,)).fetchone()["country_code"]
        return {"company_id": cid, **exposure(conn, cid, country, months=months)}


@router.get("/v1/companies/{key}/funds")
def company_funds(key: str, limit: int = Query(50, le=500), offset: int = Query(0, ge=0)):
    """Funds (SEC Form N-PORT, the newest filing of each fund) holding this company, largest position first."""
    with connect() as conn:
        cid = _company_id(conn, key)
        total = conn.execute("""select count(*) as n, coalesce(sum(h.value_usd), 0) as v from fund_holdings h join funds f on f.id = h.fund_id
                                where h.company_id = %s and f.is_latest""", (cid,)).fetchone()
        rows = conn.execute(
            """select f.id::text as fund_id, f.name as fund_name, f.series_id, f.filer_cik, f.report_date::text,
                      h.balance, h.value_usd, h.pct_of_nav, h.match_method, h.match_confidence
               from fund_holdings h join funds f on f.id = h.fund_id
               where h.company_id = %s and f.is_latest order by h.value_usd desc nulls last limit %s offset %s""", (cid, limit, offset)).fetchall()
    return {"company_id": cid, "total_funds": total["n"], "total_value_usd": total["v"], "source": _nport(), "funds": rows}


@router.get("/v1/funds")
def funds_search(q: str | None = Query(None, min_length=2, max_length=100), etf: bool | None = None, limit: int = Query(25, le=200)):
    """Funds by name or share-class ticker, the newest filing of each series, largest first. etf=true: exchange-traded funds only.
    Without a query, series whose newest report is more than a year older than the newest report of any fund are left
    out (wound up or merged series would otherwise sit among the current ones); a search by name or ticker still finds them."""
    with connect() as conn:
        rows = conn.execute(
            """select f.id::text, f.name, f.registrant, f.series_id, f.report_date::text, f.total_net_assets, f.is_etf, p.positions, p.top10_pct, p.effective_n,
                      (select string_agg(c.ticker, ', ' order by c.ticker) from fund_classes c where c.series_id = f.series_id and c.ticker is not null) as tickers
                 from funds f left join fund_profiles p on p.fund_id = f.id
                where f.is_latest
                  and (%s::text is null or to_tsvector('simple', f.name) @@ plainto_tsquery('simple', %s) or f.name ilike %s
                       or f.series_id in (select series_id from fund_classes where upper(ticker) = upper(%s)))
                  and (%s::boolean is null or f.is_etf = %s)
                  and (%s::text is not null
                       or f.report_date >= (select max(report_date) from funds where is_latest) - interval '12 months')
                order by coalesce(%s::text is not null and f.series_id in (select series_id from fund_classes where ticker <> '' and upper(ticker) = upper(%s)), false) desc, f.total_net_assets desc nulls last limit %s""",
            (q, q, f"%{q}%" if q else None, q, etf, etf, q, q, q, limit)).fetchall()
    return {"source": _nport(), "funds": rows}


def _weights(conn, fid: str) -> tuple[dict[str, float], dict[str, str], float]:
    """{holding key: % of net assets}, {key: name}, % of net assets known by key: the companies stored here plus the largest issuers."""
    w, names = {}, {}
    for r in conn.execute("""select h.company_id::text as id, c.name, sum(h.pct_of_nav) as pct from fund_holdings h join companies c on c.id = h.company_id
                             where h.fund_id = %s group by 1, 2""", (fid,)).fetchall():
        w["co:" + r["id"]], names["co:" + r["id"]] = r["pct"] or 0.0, r["name"]
    p = conn.execute("select top from fund_profiles where fund_id = %s", (fid,)).fetchone()
    for t in (p["top"] if p else []):
        k = "co:" + t["company_id"] if t.get("company_id") else "lei:" + t["lei"] if t.get("lei") else "cusip:" + t["cusip"][:6] if t.get("cusip") else "name:" + t["name"].lower()
        if k not in w:
            w[k], names[k] = t["pct"], t["name"]
    return w, names, sum(x for x in w.values() if x > 0)


@router.get("/v1/funds/overlap")
def funds_overlap(a: str, b: str):
    """How much of fund a fund b holds too: the sum of the smaller weight of each common holding (100 = the same portfolio). Counted on
    the holdings known by key (companies stored here and the 25 largest issuers); 'known' says how much of each fund that covers."""
    from app.funds.lookthrough import overlap
    fa, fb = _uuid_or_none(a), _uuid_or_none(b)
    if not fa or not fb:
        _no_fund()
    with connect() as conn:
        names = {r["id"]: r["name"] for r in conn.execute("select id::text, name from funds where id = any(%s::uuid[])", ([fa, fb],)).fetchall()}
        if len(names) < (1 if fa == fb else 2):
            _no_fund()
        wa, na, ka = _weights(conn, fa)
        wb, nb, kb = _weights(conn, fb)
    o = overlap(wa, wb)
    return {"a": {"id": fa, "name": names[fa], "known_pct": round(ka, 2)}, "b": {"id": fb, "name": names[fb], "known_pct": round(kb, 2)},
            "overlap_pct": o["overlap_pct"], "a_in_b_pct": o["a_in_b_pct"], "common": o["common"], "top": [{"name": na.get(k) or nb.get(k), "pct": round(x, 4)} for k, x in o["top"]],
            "note": tl("A lower bound: holdings outside the known part can overlap too.",
                      "Eine Untergrenze: Auch Positionen außerhalb des bekannten Teils können sich überschneiden."), "source": _nport()}


def _by_weight(d: dict) -> list[tuple[str, float]]:
    """Largest first, 'other' last (jsonb does not keep the order of keys)."""
    return sorted(d.items(), key=lambda x: (x[0] == "other", -abs(x[1])))


class FundAssessIn(BaseModel):
    language: Literal["de", "en"] = "de"


@router.get("/v1/funds/{fund_id}/ai-assessment")
def fund_assessment(fund_id: str, language: Literal["de", "en"] = "de"):
    """The stored AI assessment of the fund's newest filing in this language; 404 when none was written yet."""
    from app.funds import assess
    fid = _uuid_or_none(fund_id)
    with connect() as conn:
        r = assess.stored(conn, fid, language) if fid else None
    if not r:
        raise HTTPException(404, tl("No AI assessment written for this fund yet", "Für diesen Fonds wurde noch keine KI-Einschätzung geschrieben"))
    return r


@router.post("/v1/funds/{fund_id}/ai-assessment")
def fund_assessment_write(fund_id: str, inp: FundAssessIn, request: Request):
    """Let the configured model (or the visitor's own key) write an assessment from numbered facts of the stored filings.
    Every statement cites a fact; sentences with numbers that are in no fact are removed. No buy or sell advice."""
    from app import ai
    from app.funds import assess
    fid = _uuid_or_none(fund_id)
    if not fid:
        _no_fund()
    with connect() as conn:
        try:
            return assess.run(conn, fid, inp.language, ai.byok_from_headers(request.headers))
        except LookupError as e:
            raise HTTPException(404, tl(str(e), "Für diesen Fonds ist kein Portfolio gespeichert")
                                if str(e) == "no portfolio stored for this fund" else str(e)) from e
        except ai.AIUnavailable as e:
            raise HTTPException(429 if e.reason in ("rate_limited", "budget") else 503, e.message) from e


@router.get("/v1/funds/{fund_id}/analysis")
def fund_analysis(fund_id: str):
    """The fund over time from every stored N-PORT filing: composition (asset classes, sectors, countries, concentration,
    portfolio change), returns of each share class with risk figures, flows, interest-rate and credit risk, the bond part, the
    weighted figures of the companies held, and the funds holding the most of the same."""
    from app.funds import analysis
    fid = _uuid_or_none(fund_id)
    if not fid:
        _no_fund()
    from app.funds.labels import ASSET, COUNTRY, ISSUER, label, labels
    with connect() as conn:
        out = analysis.gather(conn, fid)
        words = labels(conn)
    if out is None:
        _no_fund()
    used = {cat: {k for h in out["history"] for k in (h.get(key) or {})} for cat, key in ((ASSET, "asset_mix"), (ISSUER, "issuer_mix"), (COUNTRY, "country_mix"))}
    out["words"] = {cat: {k: label(words, cat, k, local=True) for k in keys} for cat, keys in used.items()}     # names of the codes, from the SEC
    if out.get("why") == "no portfolio stored for this fund":
        out["why"] = tl(out["why"], "Für diesen Fonds ist kein Portfolio gespeichert")
    if "source" in out:
        out["source"] = _nport()
    return out


@router.get("/v1/funds/{fund_id}/look-through")
def fund_look_through(fund_id: str):
    """Everything the fund holds in figures: asset classes, issuer types, countries, concentration, the 25 largest issuers and the
    sectors (OICS) of the part that is shares of companies stored here. All in % of net assets as the fund reports it."""
    from app.funds.labels import ASSET, COUNTRY, ISSUER, label, labels
    fid = _uuid_or_none(fund_id)
    if not fid:
        _no_fund()
    with connect() as conn:
        f = conn.execute("""select f.id::text, f.name, f.registrant, f.series_id, f.report_date::text, f.total_net_assets, f.is_etf, p.positions, p.issuers,
                                   p.top10_pct, p.hhi, p.effective_n, p.matched_pct, p.asset_mix, p.issuer_mix, p.country_mix, p.top,
                                   -- the newest report of the series with a portfolio, chosen as the analysis chooses it (app/funds/analysis.py),
                                   -- so the page can say "older report" without waiting for the analysis
                                   coalesce((select g.id::text from funds g join fund_profiles gp on gp.fund_id = g.id
                                             where g.series_id = f.series_id and g.report_date is not null
                                             order by g.report_date desc, g.filing_date desc nulls last, g.accession desc limit 1), f.id::text) as latest_id
                            from funds f left join fund_profiles p on p.fund_id = f.id where f.id = %s""", (fid,)).fetchone()
        if not f:
            _no_fund()
        sectors = conn.execute("""select coalesce(split_part(c.oics_code, '.', 1), '?') as code, n.name, sum(h.pct_of_nav) as pct, count(*) as companies
                                  from fund_holdings h join companies c on c.id = h.company_id left join oics_nodes n on n.code = split_part(c.oics_code, '.', 1)
                                  where h.fund_id = %s group by 1, 2 order by 3 desc""", (fid,)).fetchall()
        words = labels(conn)
        slugs = {r["id"]: r["slug"] for r in conn.execute("select id::text, slug from companies where id = any(%s::uuid[])",
                                                         ([t["company_id"] for t in f["top"] or [] if t.get("company_id")],)).fetchall()}
    if f["positions"] is None:
        return {**{k: f[k] for k in ("id", "name", "registrant", "series_id", "report_date", "total_net_assets", "is_etf", "latest_id")}, "look_through": None,
                "why": tl("No complete portfolio stored for this filing yet (loaded with the next N-PORT quarter).",
                          "Für diese Meldung ist noch kein vollständiges Portfolio gespeichert (wird mit dem nächsten N-PORT-Quartal geladen)."), "source": _nport()}
    eq = sum(v for k, v in f["asset_mix"].items() if k in ("EC", "EP"))
    return {**{k: f[k] for k in ("id", "name", "registrant", "series_id", "report_date", "total_net_assets", "is_etf", "latest_id", "positions", "issuers")},
            "concentration": {"top10_pct": f["top10_pct"], "hhi": f["hhi"], "effective_n": f["effective_n"]},
            "asset_classes": [{"code": k, "label": label(words, ASSET, k, local=True), "pct": v} for k, v in _by_weight(f["asset_mix"])],
            "issuer_types": [{"code": k, "label": label(words, ISSUER, k, local=True), "pct": v} for k, v in _by_weight(f["issuer_mix"])],
            "countries": [{"code": k, "label": label(words, COUNTRY, k, local=True), "pct": v} for k, v in _by_weight(f["country_mix"])],
            "sectors": {"of_equity_pct": round(eq, 4), "covered_pct": f["matched_pct"], "coverage": round(f["matched_pct"] / eq, 4) if eq > 0 else None,
                        "rows": [{"code": r["code"] or "?", "name": r["name"] or tl("not classified", "nicht klassifiziert"), "pct": round(r["pct"] or 0.0, 4), "companies": r["companies"]} for r in sectors]},
            "top": [{**t, "slug": slugs.get(t.get("company_id"))} for t in f["top"]], "source": _nport(),
            "note": tl("Weights in % of net assets as reported; shorts and derivatives can be negative. Sectors cover only shares of companies stored here.",
                       "Gewichte in % des Nettovermögens wie gemeldet; Leerverkäufe und Derivate können negativ sein. Die Sektoren umfassen nur "
                       "Aktien von hier gespeicherten Unternehmen.")}


@router.get("/v1/funds/{fund_id}")
def fund(fund_id: str, limit: int = Query(100, le=1000)):
    fid = _uuid_or_none(fund_id)
    if not fid:
        _no_fund()
    with connect() as conn:
        f = conn.execute(
            "select id::text, name, series_id, filer_cik, report_date::text, total_net_assets, accession from funds where id = %s", (fid,)).fetchone()
        if not f:
            _no_fund()
        holdings = conn.execute(
            """select c.id::text as company_id, c.slug, c.name, c.country_code, h.balance, h.value_usd, h.pct_of_nav,
                      h.match_method, h.match_confidence
               from fund_holdings h join companies c on c.id = h.company_id
               where h.fund_id = %s order by h.value_usd desc nulls last limit %s""", (fid, limit)).fetchall()
    return {**f, "source": _nport(), "note": tl("Only holdings that match a company in this instance are listed.",
                                                     "Aufgeführt sind nur Positionen, die einem Unternehmen in dieser Instanz entsprechen."), "holdings": holdings}


class Position(BaseModel):
    company: str = Field(description="slug or id")
    shares: float = Field(ge=0)
    buy_price: float | None = Field(None, ge=0)
    price: float | None = Field(None, ge=0, description="used only when no stored price exists")


class PortfolioIn(BaseModel):
    positions: list[Position] = Field(max_length=200)


@router.post("/v1/portfolio/analytics")
def portfolio_analytics(body: PortfolioIn):
    """Stateless: weights, country/industry breakdown, volatility, beta, factor exposures, correlations. Nothing is stored."""
    if not body.positions:
        raise HTTPException(422, tl("positions must not be empty", "positions darf nicht leer sein"))
    with connect() as conn:
        return analytics(conn, [p.model_dump() for p in body.positions])


@router.get("/v1/companies/{key}/news-sentiment")
def news_sentiment(key: str, weeks: int = Query(26, ge=1, le=260)):
    """Weekly average headline sentiment (titles only; own lexicon). Score range -1 (negative) to 1 (positive)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select to_char(date_trunc('week', n.published_at), 'YYYY-MM-DD') as week, avg(s.score)::float as score,
                      count(*)::int as headlines, sum(s.pos)::int as positive, sum(s.neg)::int as negative
               from news_items n join news_sentiment s on s.news_id = n.id
               where n.company_id = %s and n.published_at >= now() - make_interval(weeks => %s)
               group by 1 order by 1""", (cid, weeks)).fetchall()
    return {"company_id": cid, "lexicon": LEXICON, "method": tl("(positive - negative) / max(1, positive + negative) per headline, weekly mean",
                                                              "(positiv - negativ) / max(1, positiv + negativ) je Schlagzeile, Wochenmittel"),
            "weeks": rows}
