"""Stock market indices: definitions, constituents with fundamentals, sector breakdown, levels.

Constituent lists come from Wikipedia (CC BY-SA 4.0; source page, revision and date per index). Index levels come
from the opt-in price provider and, like share prices, are shown but never exported
"""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import connect
from app.i18n import pick, tl
from app.prices import ATTRIBUTION

# a company can hold dozens of ISINs (bonds, ADRs, foreign lines): without a primary one, take the home-country line
# and prefer equity-looking codes, the same order as app.identifiers.ISIN_ORDER (E.ON showed a Swiss bond ISIN)
ISIN_PICK = ("i.is_primary desc, (left(i.value, 2) = coalesce(c.country_code, '')) desc, "
             "(substr(i.value, 3, 4) = '0000') desc, i.value")

router = APIRouter(tags=["indices"])

KEY_METRICS = ["revenue", "net_income", "operating_margin", "net_margin", "roe", "net_debt_to_ebitda", "quality_score", "piotroski_f"]
RATIO_MEDIANS = ["operating_margin", "net_margin", "roe", "net_debt_to_ebitda", "equity_ratio", "quality_score", "piotroski_f"]
SORTS = {"name": "c.name", "revenue": "revenue", "net_income": "net_income",
         "operating_margin": "operating_margin", "roe": "roe", "quality_score": "quality_score", "country": "c.country_code"}


class Level(BaseModel):
    date: str
    close: float
    change_1d_pct: float | None = None
    change_ytd_pct: float | None = None
    change_1y_pct: float | None = None


class IndexSummary(BaseModel):
    code: str
    name: str
    region: str
    currency: str | None
    members: int
    members_expected: int | None
    with_financials: int
    source_name: str | None
    source_url: str | None
    source_licence: str | None
    members_as_of: str | None
    level: Level | None = None


class SectorShare(BaseModel):
    code: str | None
    label: str
    companies: int


class CurrencyAggregate(BaseModel):
    currency: str
    companies: int
    revenue: float | None
    net_income: float | None


class IndexDetail(IndexSummary):
    sectors: list[SectorShare]
    countries: list[SectorShare]
    aggregates: list[CurrencyAggregate]
    medians: dict[str, float | None]
    match_methods: dict[str, int]
    notes: list[str]


class IndexCompany(BaseModel):
    company_id: str
    slug: str
    name: str
    name_as_listed: str
    ticker: str | None
    isin: str | None
    country_code: str | None
    industry: str | None
    oics_sector: str | None
    logo_url: str | None
    match_method: str
    match_confidence: float
    fiscal_year: int | None
    currency: str | None
    values: dict[str, float | None]


class IndexCompanies(BaseModel):
    total: int
    items: list[IndexCompany]


class IndexLevels(BaseModel):
    code: str
    currency: str | None
    provider: str | None
    attribution: str | None
    bars: list[dict]


def _code(conn, code: str) -> dict:
    r = conn.execute("select * from indices where code = upper(%s)", (code,)).fetchone()
    if not r:
        raise HTTPException(404, tl(f"unknown index {code!r}; see GET /v1/indices", f"unbekannter Index {code!r}; siehe GET /v1/indices"))
    return r


def _levels(conn, codes: list[str]) -> dict[str, Level]:
    out: dict[str, Level] = {}
    rows = conn.execute(
        """with l as (select index_code, date, close, row_number() over (partition by index_code order by date desc) as rn
                      from index_levels where index_code = any(%s))
           select l.index_code, l.date, l.close::float as close,
                  (select close::float from l p where p.index_code = l.index_code and p.rn = 2) as prev,
                  (select close::float from index_levels y where y.index_code = l.index_code
                     and y.date < date_trunc('year', l.date) order by y.date desc limit 1) as ytd_base,
                  (select close::float from index_levels y where y.index_code = l.index_code
                     and y.date <= l.date - 365 order by y.date desc limit 1) as y1_base
           from l where rn = 1""", (codes,)).fetchall()

    def pct(a, b):
        return round((a / b - 1) * 100, 2) if a is not None and b else None
    for r in rows:
        out[r["index_code"]] = Level(date=r["date"].isoformat(), close=r["close"], change_1d_pct=pct(r["close"], r["prev"]),
                                     change_ytd_pct=pct(r["close"], r["ytd_base"]), change_1y_pct=pct(r["close"], r["y1_base"]))
    return out


SUMMARY_SQL = """
    select i.code, i.name, i.region, i.currency, i.members_expected, i.source_name, i.source_url, i.source_licence,
           to_char(i.members_as_of, 'YYYY-MM-DD') as members_as_of, i.sort_order,
           count(m.company_id)::int as members,
           count(m.company_id) filter (where exists (select 1 from company_latest_fy f where f.company_id = m.company_id))::int
             as with_financials
    from indices i left join index_members m on m.index_code = i.code
    {where}
    group by i.code order by i.sort_order, i.code"""


