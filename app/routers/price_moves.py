"""News and price moves: abnormal daily moves against the benchmark, the headline that explains them (or none), the
scorecard of unexplained moves, and the lead/lag of news volume and moves (app/price_moves.py).

Derived from provider prices: shown, never exported. Headlines are metadata with a link to the outlet."""
from datetime import UTC, date, timedelta

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app import price_moves as pm
from app.core.config import _get
from app.core.singleflight import Flight
from app.db import connect
from app.i18n import pick, tl
from app.main import _company_id

router = APIRouter(tags=["prices"])

KINDS = ("explained", "silent_divergence", "earnings_move", "news_without_move")
MOVE_KINDS = ("explained", "silent_divergence", "earnings_move")   # kind=moves
LIVE_DAYS = 5   # an event first seen within 5 calendar days of its date was detected by the running job, not a backfill
# lead/lag reads up to ten years of bars and headlines: one computation per company and window for all concurrent
# callers, reused for LEAD_LAG_CACHE_S seconds (the inputs change once a day; 0 = off)
_lead_lag_flight = Flight("lead_lag", ttl=float(_get("LEAD_LAG_CACHE_S", "600") or 600))


def method_text() -> str:
    return tl(
        f"A move is abnormal when the share's daily return minus {'beta times ' if pm.beta_enabled() else ''}its benchmark index's return reaches max({pm.MIN_MOVE:.0%}, "
        f"{pm.SIGMAS:g} standard deviations of that excess return over the previous {pm.WINDOW} trading days). It is explained "
        "when a headline naming the company (match confidence at least 0.7) reaches the market on that day or the day before: "
        "a headline published before the close of the home exchange counts for that day, a later one for the next trading day. "
        "A move on the trading day a results release (earnings release, interim or annual report) reaches the market, or on "
        "the day after, is marked as a reporting-day move instead. "
        + ("Beta: from the previous 250 trading days (at least 60), shrunk towards 1; else 1. " if pm.beta_enabled() else "")
        + "Correlation in time, not proof of cause.",
        f"Eine Bewegung ist auffällig, wenn die Tagesrendite der Aktie abzüglich {'Beta mal ' if pm.beta_enabled() else ''}der Rendite ihres Vergleichsindex "
        f"max({pm.MIN_MOVE:.0%}, {pm.SIGMAS:g} Standardabweichungen dieser Überrendite der vorigen {pm.WINDOW} Handelstage) erreicht. "
        "Sie gilt als erklärt, wenn eine Meldung, die das Unternehmen nennt (Treffersicherheit mindestens 0,7), am selben oder am "
        "vorigen Handelstag auf den Markt trifft: vor Handelsschluss der Heimatbörse veröffentlicht zählt für diesen Tag, später "
        "für den nächsten Handelstag. Eine Bewegung am Handelstag, an dem Geschäftszahlen (Ergebnismeldung, Zwischen- oder "
        "Jahresbericht) auf den Markt treffen, oder am Tag danach gilt stattdessen als Bewegung zu Quartalszahlen. "
        + ("Beta: aus den vorigen 250 Handelstagen (mindestens 60), Richtung 1 geschrumpft; sonst 1. " if pm.beta_enabled() else "")
        + "Zeitliches Zusammentreffen, kein Beweis für eine Ursache.")


def kind_label(kind: str) -> str:
    return {"explained": tl("Explained by a headline", "Durch eine Meldung erklärt"),
            "silent_divergence": tl("No news found", "Keine Nachricht gefunden"),
            "earnings_move": tl("Results day", "Quartalszahlen"),
            "news_without_move": tl("News without an abnormal move", "Meldung ohne auffällige Bewegung")}[kind]


class NewsRef(BaseModel):
    id: str
    title: str
    url: str
    source_name: str
    published_at: str
    effective_trading_day: str | None = None


class Benchmark(BaseModel):
    code: str
    name: str


