"""Macro routes: countries, indicators, per-country dashboards, multi-country comparison, CSV download.

    GET /v1/macro/countries                    countries with coverage and four headline values
    GET /v1/macro/indicators                   indicator catalog with coverage
    GET /v1/macro/country/{code}?start=        one headline series per indicator (source priority), alternatives, latest/previous
    GET /v1/macro/compare?indicator=&countries=&start=&source=&format=json|csv
    GET /v1/macro/series/{id}?start=&format=json|csv

The K2 route GET /v1/macro/series (app/routers/market.py) is unchanged. Every series carries source, source URL
and licence; CSV rows repeat them so a downloaded file keeps its citation
"""
import csv
import io
from datetime import date

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel

from app.db import connect
from app.i18n import API_LANG, lang, tl
from app.macro.catalog import INDICATORS_DE, LICENCE_DE

router = APIRouter(tags=["macro"])

FREQ_RANK = {"daily": 0, "monthly": 1, "quarterly": 2, "annual": 3}
INHERIT_FROM_EA = ("policy_rate", "m3_growth")  # euro area members share the ECB's rate and the euro area M3
TILE_INDICATORS = ("gdp_growth_y", "cpi_yoy", "unemployment", "policy_rate")
DISTINCT = ("commodity",)  # one indicator code for several distinct series: listed, never ranked against each other
MAX_COMPARE = 8  # one categorical palette slot per country


class Obs(BaseModel):
    period: str
    value: float


class SeriesRef(BaseModel):
    id: str
    label: str
    unit: str
    frequency: str
    source: str
    source_key: str
    source_url: str
    licence: str
    country: str | None
    indicator: str | None
    is_derived: bool
    projection_from: str | None
    notes: str | None
    latest_period: str | None
    latest_value: float | None
    previous_period: str | None
    previous_value: float | None
    observations_count: int
    updated_at: str | None


class SeriesData(SeriesRef):
    observations: list[tuple[str, float]]


class Country(BaseModel):
    code: str
    name: str
    iso3: str | None
    region: str
    groups: list[str]
    series: int
    indicators: list[str]
    headline: dict[str, SeriesRef]


class Indicator(BaseModel):
    code: str
    label: str
    unit: str
    category: str            # key (English), as stored
    category_label: str      # the category in the request's language
    description: str
    source_priority: list[str]
    countries: list[str]


class CountryIndicator(BaseModel):
    indicator: Indicator
    headline: SeriesData | None
    inherited_from: str | None = None
    change: float | None
    change_kind: str | None  # "pp" (percentage points) or "pct" (per cent)
    alternatives: list[SeriesRef]


class CountryPage(BaseModel):
    country: Country
    indicators: list[CountryIndicator]
    other_series: list[SeriesRef]
    sources: list[dict]


class Compare(BaseModel):
    indicator: Indicator
    start: str | None
    series: list[SeriesData]
    missing: list[str]


# ---------------------------------------------------------------- loading
def _load(conn) -> tuple[list[dict], dict[str, dict], dict[str, dict]]:
    countries = conn.execute("select * from macro_countries order by sort, name").fetchall()
    indicators = {r["code"]: r for r in conn.execute("select * from macro_indicators order by sort").fetchall()}
    rows = conn.execute(
        """with o as (
             select o.series_id, o.period, o.value,
                    row_number() over (partition by o.series_id order by o.period desc) rn,
                    count(*) over (partition by o.series_id) n
             from macro_observations o join macro_series s on s.id = o.series_id
             where o.period < coalesce(s.projection_from, 'infinity'::date) and o.period <= current_date)   -- never a period that has not begun
           select s.*, l.period lp, l.value lv, p.period pp, p.value pv, coalesce(l.n, 0) n
           from macro_series s
           left join o l on l.series_id = s.id and l.rn = 1
           left join o p on p.series_id = s.id and p.rn = 2
           order by s.id""").fetchall()
    series = {r["id"]: r for r in rows}
    return countries, indicators, series


def _licence(source_key: str, stored: str) -> str:
    """The licence text in the request's language (the stored text is English)."""
    return LICENCE_DE.get(source_key, stored) if lang() == "de" else stored


def _ref(r: dict) -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    sk = r["id"].split(".")[0]
    return dict(id=r["id"], label=r["label"], unit=r["unit"], frequency=r["frequency"], source=r["source"], source_key=sk,
                source_url=r["source_url"], licence=_licence(sk, r["licence"]), country=r.get("country"), indicator=r.get("indicator"),
                is_derived=bool(r.get("is_derived")), projection_from=iso(r.get("projection_from")), notes=r.get("notes"),
                latest_period=iso(r.get("lp")), latest_value=r.get("lv"), previous_period=iso(r.get("pp")), previous_value=r.get("pv"),
                observations_count=r.get("n") or 0, updated_at=r["updated_at"].isoformat() if r.get("updated_at") else None)


