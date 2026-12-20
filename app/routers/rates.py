"""FX reference rates and government yield curves (stored by app.rates).

    GET /v1/rates/fx/latest?base=EUR                          latest ECB reference rates, optionally against another base
    GET /v1/rates/fx?currency=USD&base=EUR&start=&end=&format=json|csv   daily history of one pair
    GET /v1/rates/fx/convert?amount=&from=&to=&date=          conversion with the rates of that day or the last day before
    GET /v1/rates/curves                                      curves with their latest day and points
    GET /v1/rates/curves/{id}?date=&compare=1w,1m,1y          a curve on a day, with earlier curves for comparison
    GET /v1/rates/curves/{id}/history?tenor=120&start=&format=json|csv   one tenor over time

The ECB publishes euro rates only. Any other base is a cross rate computed from two euro rates of the same day,
and the response says so.
"""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response

from app.db import connect
from app.i18n import pick, tl
from app.rates import CURVE_LABEL_DE, ECB_LIC, LICENCE_DE, cross_rate

router = APIRouter(tags=["market"])

FX_SOURCE = {"name": ("European Central Bank, euro foreign exchange reference rates", "Europäische Zentralbank, Euro-Referenzkurse"),
             "url": "https://data.ecb.europa.eu/data/datasets/EXR", "licence": (ECB_LIC, LICENCE_DE[ECB_LIC])}
CROSS_NOTE = ("Cross rate computed from two ECB euro reference rates of the same day; the ECB does not publish it.",
              "Kreuzkurs, berechnet aus zwei Euro-Referenzkursen der EZB desselben Tages; die EZB veröffentlicht ihn nicht.")
LOOKBACK_DAYS = 10  # weekends and TARGET holidays: use the last published day within this window
SHIFTS = {"1w": 7, "1m": 30, "3m": 91, "6m": 182, "1y": 365, "2y": 730, "5y": 1826}


def fx_source() -> dict:
    return {k: pick(v) for k, v in FX_SOURCE.items()}


def cross_note() -> str:
    return pick(CROSS_NOTE)


def rebase(per_eur: dict[str, float], base: str) -> dict[str, float]:
    """{currency: units per EUR} -> {currency: units per one unit of base}, including EUR itself."""
    rates = {"EUR": 1.0, **per_eur}
    if base not in rates:
        raise KeyError(base)
    return {c: cross_rate(rates[base], r) for c, r in sorted(rates.items()) if c != base}


def _ccy(v: str) -> str:
    v = (v or "").strip().upper()
    if len(v) != 3 or not v.isalpha():
        raise HTTPException(422, tl(f"not a currency code: {v!r}", f"kein Währungscode: {v!r}"))
    return v


def _csv(rows: list[list], head: list[str]) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    w.writerows(rows)
    return Response(buf.getvalue(), media_type="text/csv")


def _rates_on(conn, day: date | None) -> tuple[date, dict[str, float]]:
    row = conn.execute(
        "select max(day) d from fx_rates where source = 'ecb' and base = 'EUR' and (%(d)s::date is null or (day <= %(d)s and day > %(d)s::date - %(lb)s))",
        {"d": day, "lb": LOOKBACK_DAYS}).fetchone()
    if not row or not row["d"]:
        raise HTTPException(404, tl("no ECB reference rates for that day or the days before", "keine EZB-Referenzkurse für diesen Tag oder die Tage davor")
                            if day else tl("no FX rates loaded yet", "noch keine Wechselkurse geladen"))
    rows = conn.execute("select currency, rate from fx_rates where source = 'ecb' and base = 'EUR' and day = %s", (row["d"],)).fetchall()
    return row["d"], {r["currency"]: float(r["rate"]) for r in rows}


@router.get("/v1/rates/fx/latest")
def fx_latest(base: str = "EUR", date_: date | None = Query(None, alias="date")):
    base = _ccy(base)
    with connect() as conn:
        day, per_eur = _rates_on(conn, date_)
    try:
        rates = rebase(per_eur, base)
    except KeyError:
        raise HTTPException(404, tl(f"no ECB reference rate for {base} on {day}", f"kein EZB-Referenzkurs für {base} am {day}")) from None
    return {"date": day.isoformat(), "base": base, "rates": rates, "source": fx_source(), "note": None if base == "EUR" else cross_note()}


@router.get("/v1/rates/fx")
def fx_history(currency: str, base: str = "EUR", start: date | None = None, end: date | None = None, format: str = Query("json", pattern="^(json|csv)$")):
    cur, base = _ccy(currency), _ccy(base)
    if cur == base:
        raise HTTPException(422, tl("currency and base are the same", "Währung und Basiswährung sind gleich"))
    with connect() as conn:
        rows = conn.execute(
            """with r as (select day, currency, rate from fx_rates where source = 'ecb' and base = 'EUR'
                            and (%(s)s::date is null or day >= %(s)s) and (%(e)s::date is null or day <= %(e)s)),
                    d as (select distinct day from r)
               select d.day, coalesce(b.rate, case when %(b)s = 'EUR' then 1 end) b, coalesce(c.rate, case when %(c)s = 'EUR' then 1 end) c
               from d left join r b on b.day = d.day and b.currency = %(b)s left join r c on c.day = d.day and c.currency = %(c)s
               order by d.day""", {"s": start, "e": end, "b": base, "c": cur}).fetchall()
    obs = [(r["day"].isoformat(), round(cross_rate(float(r["b"]), float(r["c"])), 8)) for r in rows if r["b"] and r["c"]]
    if not obs:
        raise HTTPException(404, tl(f"no ECB reference rates for {cur} against {base}", f"keine EZB-Referenzkurse für {cur} gegen {base}"))
    if format == "csv":
        return _csv([[d, v, base, cur, FX_SOURCE["name"][0], FX_SOURCE["licence"][0]] for d, v in obs], ["date", "rate", "base", "currency", "source", "licence"])
    return {"base": base, "currency": cur, "unit": tl(f"{cur} per {base}", f"{cur} je {base}"), "observations": obs, "source": fx_source(),
            "note": None if "EUR" in (base, cur) else cross_note()}