SELECT = """
select e.company_id::text, c.name as company_name, c.slug as company_slug, e.date, e.kind, e.ret::float8, e.benchmark_code,
       e.benchmark_ret::float8, e.excess_ret::float8, e.sigma::float8, e.threshold::float8, e.news_count, e.later_lag_days,
       e.followup_1d, e.followup_3d, e.detected_at, e.beta::float8,
       n.id::text as n_id, n.title as n_title, n.url as n_url, n.source_name as n_source, n.published_at as n_pub, n.effective_trading_day as n_day,
       l.id::text as l_id, l.title as l_title, l.url as l_url, l.source_name as l_source, l.published_at as l_pub, l.effective_trading_day as l_day,
       e.earnings_date, e.earnings_kind, ef.id::text as ef_id, ef.title as ef_title, ef.source_url as ef_url
from price_move_events e join companies c on c.id = e.company_id
left join news_items n on n.id = e.news_id
left join news_items l on l.id = e.later_news_id
left join filings ef on ef.id = e.earnings_filing_id
"""

EARNINGS_KINDS = {"ER": ("Earnings release", "Ergebnismeldung"), "IR": ("Interim report", "Zwischenbericht"),
                  "AR": ("Annual report", "Jahresbericht")}


def _earnings(r: dict) -> dict | None:
    """The release behind a reporting-day move: its trading day, filing type and the filing (link in the app)."""
    if not r.get("earnings_date"):
        return None
    return {"date": r["earnings_date"].isoformat(), "kind": r["earnings_kind"], "label": pick(EARNINGS_KINDS.get(r["earnings_kind"] or "")),
            "filing_id": r.get("ef_id"), "title": r.get("ef_title"), "url": r.get("ef_url")}


def _news(r: dict, p: str) -> dict | None:
    if not r[f"{p}_id"]:
        return None
    day = r[f"{p}_day"]
    return NewsRef(id=r[f"{p}_id"], title=r[f"{p}_title"], url=r[f"{p}_url"], source_name=r[f"{p}_source"],
                   published_at=r[f"{p}_pub"].astimezone(UTC).strftime("%Y-%m-%dT%H:%MZ"),
                   effective_trading_day=day.isoformat() if day else None).model_dump()


def _event(r: dict) -> dict:
    ex, sg = r["excess_ret"], r["sigma"]
    return {"company_id": r["company_id"], "company_name": r["company_name"], "company_slug": r["company_slug"],
            "date": r["date"].isoformat(), "kind": r["kind"], "label": kind_label(r["kind"]), "return": r["ret"],
            "benchmark": r["benchmark_code"], "benchmark_return": r["benchmark_ret"], "excess_return": ex, "sigma": sg,
            "threshold": r["threshold"], "z": ex / sg if ex is not None and sg else None,
            "news": _news(r, "n"), "news_count": r["news_count"], "later_news": _news(r, "l"), "later_lag_days": r["later_lag_days"],
            "followup_1d": r["followup_1d"], "followup_3d": r["followup_3d"], "detected_at": r["detected_at"].isoformat(),
            "beta": r["beta"], "earnings": _earnings(r)}


def _kinds(kind: str | None) -> list[str]:
    if kind in (None, "", "all"):
        return list(KINDS)
    if kind == "moves":
        return list(MOVE_KINDS)
    if kind == "news_moves":   # abnormal moves outside reporting days
        return ["explained", "silent_divergence"]
    if kind not in KINDS:
        raise HTTPException(422, tl("kind must be all, moves, news_moves, explained, silent_divergence, earnings_move or news_without_move",
                                    "kind muss all, moves, news_moves, explained, silent_divergence, earnings_move oder news_without_move sein"))
    return [kind]


def _benchmark(conn, cid: str) -> dict | None:
    st = conn.execute("select benchmark_code from price_move_state where company_id = %s", (cid,)).fetchone()
    code = st["benchmark_code"] if st and st["benchmark_code"] else pm.benchmark_for(conn, cid)
    if not code:
        return None
    r = conn.execute("select code, name from indices where code = %s", (code,)).fetchone()
    return Benchmark(code=r["code"], name=r["name"]).model_dump() if r else None