@router.get("/v1/indices", response_model=list[IndexSummary])
def list_indices():
    """All indices with member counts, how many members have standardised financials, the constituent source
    (with licence and date) and the latest level (if a price provider is enabled)."""
    with connect() as conn:
        rows = conn.execute(SUMMARY_SQL.format(where="")).fetchall()
        lv = _levels(conn, [r["code"] for r in rows])
    return [IndexSummary(**{k: v for k, v in r.items() if k != "sort_order"}, level=lv.get(r["code"])) for r in rows]


@router.get("/v1/indices/{code}", response_model=IndexDetail)
def index_detail(code: str):
    """One index: source, sector (OICS) and country breakdown, aggregate revenue and net income per reporting
    currency (no FX conversion) and medians of currency-neutral ratios over the members' latest fiscal year."""
    with connect() as conn:
        idx = _code(conn, code)
        s = conn.execute(SUMMARY_SQL.format(where="where i.code = %(c)s"), {"c": idx["code"]}).fetchone()
        sectors = conn.execute(
            """select n.code, coalesce(n.name, %s) as label, count(*)::int as companies
               from index_members m join companies c on c.id = m.company_id
               left join oics_nodes n on n.code = split_part(c.oics_code, '.', 1)
               where m.index_code = %s group by 1, 2 order by companies desc, label""", (tl("Unclassified", "Nicht klassifiziert"), idx["code"])).fetchall()
        countries = conn.execute(
            """select c.country_code as code, coalesce(co.name, c.country_code, %s) as label, count(*)::int as companies
               from index_members m join companies c on c.id = m.company_id left join countries co on co.alpha_2 = c.country_code
               where m.index_code = %s group by 1, 2 order by companies desc, label""", (tl("Unknown", "Unbekannt"), idx["code"])).fetchall()
        agg = conn.execute(
            """select coalesce(rv.currency, ni.currency) as currency, count(*)::int as companies,
                      sum(rv.value)::float as revenue, sum(ni.value)::float as net_income
               from index_members m join company_latest_fy f on f.company_id = m.company_id
               left join company_metrics rv on rv.company_id = f.company_id and rv.fiscal_year = f.fiscal_year and rv.code = 'revenue'
               left join company_metrics ni on ni.company_id = f.company_id and ni.fiscal_year = f.fiscal_year and ni.code = 'net_income'
               where m.index_code = %s and coalesce(rv.currency, ni.currency) is not null
               group by 1 order by companies desc""", (idx["code"],)).fetchall()
        med = conn.execute(
            """select x.code, percentile_cont(0.5) within group (order by x.value)::float as median
               from index_members m join company_latest_fy f on f.company_id = m.company_id
               join company_metrics x on x.company_id = f.company_id and x.fiscal_year = f.fiscal_year and x.code = any(%s)
               where m.index_code = %s and x.value is not null group by x.code""", (RATIO_MEDIANS, idx["code"])).fetchall()
        methods = conn.execute("select match_method, count(*)::int as n from index_members where index_code = %s group by 1",
                               (idx["code"],)).fetchall()
        lv = _levels(conn, [idx["code"]])
    medians = {k: None for k in RATIO_MEDIANS} | {r["code"]: r["median"] for r in med}
    notes = [tl("Constituents as listed on the cited Wikipedia page on the given date; index providers' own files are not used.",
                "Indexmitglieder wie auf der zitierten Wikipedia-Seite zum angegebenen Datum aufgeführt; eigene Dateien der Indexanbieter werden nicht verwendet."),
             tl("Sums are per reporting currency without FX conversion; medians use each member's latest fiscal year with standardised data.",
                "Summen je Berichtswährung ohne Währungsumrechnung; Mediane beruhen auf dem jeweils letzten Geschäftsjahr mit standardisierten Werten."),
             tl("Sectors use the open OICS classification (top level); members without a classification count as Unclassified.",
                "Sektoren nach der offenen OICS-Klassifikation (oberste Ebene); Mitglieder ohne Zuordnung zählen als „Nicht klassifiziert“.")]
    return IndexDetail(**{k: v for k, v in s.items() if k != "sort_order"}, level=lv.get(idx["code"]),
                       sectors=[SectorShare(**r) for r in sectors], countries=[SectorShare(**r) for r in countries],
                       aggregates=[CurrencyAggregate(**r) for r in agg], medians=medians,
                       match_methods={r["match_method"]: r["n"] for r in methods}, notes=notes)


