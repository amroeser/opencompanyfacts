"""Company-compiled analyst consensus and net short positions.

GET /v1/companies/{key}/consensus        latest consensus the company published on its IR website (or ?snapshot=)
GET /v1/companies/{key}/short-positions  disclosed net short positions (>= 0.5 %), current holders and a daily series
GET /v1/shorts/screen                    companies with the highest disclosed short interest
"""
from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query

from app.consensus import LABEL
from app.db import connect
from app.i18n import pick, tl
from app.main import _company_id
from app.shorts import SOURCES as SHORT_SOURCES

router = APIRouter(tags=["market data"])

METRIC_ORDER = ["revenue", "ebitda", "ebit", "ebit_margin", "net_income", "eps", "dps", "fcf", "capex", "net_debt"]
SHORT_NOTE = ("Positions of 0.5 % of the issued shares or more, as published by the regulator. Positions below the "
              "threshold are not disclosed, so the total is a lower bound. FCA individual disclosures end on "
              "9 July 2026, when the UK switched to anonymised aggregate reporting. German issuers' disclosures "
              "in the Bundesanzeiger are not included.",
              "Positionen ab 0,5 % der ausgegebenen Aktien, wie von der Aufsichtsbehörde veröffentlicht. Positionen unter der "
              "Schwelle werden nicht offengelegt, die Summe ist daher eine Untergrenze. Einzelmeldungen der FCA enden am "
              "9. Juli 2026, als das Vereinigte Königreich auf anonymisierte Gesamtmeldungen umstellte. Meldungen zu deutschen "
              "Emittenten im Bundesanzeiger sind nicht enthalten.")
LABEL_DE = "Vom Unternehmen aus den Schätzungen der es beobachtenden Analysten zusammengestellt; kein unabhängiger Konsens."
REGULATOR_DE = {"(UK)": "(Vereinigtes Königreich)", "(France)": "(Frankreich)"}


def _label(text: str | None = LABEL) -> str | None:
    """The consensus label (also the stored provider note when the source names none) in the request's language."""
    return pick((text, LABEL_DE)) if text == LABEL else text


def _short_sources() -> dict:
    """The regulators' names with the country in the request's language; licence names and URLs as they are."""
    out = {}
    for k, v in SHORT_SOURCES.items():
        name = v["name"]
        for en, de in REGULATOR_DE.items():
            if name.endswith(en):
                name = pick((name, name[: -len(en)] + de))
        out[k] = {**v, "name": name}
    return out


@router.get("/v1/companies/{key}/consensus", summary="Analyst consensus compiled and published by the company")
def consensus(key: str, snapshot: str | None = Query(None, description="snapshot id; default: the latest")):
    with connect() as conn:
        cid = _company_id(conn, key)
        snaps = conn.execute(
            """select id::text, as_of, source_url, page_url, format, provider_note, n_analysts, retrieved_at
               from consensus_snapshots where company_id = %s order by as_of desc, retrieved_at desc""", (cid,)).fetchall()
        if not snaps:
            return {"company_id": cid, "snapshot": None, "history": [], "metrics": [], "other": [], "ratings": None,
                    "label": _label(), "note": tl("This company does not publish an analyst consensus on its website, "
                                                 "or its website does not allow automated access.",
                                                 "Dieses Unternehmen veröffentlicht auf seiner Website keinen Analystenkonsens, "
                                                 "oder die Website erlaubt keinen automatisierten Zugriff.")}
        snap = next((s for s in snaps if s["id"] == snapshot), None) if snapshot else snaps[0]
        if not snap:
            raise HTTPException(404, tl("Snapshot not found", "Stand nicht gefunden"))
        rows = conn.execute(
            """select metric, label, fiscal_year, period, unit, mean, median, low, high, n from consensus_values
               where snapshot_id = %s order by fiscal_year, case when period = 'FY' then 9 else 0 end, period""", (snap["id"],)).fetchall()
        ratings = conn.execute("select buy, hold, sell, target_price_mean, target_price_median, target_price_low, "
                               "target_price_high, currency from consensus_ratings where snapshot_id = %s", (snap["id"],)).fetchone()
    metrics: dict[str, dict] = {}
    other: dict[str, dict] = {}
    for r in rows:
        bucket = metrics if r["metric"] != "other" else other
        k = r["metric"] if r["metric"] != "other" else r["label"]
        e = bucket.setdefault(k, {"metric": r["metric"], "label": r["label"], "unit": r["unit"], "periods": []})
        e["periods"].append({k2: r[k2] for k2 in ("fiscal_year", "period", "mean", "median", "low", "high", "n")})
    ordered = sorted(metrics.values(), key=lambda m: METRIC_ORDER.index(m["metric"]) if m["metric"] in METRIC_ORDER else 99)
    return {"company_id": cid, "snapshot": {**{k: snap[k] for k in snap.keys()}, "provider_note": _label(snap["provider_note"])}, "label": _label(),
            "history": [{"id": s["id"], "as_of": s["as_of"]} for s in snaps],
            "metrics": ordered, "other": list(other.values()), "ratings": dict(ratings) if ratings else None,
            "note": tl("Shown for research and teaching. The company selects the analysts and computes the figures; "
                       "values are not redistributed in the open bulk export.",
                       "Für Forschung und Lehre gezeigt. Das Unternehmen wählt die Analysten aus und berechnet die Werte; "
                       "sie werden im offenen Gesamtexport nicht weitergegeben.")}


