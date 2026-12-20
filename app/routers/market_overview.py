"""Market overview: breadth per index, sector returns for the heat map (both precomputed by app.market_overview after
the prices), and the reporting dates of index members in a week (estimates and releases, with the move on the day).

Derived from provider prices: shown, never exported."""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query

from app import market_overview as mo
from app import price_moves as pm
from app.db import connect
from app.i18n import pick, tl

router = APIRouter(tags=["prices"])

PERIOD_LABELS = {"1d": ("1 day", "1 Tag"), "1w": ("1 week", "1 Woche"), "1m": ("1 month", "1 Monat"),
                 "ytd": ("Year to date", "Seit Jahresbeginn"), "1y": ("1 year", "1 Jahr")}
REPORT_LABELS = {"ER": ("Earnings release", "Ergebnismeldung"), "IR": ("Interim report", "Zwischenbericht"),
                 "AR": ("Annual report", "Jahresbericht"), "annual": ("Annual report", "Jahresbericht"),
                 "interim": ("Interim report", "Zwischenbericht"), "quarterly": ("Quarterly report", "Quartalsbericht")}


def breadth_method() -> str:
    return tl(
        "Members as listed today (history before the first computation uses today's members). A member counts on a day "
        "with a close that day; advancers and decliners against its previous close; above the 50- or 200-day line: close "
        "above the mean of its last 50 or 200 closes (members with fewer closes are left out of that share); a new "
        "52-week high or low: close above the highest or below the lowest close of the previous 52 weeks. Adjusted "
        "closes where the provider gives them.",
        "Mitglieder laut heutiger Liste (die Historie vor der ersten Berechnung nutzt die heutigen Mitglieder). Ein "
        "Mitglied zählt an einem Tag mit einem Schlusskurs an diesem Tag; Gewinner und Verlierer gegenüber dem vorigen "
        "Schlusskurs; über der 50- bzw. 200-Tage-Linie: Schlusskurs über dem Mittel der letzten 50 bzw. 200 Schlusskurse "
        "(Mitglieder mit weniger Kursen zählen für diesen Anteil nicht); neues 52-Wochen-Hoch oder -Tief: Schlusskurs über "
        "dem höchsten bzw. unter dem tiefsten Schlusskurs der vorigen 52 Wochen. Bereinigte Schlusskurse, wo der Anbieter "
        "sie liefert.")


def sectors_method() -> str:
    return tl(
        "Return of each member from its last close on or before the start of the period to its latest close. Sectors "
        "follow OICS. Equal-weighted: the mean of the members' returns. Cap-weighted: weighted by market cap at the start "
        "of the period (latest market cap in EUR at ECB rates, divided by 1 + the return); members without a market cap "
        "are left out of it. Price returns without dividends.",
        "Rendite jedes Mitglieds vom letzten Schlusskurs am oder vor dem Beginn des Zeitraums bis zum jüngsten "
        "Schlusskurs. Sektoren nach OICS. Gleichgewichtet: Mittel der Renditen der Mitglieder. Nach Marktkapitalisierung "
        "gewichtet: Gewicht ist die Marktkapitalisierung zu Beginn des Zeitraums (jüngste Marktkapitalisierung in EUR zu "
        "EZB-Kursen, geteilt durch 1 + Rendite); Mitglieder ohne Marktkapitalisierung bleiben dabei außen vor. "
        "Kursrenditen ohne Dividenden.")


def _share(n: int | None, d: int | None) -> float | None:
    return n / d if n is not None and d else None


def breadth_item(r: dict) -> dict:
    """A market_breadth row with its shares (of the members counted for each)."""
    moved = r["advancers"] + r["decliners"] + r["unchanged"]
    return {"date": r["date"].isoformat(), "members": r["members"], "with_price": r["with_price"], "advancers": r["advancers"],
            "decliners": r["decliners"], "unchanged": r["unchanged"], "advancers_share": _share(r["advancers"], moved),
            "decliners_share": _share(r["decliners"], moved), "above_50": r["above_50"], "with_50": r["with_50"],
            "above_50_share": _share(r["above_50"], r["with_50"]), "above_200": r["above_200"], "with_200": r["with_200"],
            "above_200_share": _share(r["above_200"], r["with_200"]), "new_highs": r["new_highs"], "new_lows": r["new_lows"],
            "with_52w": r["with_52w"]}


def _index(conn, index: str) -> dict:
    r = conn.execute("select code, name, region from indices where code = %s", (index.upper(),)).fetchone()
    if not r:
        raise HTTPException(404, tl("Unknown index", "Unbekannter Index"))
    return r


