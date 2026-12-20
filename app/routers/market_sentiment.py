"""Market sentiment: the OCF sentiment index 0-100 per region with its components, and CFTC Commitments of Traders.

The index is computed from data OCF holds (app/market_sentiment, method: docs/methods/market-sentiment.md); each
component is the percentile of today's value among the region's last three years, the score their plain mean.
Derived from provider prices: shown, never exported. The CFTC positions are US government data (public domain).
"""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query

from app import market_sentiment as M
from app.db import connect
from app.i18n import tl
from app.market_sentiment import cot as C

router = APIRouter(tags=["market"])


def method_text() -> str:
    return tl("Each component is the percentile of today's value among the region's own values of the last three years (at least "
              "one): 50 means as usual. The score is the plain mean of the available components, at least three. 0-20 very "
              "pessimistic, 20-40 pessimistic, 40-60 neutral, 60-80 optimistic, 80-100 very optimistic. A description of the "
              "market mood from prices, news and positioning, not a forecast and not advice.",
              "Jede Komponente ist das Perzentil des heutigen Werts unter den eigenen Werten der Region in den letzten drei Jahren "
              "(mindestens einem): 50 heißt wie üblich. Der Indexwert ist der einfache Mittelwert der verfügbaren Komponenten, "
              "mindestens drei. 0-20 sehr pessimistisch, 20-40 pessimistisch, 40-60 neutral, 60-80 optimistisch, 80-100 sehr "
              "optimistisch. Eine Beschreibung der Marktstimmung aus Kursen, Nachrichten und Positionierung, keine Prognose und "
              "keine Empfehlung.")


def _label(score):
    b = M.band(score)
    return tl(*b) if b else None


def _components(comps: dict) -> list[dict]:
    out = []
    for c in M.COMPONENTS:
        v = comps.get(c)
        out.append({"key": c, "label": tl(*M.LABELS[c]), "explanation": tl(*M.EXPLAIN[c]), "available": v is not None,
                    "raw": v["raw"] if v else None, "percentile": v["percentile"] if v else None,
                    "band": _label(v["percentile"]) if v else None, "inverted": c in M.INVERTED})
    return out


def _region(code: str) -> M.Region:
    reg = M.REGIONS.get(code.upper())
    if not reg:
        raise HTTPException(404, tl("Unknown region", "Unbekannte Region"))
    return reg


@router.get("/v1/market/sentiment")
def sentiment(region: str = Query("US", description="US, DE or EU")):
    reg = _region(region)
    with connect() as conn:
        r = conn.execute("select date, score::float8, components, n_components, computed_at from market_sentiment where region = %s order by date desc limit 1",
                         (reg.code,)).fetchone()
        week = month = None
        if r:
            past = conn.execute(
                """select (select score::float8 from market_sentiment where region = %s and date <= %s order by date desc limit 1) as w,
                          (select score::float8 from market_sentiment where region = %s and date <= %s order by date desc limit 1) as m""",
                (reg.code, r["date"] - timedelta(days=7), reg.code, r["date"] - timedelta(days=30))).fetchone()
            week, month = past["w"], past["m"]
        regions = [x["region"] for x in conn.execute("select distinct region from market_sentiment").fetchall()]
    base = {"region": reg.code, "region_label": tl(*reg.label), "regions": [{"code": c, "label": tl(*M.REGIONS[c].label), "available": c in regions}
                                                                        for c in M.REGIONS], "method": method_text(),
            "name": tl("Market sentiment", "Markt-Stimmung")}
    if not r:
        return {**base, "date": None, "score": None, "label": None, "components": _components({})}
    comps = r["components"] or {}
    return {**base, "date": r["date"].isoformat(), "score": r["score"], "label": _label(r["score"]), "score_1w_ago": week, "score_1m_ago": month,
            "n_components": r["n_components"], "components": _components(comps), "sources": comps.get("_sources"),
            "computed_at": r["computed_at"].isoformat()}