def _series(rows: list[dict], since: date) -> list[dict]:
    """Daily sum of each holder's latest disclosed position (a holder's position ends when the regulator ends its
    publication or the holder reports a value below the threshold)."""
    by_date: dict[date, list[dict]] = {}
    for r in rows:
        by_date.setdefault(r["position_date"], []).append(r)
    current: dict[tuple, float] = {}
    ends: dict[tuple, date | None] = {}
    out = []
    for d in sorted(by_date):
        for r in by_date[d]:
            k = (r["regulator"], r["holder_name"])
            current[k] = float(r["net_short_pct"])
            ends[k] = r["published_to"]
        for k, end in list(ends.items()):
            if end and end < d:
                current.pop(k, None)
                ends.pop(k, None)
        if d >= since:
            active = {k: v for k, v in current.items() if v >= 0.5}
            out.append({"date": d, "total_pct": round(sum(active.values()), 3), "holders": len(active)})
    return out


@router.get("/v1/companies/{key}/short-positions", summary="Disclosed net short positions (regulators' open data)")
def short_positions(key: str, days: int = Query(730, ge=30, le=5000)):
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(
            """select regulator, holder_name, holder_lei, issuer_name, isin, position_date, net_short_pct, published_to, source_url
               from short_positions where company_id = %s order by position_date""", (cid,)).fetchall()
    if not rows:
        return {"company_id": cid, "current": [], "series": [], "total_pct": None, "sources": _short_sources(),
                "note": pick(SHORT_NOTE), "empty_reason": tl("No disclosed net short position at FCA or AMF for this company.",
                                                             "Für dieses Unternehmen ist bei FCA und AMF keine Netto-Leerverkaufsposition gemeldet.")}
    latest: dict[tuple, dict] = {}
    for r in rows:
        latest[(r["regulator"], r["holder_name"])] = r
    today = date.today()
    current = [r for r in latest.values() if float(r["net_short_pct"]) >= 0.5 and not (r["published_to"] and r["published_to"] < today)
               and not (r["regulator"] == "FCA")]  # FCA individual disclosures stopped on 2026-07-09: not current
    current.sort(key=lambda r: -float(r["net_short_pct"]))
    series = _series(rows, today - timedelta(days=days))
    return {"company_id": cid, "total_pct": round(sum(float(r["net_short_pct"]) for r in current), 3),
            "current": [{**r, "net_short_pct": float(r["net_short_pct"])} for r in current], "series": series,
            "last_disclosure": rows[-1]["position_date"], "regulators": sorted({r["regulator"] for r in rows}),
            "sources": _short_sources(), "note": pick(SHORT_NOTE)}


@router.get("/v1/shorts/screen", summary="Companies with the highest disclosed short interest")
def shorts_screen(limit: int = Query(25, ge=1, le=100), regulator: str | None = Query(None, pattern="^(AMF|FCA)$")):
    """Current disclosed positions (AMF) summed per company; FCA rows are history only after 2026-07-09."""
    with connect() as conn:
        rows = conn.execute(
            """with latest as (
                 select distinct on (regulator, holder_name, isin) regulator, holder_name, isin, company_id, issuer_name,
                        position_date, net_short_pct, published_to
                 from short_positions where (%(reg)s::text is null or regulator = %(reg)s)
                 order by regulator, holder_name, isin, position_date desc)
               select l.isin, max(l.issuer_name) as issuer_name, l.company_id::text, max(c.slug) as slug, max(c.name) as name,
                      sum(l.net_short_pct)::float8 as total_pct, count(*) as holders, max(l.position_date) as last_disclosure,
                      array_agg(distinct l.regulator) as regulators
               from latest l left join companies c on c.id = l.company_id
               where l.net_short_pct >= 0.5 and (l.published_to is null or l.published_to >= current_date)
                 and l.regulator <> 'FCA'
               group by l.isin, l.company_id order by total_pct desc limit %(limit)s""",
            {"reg": regulator, "limit": limit}).fetchall()
    return {"items": rows, "note": pick(SHORT_NOTE), "sources": _short_sources()}