@router.get("/v1/companies/{key}/price-moves")
def company_moves(key: str, from_: date | None = Query(None, alias="from"), to: date | None = None,
                  kind: str | None = Query(None, description="all (default), moves, news_moves (moves outside reporting days), explained, "
                                                      "silent_divergence, earnings_move, news_without_move"),
                  limit: int = Query(250, ge=1, le=2000)) -> dict:
    """Abnormal moves of one company (newest first): return, benchmark return, excess return, threshold, the headline
    that explains the move or none, and for unexplained moves whether a headline followed within 1 and 3 trading days."""
    kinds = _kinds(kind)
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(SELECT + """ where e.company_id = %s and e.kind = any(%s)
              and (%s::date is null or e.date >= %s::date) and (%s::date is null or e.date <= %s::date)
              order by e.date desc, e.kind limit %s""", (cid, kinds, from_, from_, to, to, limit)).fetchall()
        bench = _benchmark(conn, cid)
    return {"company_id": cid, "benchmark": bench, "method": method_text(), "events": [_event(r) for r in rows]}


@router.get("/v1/companies/{key}/price-moves/lead-lag")
def company_lead_lag(key: str, days: int = Query(730, ge=90, le=3650)) -> dict:
    """Exploratory: Pearson r between the daily number of headlines and the absolute excess return, at lags -3..+3
    trading days (positive: headlines first), with 95 % Fisher-z intervals. A lag counts only with n >= 60 and an interval
    that excludes 0; otherwise the answer says that no relationship was found. Correlation, not cause."""
    with connect() as conn:
        cid = _company_id(conn, key)
    res, bench, first = _lead_lag_flight.get((cid, days), lambda: _lead_lag_compute(cid, days))
    return {"company_id": cid, "benchmark": bench, "from": first, **res,
            "verdict": lead_lag_verdict(res),
            "method": tl("Pearson r between the daily headline count and |excess return|, lags -3..+3 trading days, 95 % Fisher-z interval. Exploratory: correlation, not cause.",
                         "Pearson-r zwischen täglicher Meldungszahl und |Überrendite|, Verschiebung -3..+3 Handelstage, 95-%-Fisher-z-Intervall. Explorativ: Korrelation, keine Ursache.")}


def _lead_lag_compute(cid: str, days: int) -> tuple[dict, str | None, str | None]:
    """The language-neutral part of the lead/lag answer: (result, benchmark code, first bar date)."""
    with connect() as conn:
        ps = conn.execute("select provider from price_symbols where company_id = %s and status = 'ok'", (cid,)).fetchone()
        if not ps:
            raise HTTPException(404, tl("No price data for this company in this instance", "Für dieses Unternehmen liegen in dieser Instanz keine Kursdaten vor"))
        since = date.today() - timedelta(days=days)
        bars = conn.execute("""select date, close::float8 as close, adj_close::float8 as adj from price_bars
                               where company_id = %s and provider = %s and date >= %s order by date""", (cid, ps["provider"], since)).fetchall()
        bench = pm.benchmark_for(conn, cid)
        levels = pm.load_levels(conn, bench, since) if bench else []
        # one count per story and day (app.news_cluster): syndicated copies and further reports of one event count once
        news = conn.execute("""select distinct on (effective_trading_day, coalesce(story_id, id)) effective_trading_day
                               from news_items where company_id = %s and effective_trading_day >= %s and match_confidence >= %s
                                 and coalesce(event_type, '') <> all(%s)""",
                            (cid, since, pm.NEWS_MIN_CONFIDENCE, list(pm.EXCLUDED_EVENT_TYPES))).fetchall()
    dates = [b["date"] for b in bars]
    days_ = pm.excess_days([(b["date"], b["close"], b["adj"]) for b in bars], levels)
    counts = [len(x) for x in pm.bucket_news(dates, [dict(r) for r in news])]
    res = pm.lead_lag(counts, [d.excess for d in days_])
    return res, bench, dates[0].isoformat() if dates else None


def lead_lag_verdict(res: dict) -> str:
    b = res["best"]
    if not res["enough_data"]:
        return tl(f"Too few observations (fewer than {res['min_n']} trading days with prices and news counts).",
                  f"Zu wenige Beobachtungen (weniger als {res['min_n']} Handelstage mit Kursen und Meldungszahlen).")
    if b is None:
        return tl("No clear relationship: at no lag does the 95 % interval exclude zero.",
                  "Kein klarer Zusammenhang: bei keiner Verschiebung schließt das 95-%-Intervall die Null aus.")
    if b["lag"] > 0:
        return tl(f"News leads the moves by {b['lag']} trading day(s) (r = {b['r']:.2f}, n = {b['n']}).",
                  f"Meldungen laufen den Bewegungen {b['lag']} Handelstag(e) voraus (r = {b['r']:.2f}, n = {b['n']}).")
    if b["lag"] < 0:
        return tl(f"Moves lead the news by {-b['lag']} trading day(s) (r = {b['r']:.2f}, n = {b['n']}).",
                  f"Bewegungen laufen den Meldungen {-b['lag']} Handelstag(e) voraus (r = {b['r']:.2f}, n = {b['n']}).")
    return tl(f"News and moves fall on the same trading day (r = {b['r']:.2f}, n = {b['n']}).",
              f"Meldungen und Bewegungen fallen auf denselben Handelstag (r = {b['r']:.2f}, n = {b['n']}).")