@router.get("/v1/market/breadth")
def breadth(index: str | None = Query(None, description="index code, e.g. DAX; without: the latest day of every index"),
            history: bool = Query(False, description="1: the daily history as well"),
            days: int = Query(365, ge=5, le=3650, description="history: calendar days back from the latest day")) -> dict:
    """Market breadth of an index: advancers and decliners of the day, members above their 50- and 200-day lines, new
    52-week highs and lows; with history=1 the daily series."""
    with connect() as conn:
        if index is None:
            rows = conn.execute("""select distinct on (b.index_code) b.*, i.name, i.region from market_breadth b join indices i on i.code = b.index_code
                                   order by b.index_code, b.date desc""").fetchall()
            order = {r["code"]: r["sort_order"] for r in conn.execute("select code, sort_order from indices")}
            rows = sorted(rows, key=lambda r: (order.get(r["index_code"], 999), r["index_code"]))
            return {"indices": [{"index": r["index_code"], "name": r["name"], "region": r["region"], **breadth_item(r)} for r in rows],
                    "method": breadth_method()}
        ix = _index(conn, index)
        latest = conn.execute("select * from market_breadth where index_code = %s order by date desc limit 1", (ix["code"],)).fetchone()
        hist = []
        if history and latest:
            hist = conn.execute("select * from market_breadth where index_code = %s and date >= %s order by date",
                                (ix["code"], latest["date"] - timedelta(days=days))).fetchall()
    return {"index": ix["code"], "name": ix["name"], "latest": breadth_item(latest) if latest else None,
            "history": [breadth_item(r) for r in hist] if history else None, "method": breadth_method()}


@router.get("/v1/market/sectors")
def sectors(index: str | None = Query(None, description="index code (default: the first index with data, by rank)"),
            period: str = Query("1d", description="1d, 1w, 1m, ytd or 1y")) -> dict:
    """Sector returns of an index for the heat map: per OICS sector the equal- and cap-weighted return over the period,
    and each member's return with its market cap (EUR), largest first."""
    if period not in mo.PERIODS:
        raise HTTPException(422, tl("period must be 1d, 1w, 1m, ytd or 1y", "period muss 1d, 1w, 1m, ytd oder 1y sein"))
    with connect() as conn:
        if index:
            ix = _index(conn, index)
        else:
            ix = conn.execute("""select i.code, i.name, i.region from indices i where exists (select 1 from market_sector_returns s where s.index_code = i.code)
                                 order by i.sort_order, i.code limit 1""").fetchone()
            if not ix:
                return {"index": None, "name": None, "period": period, "as_of": None, "base_date": None, "total": None, "sectors": [],
                        "periods": list(mo.PERIODS), "method": sectors_method()}
        rows = conn.execute("""select s.*, n.name as sector_name from market_sector_returns s left join oics_nodes n on n.code = s.sector_code
                               where s.index_code = %s and s.period = %s""", (ix["code"], period)).fetchall()
        members = conn.execute(
            """select r.company_id::text, c.slug, c.name, r.ret, r.cap_eur, r.sector_code from market_member_returns r
               join companies c on c.id = r.company_id where r.index_code = %s and r.period = %s
               order by r.cap_eur desc nulls last, c.name""", (ix["code"], period)).fetchall()
    by: dict[str, list[dict]] = {}
    for m in members:
        by.setdefault(m["sector_code"], []).append({"company_id": m["company_id"], "slug": m["slug"], "name": m["name"],
                                                    "return": m["ret"], "cap_eur": m["cap_eur"]})

    def item(r: dict) -> dict:
        code = r["sector_code"]
        name = r["sector_name"] or (tl("Unclassified", "Ohne Zuordnung") if code == mo.UNCLASSIFIED else tl("Whole index", "Gesamter Index"))
        return {"code": code, "name": name, "members": r["members"], "with_return": r["with_return"], "return_equal": r["ret_equal"],
                "return_cap": r["ret_cap"], "cap_members": r["cap_members"], "cap_eur": r["cap_eur"], "advancers": r["advancers"],
                "decliners": r["decliners"]}

    total = next((r for r in rows if r["sector_code"] == mo.ALL), None)
    secs = sorted((r for r in rows if r["sector_code"] != mo.ALL), key=lambda r: (r["sector_code"] == mo.UNCLASSIFIED, -(r["cap_eur"] or 0), -r["members"]))
    return {"index": ix["code"], "name": ix["name"], "period": period, "period_label": pick(PERIOD_LABELS[period]),
            "as_of": total["as_of"].isoformat() if total else None,
            "base_date": total["base_date"].isoformat() if total and total["base_date"] else None,
            "total": item(total) if total else None, "sectors": [{**item(r), "companies": by.get(r["sector_code"], [])} for r in secs],
            "periods": list(mo.PERIODS), "method": sectors_method()}


def week_of(d: date) -> tuple[date, date]:
    start = d - timedelta(days=d.weekday())
    return start, start + timedelta(days=6)