def rank(candidates: list[dict], priority: list[str]) -> list[dict]:
    """Headline first: source priority of the indicator, then finer frequency, then the more recent latest value."""
    def key(r):
        src = r["id"].split(".")[0]
        lp = r.get("lp") or date.min
        return (priority.index(src) if src in priority else len(priority), FREQ_RANK.get(r["frequency"], 9), -lp.toordinal())
    return sorted([r for r in candidates if r.get("n")], key=key)


def _by_ci(series: dict[str, dict]) -> dict[tuple[str, str], list[dict]]:
    out: dict[tuple[str, str], list[dict]] = {}
    for r in series.values():
        if r.get("country") and r.get("indicator"):
            out.setdefault((r["country"], r["indicator"]), []).append(r)
    return out


def _indicator(ind: dict, by_ci: dict) -> Indicator:
    de = INDICATORS_DE.get(ind["code"]) if lang() == "de" else None
    label, category_label, description = de or (ind["label"], ind["category"], ind["description"])
    return Indicator(code=ind["code"], label=label, unit=ind["unit"], category=ind["category"], category_label=category_label,
                     description=description,
                     source_priority=list(ind["source_priority"] or []), countries=sorted({c for (c, i) in by_ci if i == ind["code"]}))


def _obs(conn, sid: str, start: date | None) -> list[tuple[str, float]]:
    rows = conn.execute("select period, value from macro_observations where series_id = %s and (%s::date is null or period >= %s) order by period",
                        (sid, start, start)).fetchall()
    return [(o["period"].isoformat(), o["value"]) for o in rows]


def _country(c: dict, by_ci: dict, indicators: dict) -> Country:
    mine = {i: rs for (cc, i), rs in by_ci.items() if cc == c["code"]}
    head = {}
    for i in TILE_INDICATORS:
        rs = mine.get(i) or (by_ci.get(("EA", i)) if i in INHERIT_FROM_EA and "EA" in (c["groups"] or []) else None)
        best = rank(rs or [], list(indicators.get(i, {}).get("source_priority") or []))
        if best:
            head[i] = SeriesRef(**_ref(best[0]))
    return Country(code=c["code"], name=c["name"], iso3=c["iso3"], region=c["region"], groups=list(c["groups"] or []),
                   series=sum(len(v) for v in mine.values()), indicators=sorted(mine), headline=head)


def _change(r: dict) -> tuple[float | None, str | None]:
    lv, pv = r.get("lv"), r.get("pv")
    if lv is None or pv is None:
        return None, None
    if r["unit"].startswith("%"):
        return round(lv - pv, 4), "pp"
    return (round((lv / pv - 1) * 100, 4), "pct") if pv else (None, None)