@router.get("/v1/market/moves")
def market_moves(index: str | None = Query(None, description="index code, e.g. DAX"), on: date | None = Query(None, alias="date"),
                 kind: str | None = Query("moves", description="moves (default), all, news_moves (moves outside reporting days), explained, "
                                                         "silent_divergence, earnings_move (moves on or after a results release), news_without_move"),
                 limit: int = Query(50, ge=1, le=500)) -> dict:
    """Abnormal moves across companies on one day (default: the latest day with any), largest excess return first;
    filter by index membership."""
    kinds = _kinds(kind)
    code = index.upper() if index else None
    with connect() as conn:
        if code and not conn.execute("select 1 from indices where code = %s", (code,)).fetchone():
            raise HTTPException(404, tl("Unknown index", "Unbekannter Index"))
        member = " and e.company_id in (select company_id from index_members where index_code = %(code)s)" if code else ""
        if on is None:
            on = conn.execute(f"select max(e.date) as d from price_move_events e where e.kind = any(%(kinds)s){member}",
                              {"kinds": kinds, "code": code}).fetchone()["d"]
        rows = [] if on is None else conn.execute(
            SELECT + f" where e.date = %(on)s and e.kind = any(%(kinds)s){member} order by abs(e.excess_ret) desc nulls last limit %(limit)s",
            {"on": on, "kinds": kinds, "code": code, "limit": limit}).fetchall()
    return {"date": on.isoformat() if on else None, "index": code, "method": method_text(), "events": [_event(r) for r in rows]}


def scorecard_stats(rows: list[dict]) -> dict:
    """Counts of the scorecard from (kind, followup_1d, followup_3d, later_lag_days) rows."""
    moves = [r for r in rows if r["kind"] != "news_without_move"]
    silent = [r for r in moves if r["kind"] == "silent_divergence"]
    out = {"moves": len(moves), "explained": sum(r["kind"] == "explained" for r in moves), "silent_divergence": len(silent),
           "earnings_move": sum(r["kind"] == "earnings_move" for r in moves), "news_without_move": len(rows) - len(moves)}
    news_moves = out["moves"] - out["earnings_move"]   # the share is of the moves outside reporting days
    out["explained_share"] = out["explained"] / news_moves if news_moves else None
    for k in pm.FOLLOWUP:
        checked = [r for r in silent if r[f"followup_{k}d"] is not None]
        later = sum(bool(r[f"followup_{k}d"]) for r in checked)
        out[f"checked_{k}d"] = len(checked)
        out[f"later_explained_{k}d"] = later
        out[f"later_explained_share_{k}d"] = later / len(checked) if checked else None
    out["late_indexed_same_day"] = sum(r["later_lag_days"] == 0 for r in silent)
    return out


def pooled_rates(strata: list[dict]) -> dict:
    """Base rate and lift over companies: shares from the summed days, the lift pooled by Mantel-Haenszel."""
    s = [(r["move_news_days"] or 0, r["move_days"] or 0, r["base_news_days"] or 0, r["base_days"] or 0) for r in strata]
    out = pm.rates_summary(sum(x[1] for x in s), sum(x[0] for x in s), sum(x[3] for x in s), sum(x[2] for x in s), strata=s)
    return {**out, "companies": len(s), "window_bars": pm.BASE_WINDOW, "note": rates_note()}