@router.get("/v1/market/reports")
def reports(index: str | None = Query(None, description="index code; without: members of any index"),
            from_: date | None = Query(None, alias="from", description="default: Monday of this week"),
            to: date | None = Query(None, description="default: the Sunday after from"),
            limit: int = Query(300, ge=1, le=2000)) -> dict:
    """Reporting dates of index members in a week: releases already filed (earnings release, interim or annual report),
    with the share's move on the reporting day where it was abnormal, and the estimated dates still to come (app.calendar:
    estimates from filing cadence and legal deadlines, not announcements)."""
    f = from_ or week_of(date.today())[0]
    t = to or f + timedelta(days=6)
    if t < f or (t - f).days > 62:
        raise HTTPException(422, tl("to must be on or after from, at most 62 days later", "to muss am oder nach from liegen, höchstens 62 Tage später"))
    with connect() as conn:
        code = _index(conn, index)["code"] if index else None
        args = {"f": f, "t": t, "code": code, "types": list(pm.EARNINGS_TYPES), "limit": limit}
        members = "(select company_id from index_members where %(code)s::text is null or index_code = %(code)s)"
        reported = conn.execute(f"""
            select distinct on (f.company_id, f.released_at::date) f.company_id::text, f.id::text as filing_id, f.title, t.code as kind,
                   f.released_at, f.period_end
            from filings f join filing_types t on t.id = f.filing_type_id
            where f.company_id in {members} and t.code = any(%(types)s) and f.withdrawn_at is null
              and f.released_at >= %(f)s and f.released_at < %(t)s::date + 1
            order by f.company_id, f.released_at::date, t.code = 'ER' desc, f.released_at""", args).fetchall()
        expected = conn.execute(f"""
            select r.company_id::text, r.report_kind, r.period_end, r.expected_date, r.window_start, r.window_end, r.method
            from reporting_calendar r where r.company_id in {members} and r.expected_date between %(f)s and %(t)s""", args).fetchall()
        moves = conn.execute(f"""
            select company_id::text, date, earnings_date, ret, excess_ret, benchmark_code from price_move_events
            where kind = 'earnings_move' and company_id in {members} and earnings_date between %(f)s and %(t)s""", args).fetchall()
        cids = list({r["company_id"] for r in [*reported, *expected]})
        comp = {r["id"]: r for r in conn.execute(
            """select c.id::text, c.slug, c.name, c.country_code, array_agg(m.index_code order by i.sort_order) filter (where m.index_code is not null) as codes
               from companies c left join index_members m on m.company_id = c.id left join indices i on i.code = m.index_code
               where c.id = any(%s::uuid[]) group by c.id""", (cids,)).fetchall()}
    mv = {}
    for m in moves:
        mv.setdefault(m["company_id"], []).append(m)
    items = []
    done = set()
    for r in reported:
        c = comp[r["company_id"]]
        d = r["released_at"].date()
        move = next((m for m in mv.get(r["company_id"], []) if abs((m["earnings_date"] - d).days) <= 4), None)
        done.add(r["company_id"])
        items.append({"company_id": r["company_id"], "slug": c["slug"], "name": c["name"], "country_code": c["country_code"],
                      "indices": c["codes"] or [], "date": d.isoformat(), "status": "reported", "report_kind": r["kind"],
                      "label": pick(REPORT_LABELS[r["kind"]]), "filing_id": r["filing_id"], "title": r["title"],
                      "period_end": r["period_end"].isoformat() if r["period_end"] else None, "window_start": None, "window_end": None,
                      "method": None, "move": {"date": move["date"].isoformat(), "return": move["ret"], "excess_return": move["excess_ret"],
                                               "benchmark": move["benchmark_code"]} if move else None})
    for r in expected:
        if r["company_id"] in done:   # reported in this week already: the estimate is past
            continue
        c = comp[r["company_id"]]
        items.append({"company_id": r["company_id"], "slug": c["slug"], "name": c["name"], "country_code": c["country_code"],
                      "indices": c["codes"] or [], "date": r["expected_date"].isoformat(), "status": "expected", "report_kind": r["report_kind"],
                      "label": pick(REPORT_LABELS.get(r["report_kind"], ("Report", "Bericht"))), "filing_id": None, "title": None,
                      "period_end": r["period_end"].isoformat(), "window_start": r["window_start"].isoformat() if r["window_start"] else None,
                      "window_end": r["window_end"].isoformat() if r["window_end"] else None, "method": r["method"], "move": None})
    items.sort(key=lambda x: (x["date"], x["status"] != "reported", x["name"]))
    return {"index": code, "from": f.isoformat(), "to": t.isoformat(), "items": items[:limit], "total": len(items),
            "note": tl("Reported: results releases filed in this period (with the abnormal move on the reporting day, if any). "
                       "Expected: estimates from the filing cadence and legal deadlines, not announcements by the companies.",
                       "Berichtet: in diesem Zeitraum veröffentlichte Geschäftszahlen (mit der auffälligen Bewegung am Berichtstag, "
                       "falls es eine gab). Erwartet: Schätzungen aus dem bisherigen Veröffentlichungsrhythmus und gesetzlichen "
                       "Fristen, keine Ankündigungen der Unternehmen.")}