@router.get("/v1/market/sentiment/history")
def sentiment_history(region: str = "US", start: date | None = Query(None, alias="from"), components: bool = False):
    reg = _region(region)
    start = start or date.today() - timedelta(days=365)
    with connect() as conn:
        rows = conn.execute("select date, score::float8, components from market_sentiment where region = %s and date >= %s order by date",
                            (reg.code, start)).fetchall()
    def item(r):
        d = {"date": r["date"].isoformat(), "score": r["score"]}
        if components:
            d["components"] = {c: (r["components"] or {}).get(c, {}).get("percentile") for c in M.COMPONENTS}
        return d
    return {"region": reg.code, "items": [item(r) for r in rows]}


def _cot_rows(conn, category: str | None):
    where, args = ["m.tracked"], []
    if category:
        where.append("m.category = %s")
        args.append(category)
    return conn.execute(
        f"""select m.code, m.name, m.category, m.region, m.commodity_subgroup, p.report_date, p.open_interest, p.net_spec, p.net_spec_share::float8,
                   (select array_agg(q.net_spec_share::float8 order by q.report_date) from cot_positions q
                    where q.code = m.code and q.report_date < p.report_date and q.report_date >= p.report_date - 3 * 365) as past,
                   (select q.net_spec from cot_positions q where q.code = m.code and q.report_date < p.report_date order by q.report_date desc limit 1) as prev_net
            from cot_markets m join lateral (select * from cot_positions p where p.code = m.code order by report_date desc limit 1) p on true
            where {" and ".join(where)} order by m.category, m.open_interest desc""", args).fetchall()


CATEGORY_LABELS = {"equity_index": ("Equity indices", "Aktienindizes"), "rates": ("Interest rates", "Zinsen"), "fx": ("Currencies", "Währungen"),
                   "energy": ("Energy", "Energie"), "metals": ("Metals", "Metalle"), "agriculture": ("Agriculture", "Agrar"), "other": ("Other", "Sonstige")}


@router.get("/v1/market/cot")
def cot(category: str | None = Query(None, description="equity_index, rates, fx, energy, metals, agriculture")):
    if category and category not in CATEGORY_LABELS:
        raise HTTPException(422, tl("Unknown category", "Unbekannte Kategorie"))
    with connect() as conn:
        rows = _cot_rows(conn, category)
    items = [{"code": r["code"], "name": r["name"], "category": r["category"], "category_label": tl(*CATEGORY_LABELS[r["category"]]),
              "region": r["region"], "report_date": r["report_date"].isoformat(), "open_interest": r["open_interest"], "net_speculative": r["net_spec"],
              "net_share_of_open_interest": r["net_spec_share"], "change_week": (r["net_spec"] - r["prev_net"]) if r["prev_net"] is not None else None,
              "percentile_3y": C.percentile_3y(r["past"] or [], r["net_spec_share"]) if r["net_spec_share"] is not None else None} for r in rows]
    return {"items": items, "source": "CFTC Commitments of Traders (legacy report, futures only), public domain",
            "source_url": "https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
            "note": tl("Speculators: non-commercial traders. Positions of Tuesday, published on Friday (in US federal holiday weeks on the next business day). Percentile of the net share of open "
                       "interest among the previous three years of weekly reports.",
                       "Spekulanten: nicht-kommerzielle Händler. Positionen vom Dienstag, veröffentlicht am Freitag (in Wochen mit US-Feiertag am nächsten Werktag). Perzentil des Netto-Anteils "
                       "am offenen Interesse unter den Wochenberichten der vorigen drei Jahre.")}


@router.get("/v1/market/cot/{code}/history")
def cot_history(code: str, start: date | None = Query(None, alias="from")):
    start = start or date.today() - timedelta(days=3 * 365)
    with connect() as conn:
        m = conn.execute("select code, name, category from cot_markets where code = %s", (code,)).fetchone()
        if not m:
            raise HTTPException(404, tl("Contract not found", "Kontrakt nicht gefunden"))
        rows = conn.execute("""select report_date, open_interest, net_spec, net_spec_share::float8, noncomm_long, noncomm_short, comm_long, comm_short
                               from cot_positions where code = %s and report_date >= %s order by report_date""", (code, start)).fetchall()
    return {"code": m["code"], "name": m["name"], "category": m["category"],
            "items": [{**{k: v for k, v in r.items() if k != "report_date"}, "report_date": r["report_date"].isoformat()} for r in rows]}
