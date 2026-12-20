"""Prediction markets with a company or macro link (app/prediction_markets): Polymarket and Kalshi.

The probabilities are prices traders pay for a contract that pays 1 if the event happens: market prices, not a
forecast of OCF. Markets under the minimum volume (PREDICTION_MIN_VOLUME, default 10,000 USD) are left out, and so
are markets that are not open at the source (closed, resolved with their result, archived) or were not read for
two days ('stale'), unless include_closed=true.
Never exported; each market links to its page at the source.
"""
from fastapi import APIRouter, HTTPException, Query

from app import prediction_markets as P
from app.db import connect
from app.i18n import tl
from app.main import _company_id

router = APIRouter(tags=["prediction markets"])

SOURCES = {"polymarket": "Polymarket", "kalshi": "Kalshi"}


def min_volume() -> float:
    from app.prices import env
    try:
        return float(env("PREDICTION_MIN_VOLUME") or P.MIN_VOLUME_DEFAULT)
    except ValueError:
        return P.MIN_VOLUME_DEFAULT


def disclaimer() -> str:
    return tl("Probabilities are market prices on Polymarket and Kalshi (the price of a contract that pays 1 if the event happens), "
              "not a forecast of Open Company Facts. Thinly traded markets are left out.",
              "Wahrscheinlichkeiten sind Marktpreise auf Polymarket und Kalshi (der Preis eines Kontrakts, der 1 auszahlt, wenn das "
              "Ereignis eintritt), keine Prognose von Open Company Facts. Wenig gehandelte Märkte sind ausgeblendet.")


SELECT = """
select m.id, m.source, m.question, m.event_title, m.url, m.theme, m.company_id::text, c.name as company_name, c.slug as company_slug,
       m.end_date, m.status, m.result, m.probability::float8, m.volume_usd, m.volume_24h_usd, m.liquidity_usd, m.updated_at, m.match_rule,
       (select d.probability::float8 from prediction_market_days d where d.market_id = m.id and d.day <= (m.updated_at at time zone 'UTC')::date - 1
        order by d.day desc limit 1) as prob_1d,
       (select d.probability::float8 from prediction_market_days d where d.market_id = m.id and d.day <= (m.updated_at at time zone 'UTC')::date - 7
        order by d.day desc limit 1) as prob_7d
from prediction_markets m left join companies c on c.id = m.company_id
"""


def _item(r: dict) -> dict:
    p = r["probability"]
    return {"id": r["id"], "source": r["source"], "source_name": SOURCES[r["source"]], "question": r["question"], "event_title": r["event_title"],
            "url": r["url"], "theme": r["theme"], "theme_label": tl(*P.THEME_LABELS[r["theme"]]) if r["theme"] in P.THEME_LABELS else None,
            "company": {"id": r["company_id"], "name": r["company_name"], "slug": r["company_slug"]} if r["company_id"] else None,
            "match_rule": r["match_rule"], "end_date": r["end_date"].isoformat() if r["end_date"] else None, "status": r["status"],
            "result": r["result"],
            "probability": p, "change_1d": (p - r["prob_1d"]) if p is not None and r["prob_1d"] is not None else None,
            "change_7d": (p - r["prob_7d"]) if p is not None and r["prob_7d"] is not None else None,
            "volume_usd": r["volume_usd"], "volume_24h_usd": r["volume_24h_usd"], "liquidity_usd": r["liquidity_usd"],
            "updated_at": r["updated_at"].isoformat()}


def _list(conn, where: list[str], args: list, limit: int, offset: int, include_closed: bool) -> dict:
    where = list(where) + ["coalesce(m.volume_usd, 0) >= %s"]
    args = list(args) + [min_volume()]
    if not include_closed:
        # open and read within STALE_DAYS: never an old price shown as if the market were still trading
        where.append(f"m.status = 'open' and m.updated_at > now() - interval '{int(P.STALE_DAYS)} days'")
    sql = SELECT + " where " + " and ".join(where)
    total = conn.execute(f"select count(*) as n from ({sql}) x", args).fetchone()["n"]
    rows = conn.execute(sql + " order by m.volume_usd desc nulls last, m.id limit %s offset %s", [*args, limit, offset]).fetchall()
    return {"total": total, "items": [_item(r) for r in rows], "min_volume_usd": min_volume(), "disclaimer": disclaimer(),
            "sources": [{"name": "Polymarket", "url": "https://polymarket.com"}, {"name": "Kalshi", "url": "https://kalshi.com"}]}


@router.get("/v1/prediction-markets")
def prediction_markets(company: str | None = None, theme: str | None = Query(None, description="fed_rates, inflation, recession, tariffs, elections, company"),
                       source: str | None = Query(None, pattern="^(polymarket|kalshi)$"), include_closed: bool = False,
                       limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    if theme and theme not in P.THEMES:
        raise HTTPException(422, tl("Unknown theme", "Unbekanntes Thema"))
    with connect() as conn:
        where, args = ["m.theme is not null"], []
        if company:
            where.append("m.company_id = %s")
            args.append(_company_id(conn, company))
        if theme:
            where.append("m.theme = %s")
            args.append(theme)
        if source:
            where.append("m.source = %s")
            args.append(source)
        return _list(conn, where, args, limit, offset, include_closed)


@router.get("/v1/prediction-markets/themes")
def themes():
    with connect() as conn:
        n = {r["theme"]: r["n"] for r in conn.execute(
            """select theme, count(*) as n from prediction_markets where status = 'open' and updated_at > now() - make_interval(days => %s)
               and coalesce(volume_usd, 0) >= %s group by theme""", (P.STALE_DAYS, min_volume())).fetchall()}
    return {"items": [{"theme": t, "label": tl(*P.THEME_LABELS[t]), "markets": n.get(t, 0)} for t in P.THEMES], "disclaimer": disclaimer()}


@router.get("/v1/prediction-markets/{market_id}/history")
def history(market_id: int):
    with connect() as conn:
        m = conn.execute(SELECT + " where m.id = %s", (market_id,)).fetchone()
        if not m:
            raise HTTPException(404, tl("Market not found", "Markt nicht gefunden"))
        days = conn.execute("select day, probability::float8 as p, volume_usd, liquidity_usd from prediction_market_days where market_id = %s order by day",
                            (market_id,)).fetchall()
    return {"market": _item(m), "days": [{"day": d["day"].isoformat(), "probability": d["p"], "volume_usd": d["volume_usd"],
                                          "liquidity_usd": d["liquidity_usd"]} for d in days], "disclaimer": disclaimer()}


@router.get("/v1/companies/{key}/prediction-markets")
def company_markets(key: str, include_closed: bool = False, limit: int = Query(20, ge=1, le=100)):
    with connect() as conn:
        return _list(conn, ["m.company_id = %s"], [_company_id(conn, key)], limit, 0, include_closed)