def _csv(rows: list[SeriesData], name: str) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["series_id", "country", "indicator", "label", "period", "value", "unit", "frequency", "projection", "source", "source_url", "licence"])
    for s in rows:
        pf = s.projection_from
        for p, v in s.observations:
            w.writerow([s.id, s.country or "", s.indicator or "", s.label, p, v, s.unit, s.frequency, "yes" if pf and p >= pf else "no", s.source, s.source_url, s.licence])
    return Response(buf.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


# ---------------------------------------------------------------- routes
@router.get("/v1/macro/countries", response_model=list[Country])
def macro_countries():
    """Countries and aggregates with macro coverage, with the latest GDP growth, inflation, unemployment and policy rate."""
    with connect() as conn:
        countries, indicators, series = _load(conn)
    by_ci = _by_ci(series)
    return [_country(c, by_ci, indicators) for c in countries]


@router.get("/v1/macro/indicators", response_model=list[Indicator])
def macro_indicators():
    """Indicator catalog: label, unit, category, the source order used for the headline series, and covered countries."""
    with connect() as conn:
        _, indicators, series = _load(conn)
    by_ci = _by_ci(series)
    return [_indicator(i, by_ci) for i in indicators.values()]


@router.get("/v1/macro/country/{code}", response_model=CountryPage)
def macro_country(code: str, start: date | None = Query(None, description="First period to return, default 25 years back")):
    """One country's dashboard: per indicator the headline series (first source in the indicator's priority with data) with
    observations, latest and previous value, change, and the alternative series from other sources."""
    code = code.upper()
    start = start or date(date.today().year - 25, 1, 1)
    with connect() as conn:
        countries, indicators, series = _load(conn)
        c = next((x for x in countries if x["code"] == code), None)
        if not c:
            raise HTTPException(404, tl(f"unknown country {code}", f"unbekanntes Land {code}"))
        by_ci = _by_ci(series)
        items = []
        for ind in indicators.values():
            if ind["code"] in DISTINCT:
                continue
            rs, inherited = by_ci.get((code, ind["code"])), None
            if not rs and ind["code"] in INHERIT_FROM_EA and "EA" in (c["groups"] or []):
                rs, inherited = by_ci.get(("EA", ind["code"])), "EA"
            ranked = rank(rs or [], list(ind["source_priority"] or []))
            if not ranked:
                continue
            h = ranked[0]
            ch, kind = _change(h)
            items.append(CountryIndicator(indicator=_indicator(ind, by_ci), headline=SeriesData(**_ref(h), observations=_obs(conn, h["id"], start)),
                                          inherited_from=inherited, change=ch, change_kind=kind, alternatives=[SeriesRef(**_ref(r)) for r in ranked[1:]]))
        other = [SeriesRef(**_ref(r)) for r in series.values() if r.get("country") == code and (not r.get("indicator") or r["indicator"] in DISTINCT)]
    used = {}
    for it in items:
        for r in [it.headline, *it.alternatives]:
            used.setdefault(r.source, {"source": r.source, "licence": r.licence, "series": 0})["series"] += 1
    return CountryPage(country=_country(c, by_ci, indicators), indicators=items, other_series=other, sources=sorted(used.values(), key=lambda x: -x["series"]))


@router.get("/v1/macro/compare", response_model=Compare, responses={200: {"content": {"text/csv": {}}}})
def macro_compare(indicator: str, countries: str = Query(..., description=f"comma list of country codes, at most {MAX_COMPARE}"),
                  start: date | None = None, source: str | None = Query(None, description="force one source key (e.g. imf, wb, estat) for every country"),
                  format: str = Query("json", pattern="^(json|csv)$")):
    """Several countries on one indicator. Each country gets its headline series unless `source` forces one source,
    so the series stay comparable. `format=csv` returns long-format rows with source and licence on every row."""
    if format == "csv":
        API_LANG.set("en")  # downloads stay English (this route runs in its own copy of the context)
    codes = list(dict.fromkeys(x.strip().upper() for x in countries.split(",") if x.strip()))
    if not codes or len(codes) > MAX_COMPARE:
        raise HTTPException(422, tl(f"give 1 to {MAX_COMPARE} country codes", f"1 bis {MAX_COMPARE} Ländercodes angeben"))
    with connect() as conn:
        _, indicators, series = _load(conn)
        ind = indicators.get(indicator)
        if not ind:
            raise HTTPException(404, tl(f"unknown indicator {indicator}", f"unbekannter Indikator {indicator}"))
        by_ci = _by_ci(series)
        out, missing = [], []
        for c in codes:
            rs = by_ci.get((c, indicator)) or []
            if source:
                rs = [r for r in rs if r["id"].split(".")[0] == source]
            ranked = rank(rs, list(ind["source_priority"] or []))
            if not ranked:
                missing.append(c)
                continue
            out.append(SeriesData(**_ref(ranked[0]), observations=_obs(conn, ranked[0]["id"], start)))
    res = Compare(indicator=_indicator(ind, by_ci), start=start.isoformat() if start else None, series=out, missing=missing)
    if format == "csv":
        return _csv(out, f"macro-{indicator}-{'-'.join(codes)}")
    return res


@router.get("/v1/macro/series/{sid}", response_model=SeriesData, responses={200: {"content": {"text/csv": {}}}})
def macro_series_one(sid: str, start: date | None = None, format: str = Query("json", pattern="^(json|csv)$")):
    """One series with metadata (source, licence, projection start) and observations; `format=csv` for a download."""
    if format == "csv":
        API_LANG.set("en")  # downloads stay English (this route runs in its own copy of the context)
    with connect() as conn:
        _, _, series = _load(conn)
        r = series.get(sid)
        if not r:
            raise HTTPException(404, tl(f"unknown series {sid}", f"unbekannte Reihe {sid}"))
        s = SeriesData(**_ref(r), observations=_obs(conn, sid, start))
    return _csv([s], sid) if format == "csv" else s


class Source(BaseModel):
    key: str
    name: str
    url: str
    licence: str
    series: int


@router.get("/v1/macro/sources", response_model=list[Source])
def macro_sources():
    """The official publishers behind the macro series, their licence or terms, and how many series each provides."""
    from app.macro.catalog import SOURCES

    with connect() as conn:
        n = {r["k"]: r["n"] for r in conn.execute("select split_part(id, '.', 1) k, count(*) n from macro_series group by 1").fetchall()}
    return [Source(key=k, name=v[0], url=v[1], licence=_licence(k, v[2]), series=n.get(k, 0)) for k, v in SOURCES.items() if n.get(k)]