@router.get("/v1/indices/{code}/companies", response_model=IndexCompanies)
def index_companies(code: str, q: str | None = Query(None, max_length=100),
                    sort: str = Query("name", pattern="^(" + "|".join(SORTS) + ")$"),
                    order: str = Query("asc", pattern="^(asc|desc)$"),
                    limit: int = Query(100, ge=1, le=600), offset: int = Query(0, ge=0, le=10_000)):
    """Constituents with key fundamentals of their latest fiscal year (amounts in reporting currency)."""
    with connect() as conn:
        idx = _code(conn, code)
        params = {"c": idx["code"], "q": q, "limit": limit, "offset": offset, "metrics": KEY_METRICS}
        where = """where m.index_code = %(c)s and (%(q)s::text is null or c.name ilike '%%' || %(q)s || '%%'
                     or m.name_as_listed ilike '%%' || %(q)s || '%%' or m.ticker_as_listed ilike %(q)s)"""
        total = conn.execute(f"select count(*)::int as n from index_members m join companies c on c.id = m.company_id {where}",
                             params).fetchone()["n"]
        sort_sql = SORTS[sort]
        rows = conn.execute(
            f"""select c.id::text as company_id, c.slug, c.name, m.name_as_listed, m.match_method, m.match_confidence,
                       coalesce(m.ticker_as_listed, (select i.value from company_identifiers i where i.company_id = c.id
                                and i.scheme = 'ticker' order by i.is_primary desc limit 1)) as ticker,
                       coalesce(m.isin_as_listed, (select i.value from company_identifiers i where i.company_id = c.id
                                and i.scheme = 'isin' order by {ISIN_PICK} limit 1)) as isin,
                       c.country_code, c.industry_label as industry, n.name as oics_sector,
                       case when c.logo_path is not null then '/logos/' || c.id::text || '.png' end as logo_url,
                       f.fiscal_year, mv.currency, coalesce(mv.vals, '{{}}'::jsonb) as vals,
                       (mv.vals ->> 'revenue')::float as revenue, (mv.vals ->> 'net_income')::float as net_income,
                       (mv.vals ->> 'operating_margin')::float as operating_margin, (mv.vals ->> 'roe')::float as roe,
                       (mv.vals ->> 'quality_score')::float as quality_score
                from index_members m join companies c on c.id = m.company_id
                left join oics_nodes n on n.code = split_part(c.oics_code, '.', 1)
                left join company_latest_fy f on f.company_id = c.id
                left join lateral (select jsonb_object_agg(x.code, x.value) as vals, max(x.currency) as currency
                                   from company_metrics x where x.company_id = c.id and x.fiscal_year = f.fiscal_year
                                     and x.code = any(%(metrics)s)) mv on true
                {where}
                order by {sort_sql} {order} nulls last, c.name limit %(limit)s offset %(offset)s""", params).fetchall()
    items = [IndexCompany(**{k: r[k] for k in IndexCompany.model_fields if k != "values"},
                          values={k: (float(r["vals"][k]) if r["vals"].get(k) is not None else None) for k in KEY_METRICS})
             for r in rows]
    return IndexCompanies(total=total, items=items)


@router.get("/v1/indices/{code}/levels", response_model=IndexLevels)
def index_levels(code: str, start: date | None = Query(None, alias="from"), end: date | None = Query(None, alias="to"),
                 interval: str = Query("auto", pattern="^(auto|day|week|month)$")):
    """Daily index levels from the opt-in price provider (shown, never exported). `auto` thins long ranges
    to weekly (over 2 years) or monthly (over 10 years) closes."""
    end = end or date.today()
    start = start or end - timedelta(days=365 * 5)
    if interval == "auto":
        span = (end - start).days
        interval = "month" if span > 3650 else "week" if span > 730 else "day"
    with connect() as conn:
        idx = _code(conn, code)
        prov = conn.execute("select provider from index_levels where index_code = %s order by date desc limit 1",
                            (idx["code"],)).fetchone()
        bars = []
        if prov:
            trunc = {"day": None, "week": "week", "month": "month"}[interval]
            if trunc:
                sql = f"""select distinct on (date_trunc('{trunc}', date)) date, open::float, high::float, low::float, close::float
                          from index_levels where index_code = %s and provider = %s and date between %s and %s
                          order by date_trunc('{trunc}', date), date desc"""
            else:
                sql = """select date, open::float, high::float, low::float, close::float from index_levels
                         where index_code = %s and provider = %s and date between %s and %s order by date"""
            bars = [{**r, "date": r["date"].isoformat()} for r in
                    conn.execute(sql, (idx["code"], prov["provider"], start, end)).fetchall()]
            bars.sort(key=lambda b: b["date"])
    p = prov["provider"] if prov else None
    return IndexLevels(code=idx["code"], currency=idx["currency"], provider=p, attribution=pick(ATTRIBUTION.get(p)) if p else None,
                       bars=bars)


@router.get("/v1/companies/{key}/indices", response_model=list[dict])
def company_indices(key: str):
    """Indices a company belongs to (code, name, as-of date)."""
    from app.main import _company_id
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select i.code, i.name, to_char(m.as_of, 'YYYY-MM-DD') as as_of from index_members m join indices i on i.code = m.index_code
               where m.company_id = %s order by i.sort_order""", (cid,)).fetchall()
    return rows