def rates_note() -> str:
    return tl(f"Base rate: share of normal trading days (no abnormal move) with a relevant headline on the day or the day before, "
              f"over the last {pm.BASE_WINDOW} trading days. Lift: that share on days with an abnormal move divided by the base "
              "rate, with a 95 % interval (log method; over several companies the Mantel-Haenszel ratio). A lift whose interval "
              "lies above 1 means headlines come with moves more often than chance; routine disclosures (voting rights, "
              "directors' dealings, investor dates) are not counted, and reporting days (a results release on the day or "
              "the day before) are left out on both sides.",
              f"Basisrate: Anteil normaler Handelstage (ohne auffällige Bewegung) mit einer relevanten Meldung am selben oder "
              f"vorigen Tag, über die letzten {pm.BASE_WINDOW} Handelstage. Lift: derselbe Anteil an Tagen mit auffälliger Bewegung "
              "geteilt durch die Basisrate, mit 95-%-Intervall (Log-Methode; über mehrere Unternehmen das Mantel-Haenszel-Verhältnis). "
              "Liegt das Intervall über 1, kommen Meldungen öfter mit Bewegungen als zufällig; Routinemeldungen (Stimmrechte, "
              "Directors' Dealings, Termine für Anleger) zählen nicht, und Berichtstage (Geschäftszahlen am selben oder vorigen "
              "Tag) bleiben auf beiden Seiten außen vor.")


@router.get("/v1/companies/{key}/price-moves/scorecard")
def company_scorecard(key: str, days: int = Query(365, ge=7, le=730)) -> dict:
    """One company: the counts of the scorecard over the last 'days' days, the base rate of relevant news on normal
    trading days, P(news | abnormal move), the lift with its 95 % interval, and the beta used for the excess return."""
    since = date.today() - timedelta(days=days)
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute("""select kind, followup_1d, followup_3d, later_lag_days, (detected_at::date - date) <= %s as live
                               from price_move_events where company_id = %s and date >= %s""", (LIVE_DAYS, cid, since)).fetchall()
        st = conn.execute("""select beta::float8, move_days, move_news_days, base_days, base_news_days, computed_at, benchmark_code
                             from price_move_state where company_id = %s""", (cid,)).fetchone()
    rates = None
    if st and st["base_days"] is not None:
        rates = {**pm.rates_summary(st["move_days"], st["move_news_days"], st["base_days"], st["base_news_days"]),
                 "window_bars": pm.BASE_WINDOW, "computed_at": st["computed_at"].isoformat(), "note": rates_note()}
    return {"company_id": cid, "days": days, "since": since.isoformat(), "benchmark": st["benchmark_code"] if st else None,
            "beta": st["beta"] if st else None, "beta_enabled": pm.beta_enabled(), "all": scorecard_stats(rows),
            "live": scorecard_stats([r for r in rows if r["live"]]), "news_rates": rates, "method": method_text()}


@router.get("/v1/market/moves/scorecard")
def scorecard(days: int = Query(90, ge=7, le=730), index: str | None = None) -> dict:
    """How good the signal is over the last 'days' days: the share of abnormal moves explained by a headline, and how
    many unexplained moves (silent divergences) got a headline within 1 and 3 trading days after all. 'live' counts only
    moves the running job saw within a few days (a backfill of history knows every later headline in advance)."""
    code = index.upper() if index else None
    since = date.today() - timedelta(days=days)
    with connect() as conn:
        member = " and company_id in (select company_id from index_members where index_code = %(code)s)" if code else ""
        rows = conn.execute(f"""select kind, followup_1d, followup_3d, later_lag_days, (detected_at::date - date) <= %(live)s as live
                                from price_move_events where date >= %(since)s{member}""",
                            {"since": since, "code": code, "live": LIVE_DAYS}).fetchall()
        strata = conn.execute(f"""select move_news_days, move_days, base_news_days, base_days from price_move_state
                                  where base_days is not null{member}""", {"code": code}).fetchall()
    return {"days": days, "since": since.isoformat(), "index": code, "all": scorecard_stats(rows),
            "live": scorecard_stats([r for r in rows if r["live"]]), "news_rates": pooled_rates(strata), "method": method_text(),
            "note": tl(f"'live': moves the job first saw within {LIVE_DAYS} days of their date. Shares are of the moves checked so far; a move is checked after 1 and 3 further trading days.",
                       f"'live': Bewegungen, die der Job binnen {LIVE_DAYS} Tagen nach ihrem Datum zuerst gesehen hat. Anteile beziehen sich auf die bisher geprüften Bewegungen; geprüft wird nach 1 und 3 weiteren Handelstagen.")}