@router.get("/v1/rates/fx/convert")
def fx_convert(amount: float, from_: str = Query(..., alias="from"), to: str = Query(...), date_: date | None = Query(None, alias="date")):
    f, t = _ccy(from_), _ccy(to)
    with connect() as conn:
        day, per_eur = _rates_on(conn, date_)
    rates = {"EUR": 1.0, **per_eur}
    missing = [c for c in (f, t) if c not in rates]
    if missing:
        raise HTTPException(404, tl(f"no ECB reference rate for {', '.join(missing)} on {day}", f"kein EZB-Referenzkurs für {', '.join(missing)} am {day}"))
    rate = cross_rate(rates[f], rates[t])
    return {"amount": amount, "from": f, "to": t, "rate": rate, "result": amount * rate, "rate_date": day.isoformat(),
            "requested_date": date_.isoformat() if date_ else None, "source": fx_source(), "note": None if "EUR" in (f, t) else cross_note()}


def _curve(conn, cid: str) -> dict:
    c = conn.execute("select * from yield_curves where id = %s", (cid,)).fetchone()
    if not c:
        raise HTTPException(404, tl(f"unknown curve {cid!r}", f"unbekannte Zinskurve {cid!r}"))
    return c


def _snapshot(conn, cid: str, day: date | None) -> dict | None:
    d = conn.execute("select day from yield_curve_points where curve_id = %s and (%s::date is null or day <= %s) order by day desc limit 1",
                     (cid, day, day)).fetchone()
    if not d:
        return None
    pts = conn.execute("select tenor_months, value from yield_curve_points where curve_id = %s and day = %s order by tenor_months",
                       (cid, d["day"])).fetchall()
    return {"date": d["day"].isoformat(), "points": [{"tenor_months": float(p["tenor_months"]), "value": float(p["value"])} for p in pts]}


def _meta(c: dict) -> dict:
    out = {k: c[k] for k in ("id", "label", "source", "source_url", "licence", "kind", "currency", "country")}
    out["label"] = pick((c["label"], CURVE_LABEL_DE.get(c["id"], c["label"])))
    out["licence"] = pick((c["licence"], LICENCE_DE.get(c["licence"], c["licence"])))
    return out


@router.get("/v1/rates/curves")
def curves():
    with connect() as conn:
        out = []
        for c in conn.execute("select * from yield_curves order by currency, id").fetchall():
            out.append({**_meta(c), "latest": _snapshot(conn, c["id"], None)})
    return out


def shifted(day: date, code: str) -> date:
    if code not in SHIFTS:
        raise HTTPException(422, tl(f"compare must be among {', '.join(SHIFTS)}", f"compare muss einer der Werte {', '.join(SHIFTS)} sein"))
    return day - timedelta(days=SHIFTS[code])


@router.get("/v1/rates/curves/{curve_id}")
def curve(curve_id: str, date_: date | None = Query(None, alias="date"), compare: str = "1m,1y"):
    with connect() as conn:
        c = _curve(conn, curve_id)
        snap = _snapshot(conn, curve_id, date_)
        if not snap:
            raise HTTPException(404, tl("no points for that day or before", "keine Werte für diesen Tag oder davor"))
        base = date.fromisoformat(snap["date"])
        earlier = []
        for code in [x.strip() for x in compare.split(",") if x.strip()]:
            s = _snapshot(conn, curve_id, shifted(base, code))
            if s:
                earlier.append({"shift": code, **s})
    return {**_meta(c), **snap, "compare": earlier}


@router.get("/v1/rates/curves/{curve_id}/history")
def curve_history(curve_id: str, tenor: float = Query(120, gt=0), start: date | None = None, end: date | None = None,
                  format: str = Query("json", pattern="^(json|csv)$")):
    with connect() as conn:
        c = _curve(conn, curve_id)
        rows = conn.execute(
            """select day, value from yield_curve_points where curve_id = %s and tenor_months = %s
                 and (%s::date is null or day >= %s) and (%s::date is null or day <= %s) order by day""",
            (curve_id, tenor, start, start, end, end)).fetchall()
    obs = [(r["day"].isoformat(), float(r["value"])) for r in rows]
    if not obs:
        raise HTTPException(404, tl(f"no {tenor:g}-month points on curve {curve_id}", f"keine Werte mit {tenor:g} Monaten Laufzeit auf der Kurve {curve_id}"))
    if format == "csv":
        return _csv([[d, v, tenor, curve_id, c["source"], c["licence"]] for d, v in obs], ["date", "value_pct", "tenor_months", "curve", "source", "licence"])
    return {**_meta(c), "tenor_months": tenor, "unit": "%", "observations": obs}
