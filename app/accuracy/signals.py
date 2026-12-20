"""Own signals with a rule fixed in advance, resolved later as yes / no / void (the track record of the signals).

Rules (RULE_VERSION v1; a changed rule gets a new version, rows of the old one keep their wording):

    fair_value_under   point-in-time DCF value per share (base case, app.analysis.fair_value) at least 25 % above the
                       share price on the next trading day after the annual report: the share beats its benchmark index
    fair_value_over    the fair value at least 25 % below the price: the share trails its benchmark
    piotroski_high     Piotroski F-score 8 or 9 (at least 8 of 9 signals computable) from the figures published by the
                       report date: the share beats its benchmark
    piotroski_low      F-score 0 to 2 (same inputs): the share trails its benchmark
    dss_strong         decision-support total (neutral profile, app.dss) of 70 or more on the monthly run: beats
    dss_weak           total below 50: trails

Each is checked after 6 and after 12 months: excess return = share return - benchmark index return between the first
close after the signal day and the last close on or before the due day. "Beats" is yes when the excess return is
above 0, "trails" when it is below 0. Benchmark: the company's highest-ranked index with stored levels, else the
main index of the country its price listing trades in, else its own country's, else the European one
(app.price_moves.benchmark_for); index closes from the best provider that has them (app.indices.levels_by_date). Share returns include dividends
(adjusted close) against the performance indices DAX, MDAX, SDAX and TecDAX, and are price returns elsewhere,
because the other indices are price indices.

Void: no close within 7 days before the due day (delisted, suspended, data gap) or no benchmark level, once the due
day is GRACE_DAYS past; until then the row stays open. A void for missing data is checked again on later runs (the
same mechanical rule for every row), so a benchmark loaded later still settles it.

Origin: live when the row was recorded within LIVE_DAYS of the signal day (the rule was applied before the outcome
could be known); reconstructed when it was recomputed from point-in-time data afterwards (a backtest: survivorship
bias, today's index membership, today's equity risk premium and beta in the fair value). The aggregates keep both apart.
"""
from __future__ import annotations

import time
from datetime import date, timedelta

from psycopg.types.json import Jsonb

from app.accuracy import RULE_VERSION, add_months

HORIZONS = (6, 12)
FV_MARGIN = 0.25
PIOTROSKI_HIGH, PIOTROSKI_LOW, PIOTROSKI_MIN_INPUTS = 8, 2, 8
DSS_STRONG, DSS_WEAK = 70.0, 50.0
LIVE_DAYS = 7
START_GAP_DAYS = 10      # the first close after the signal day must come within this many days
END_STALE_DAYS = 7       # the last close on or before the due day may be this old
GRACE_DAYS = 60          # an outcome without data this long after the due day is void
SETTLE_DAYS = 3          # due rows are checked from this many days after the due day (late bars)
TOTAL_RETURN_INDICES = {"DAX", "MDAX", "SDAX", "TECDAX"}
RETRY_VOID = ("no close near the due day", "no benchmark index level", "no close after the signal day")

RULES = {
    "fair_value_under": ("outperform", ("Point-in-time fair value per share (DCF base case) at least 25 % above the share price on the "
                                        "next trading day after the annual report: the share beats its benchmark index.",
                                        "Fairer Wert je Aktie zum damaligen Zeitpunkt (DCF-Basisfall) mindestens 25 % über dem Kurs am "
                                        "Handelstag nach dem Geschäftsbericht: Die Aktie schlägt ihren Vergleichsindex.")),
    "fair_value_over": ("underperform", ("Point-in-time fair value per share at least 25 % below the share price on the next trading day "
                                         "after the annual report: the share trails its benchmark index.",
                                         "Fairer Wert je Aktie zum damaligen Zeitpunkt mindestens 25 % unter dem Kurs am Handelstag nach "
                                         "dem Geschäftsbericht: Die Aktie bleibt hinter ihrem Vergleichsindex zurück.")),
    "piotroski_high": ("outperform", ("Piotroski F-score of 8 or 9 (at least 8 of 9 signals computable) from the figures published by the "
                                      "report date: the share beats its benchmark index.",
                                      "Piotroski-F-Score von 8 oder 9 (mindestens 8 von 9 Signalen berechenbar) aus den bis zum Berichtstag "
                                      "veröffentlichten Zahlen: Die Aktie schlägt ihren Vergleichsindex.")),
    "piotroski_low": ("underperform", ("Piotroski F-score of 0 to 2 (at least 8 of 9 signals computable) from the figures published by "
                                       "the report date: the share trails its benchmark index.",
                                       "Piotroski-F-Score von 0 bis 2 (mindestens 8 von 9 Signalen berechenbar) aus den bis zum Berichtstag "
                                       "veröffentlichten Zahlen: Die Aktie bleibt hinter ihrem Vergleichsindex zurück.")),
    "dss_strong": ("outperform", ("Decision-support total of 70 or more (neutral profile) on the monthly run: the share beats its "
                                  "benchmark index.",
                                  "Gesamtwert der Entscheidungshilfe von 70 oder mehr (neutrales Profil) beim Monatslauf: Die Aktie "
                                  "schlägt ihren Vergleichsindex.")),
    "dss_weak": ("underperform", ("Decision-support total below 50 (neutral profile) on the monthly run: the share trails its "
                                  "benchmark index.",
                                  "Gesamtwert der Entscheidungshilfe unter 50 (neutrales Profil) beim Monatslauf: Die Aktie bleibt "
                                  "hinter ihrem Vergleichsindex zurück.")),
}


def horizon_text(months: int) -> tuple[str, str]:
    return (f"Checked {months} months after the signal day.", f"Geprüft {months} Monate nach dem Signaltag.")


def rule_text(signal: str, months: int) -> str:
    return f"{RULES[signal][1][0]} {horizon_text(months)[0]}"


def classify_fair_value(fair: float | None, price: float | None) -> tuple[str | None, float | None]:
    """(signal or None, margin = fair / price - 1). Pure."""
    if fair is None or not price or price <= 0:
        return None, None
    margin = fair / price - 1
    if margin >= FV_MARGIN:
        return "fair_value_under", margin
    if margin <= -FV_MARGIN:
        return "fair_value_over", margin
    return None, margin


def classify_piotroski(value: float | None, n_inputs: int | None) -> str | None:
    if value is None or (n_inputs or 0) < PIOTROSKI_MIN_INPUTS:
        return None
    if value >= PIOTROSKI_HIGH:
        return "piotroski_high"
    if value <= PIOTROSKI_LOW:
        return "piotroski_low"
    return None


def classify_dss(total: float | None) -> str | None:
    if total is None:
        return None
    return "dss_strong" if total >= DSS_STRONG else "dss_weak" if total < DSS_WEAK else None


def rows_for(signal: str, cid: str, issued_on: date, today: date, basis: dict) -> list[dict]:
    """One row per horizon, with the rule as fixed now."""
    exp = RULES[signal][0]
    origin = "live" if (today - issued_on).days <= LIVE_DAYS else "reconstructed"
    return [{"signal": signal, "origin": origin, "company_id": cid, "issued_on": issued_on, "horizon_months": h,
             "expectation": exp, "rule_version": RULE_VERSION, "rule": rule_text(signal, h), "basis": basis,
             "due_on": add_months(issued_on, h)} for h in HORIZONS]


# ───────────────────────── outcome ─────────────────────────

def first_after(bars: list[tuple], d: date, gap: int = START_GAP_DAYS) -> tuple | None:
    """The first bar strictly after d (the signal day's close may already reflect the report), within gap days."""
    for b in bars:
        if b[0] > d:
            return b if (b[0] - d).days <= gap else None
    return None


def last_on_or_before(bars: list[tuple], d: date, stale: int = END_STALE_DAYS) -> tuple | None:
    best = None
    for b in bars:
        if b[0] > d:
            break
        best = b
    return best if best and (d - best[0]).days <= stale else None


def level_at(levels: list[tuple], d: date, stale: int = 4) -> float | None:
    best = None
    for x in levels:
        if x[0] > d:
            break
        best = x
    return best[1] if best and (d - best[0]).days <= stale else None


def outcome(row: dict, bars: list[tuple], levels: list[tuple], benchmark: str | None, today: date) -> dict:
    """Resolve one signal row. bars: (date, close, adj_close) ascending; levels: (date, close) ascending. Pure.

    Returns the fields to update; status stays 'open' while data may still come (until GRACE_DAYS after the due day)."""
    late = today > row["due_on"] + timedelta(days=GRACE_DAYS)

    def missing(why: str) -> dict:
        return {"status": "void", "void_reason": why} if late else {"status": "open", "void_reason": None}

    start = first_after(bars, row["issued_on"])
    if not start:
        return missing("no close after the signal day")
    end = last_on_or_before(bars, row["due_on"])
    if not end or end[0] <= start[0]:
        return missing("no close near the due day")
    if not benchmark:
        return missing("no benchmark index level")
    lb, le = level_at(levels, start[0]), level_at(levels, end[0])
    if not lb or not le:
        return missing("no benchmark index level")
    total = benchmark in TOTAL_RETURN_INDICES and start[2] and end[2]
    ps, pe = (start[2], end[2]) if total else (start[1], end[1])
    if not ps or ps <= 0 or not pe:
        return missing("no close after the signal day")
    stock, bench = pe / ps - 1, le / lb - 1
    excess = stock - bench
    hit = excess > 0 if row["expectation"] == "outperform" else excess < 0
    return {"status": "yes" if hit else "no", "void_reason": None, "benchmark_code": benchmark, "start_date": start[0],
            "end_date": end[0], "stock_return": stock, "benchmark_return": bench, "excess_return": excess}


# ───────────────────────── database ─────────────────────────

def price_bars(conn, cid: str) -> tuple[list[tuple], dict | None]:
    sym = conn.execute("select symbol, provider, currency from price_symbols where company_id = %s and status = 'ok'", (cid,)).fetchone()
    if not sym:
        return [], None
    bars = conn.execute("""select date, close::float8 as close, adj_close::float8 as adj from price_bars
                           where company_id = %s and provider = %s order by date""", (cid, sym["provider"])).fetchall()
    return [(b["date"], b["close"], b["adj"]) for b in bars], sym


def insert(conn, rows: list[dict]) -> int:
    n = 0
    for r in rows:
        cur = conn.execute(
            """insert into accuracy_signals (signal, origin, company_id, issued_on, horizon_months, expectation, rule_version, rule,
                                             basis, due_on)
               values (%(signal)s, %(origin)s, %(company_id)s, %(issued_on)s, %(horizon_months)s, %(expectation)s, %(rule_version)s,
                       %(rule)s, %(basis)s, %(due_on)s)
               on conflict (signal, company_id, issued_on, horizon_months, rule_version) do nothing""",
            {**r, "basis": Jsonb(r["basis"])})
        n += cur.rowcount or 0
    return n


def _versions_print(versions: list[dict]) -> str:
    kf = max((v["known_from"] for v in versions if v.get("known_from")), default=None)
    return f"{len(versions)}:{kf.isoformat() if kf else ''}"


def by_year(series: dict, years: list[int]) -> dict[int, dict[str, float]]:
    """cf.Series ({code: {year: {value}}}) -> {year: {code: value}} for the scores' models."""
    out: dict[int, dict[str, float]] = {y: {} for y in years}
    for code, ys in series.items():
        for y in years:
            e = ys.get(y)
            if e and e.get("value") is not None:
                out[y][code] = float(e["value"])
    return out


def reconstruct_company(conn, cid: str, today: date, force: bool = False) -> dict:
    """Fair value and Piotroski signals at each annual report date, from the figures published by then. Idempotent:
    rows already recorded are kept as they were (insert ... on conflict do nothing); a company whose figures did not
    change since the last run is skipped."""
    from app.analysis import fair_value as fv
    from app.analysis import loaders
    from app.analysis.prices import StoredPrices
    from app.scores.models import piotroski
    stats = {"companies": 1, "inserted": 0}
    bars, sym = price_bars(conn, cid)
    if not bars:
        conn.execute("""insert into accuracy_company_state (company_id, signals_at) values (%s, now())
                        on conflict (company_id) do update set signals_at = now()""", (cid,))
        return {**stats, "no_prices": 1}
    versions, cur = fv.load_all_versions(conn, cid)
    vp = _versions_print(versions)
    st = conn.execute("select versions_print from accuracy_company_state where company_id = %s", (cid,)).fetchone()
    if st and st["versions_print"] == vp and not force:
        return {**stats, "unchanged": 1}
    rows: list[dict] = []
    dates = fv.report_dates(versions)
    first_bar = bars[0][0]
    for y, d in sorted(dates.items()):
        pub, pe = d["public_on"], d.get("period_end")
        if d["estimated"] or pub > today or pub < first_bar or (pe and (pub - pe).days > fv.MAX_REPORT_LAG_DAYS):
            continue
        series = fv.series_as_of(versions, pub)
        yrs = by_year(series, [y, y - 1, y - 2])
        p = piotroski(yrs[y], yrs[y - 1] or None, yrs[y - 2] or None)
        sig = classify_piotroski(p.get("value"), p.get("n_inputs"))
        if sig and first_after(bars, pub):
            rows += rows_for(sig, cid, pub, today, {"fiscal_year": y, "f_score": p["value"], "n_inputs": p["n_inputs"],
                                                    "filing_id": d["filing"]["id"]})
    fv_margin = fv_date = None
    try:
        company = loaders.load_company(conn, cid)
        h = fv.history(company, versions, cur, {}, max_points=15)
    except Exception as e:  # noqa: BLE001 - a reference-rate source offline or an odd company: no fair value signals this run
        h = {"points": [], "error": e.__class__.__name__}
    sp = StoredPrices(conn, cid, cur)
    for p in h.get("points", []):
        if not p.get("plotted") or p.get("metric") != "per_share" or p.get("base") is None or p.get("date_estimated"):
            continue
        day = date.fromisoformat(p["date"])
        start = first_after(bars, day)
        if not start or day > today:
            continue
        price, info = sp._convert(start[1], (sym or {}).get("currency"), start[0])
        sig, margin = classify_fair_value(p["base"], price)
        if margin is not None:
            fv_margin, fv_date = margin, day
        if sig:
            rows += rows_for(sig, cid, day, today, {"fiscal_year": p["fiscal_year"], "fair_value": p["base"], "price": price,
                                                    "price_date": start[0].isoformat(), "margin": margin,
                                                    "currency": info.get("currency"), "filing_id": (p.get("filing") or {}).get("id")})
    stats["inserted"] = insert(conn, rows)
    conn.execute("""insert into accuracy_company_state (company_id, versions_print, signals_at, fv_margin, fv_date)
                    values (%s, %s, now(), %s, %s)
                    on conflict (company_id) do update set versions_print = excluded.versions_print, signals_at = now(),
                      fv_margin = coalesce(excluded.fv_margin, accuracy_company_state.fv_margin),
                      fv_date = coalesce(excluded.fv_date, accuracy_company_state.fv_date)""", (cid, vp, fv_margin, fv_date))
    return stats


def reconstruct(conn, today: date | None = None, *, slug: str | None = None, limit: int = 5000, max_minutes: float = 40,
                force: bool = False) -> dict:
    """Companies with prices, the ones never done first, then index members, then the oldest run."""
    today = today or date.today()
    deadline = time.monotonic() + max_minutes * 60
    cids = [r["id"] for r in conn.execute(
        """select c.id::text as id from companies c join price_symbols ps on ps.company_id = c.id and ps.status = 'ok'
           left join accuracy_company_state s on s.company_id = c.id
           where c.merged_into_id is null and (%s::text is null or c.slug = %s)
           order by s.signals_at nulls first, exists (select 1 from index_members m where m.company_id = c.id) desc, c.id
           limit %s""", (slug, slug, limit)).fetchall()]
    total: dict[str, int] = {}
    for cid in cids:
        if time.monotonic() > deadline:
            total["stopped_at_budget"] = 1
            break
        try:
            st = reconstruct_company(conn, cid, today, force)
            conn.commit()
        except Exception:  # noqa: BLE001 - one company's odd data must not stop the run
            conn.rollback()
            st = {"errors": 1}
        for k, v in st.items():
            total[k] = total.get(k, 0) + v
    return total


def record_dss(conn, today: date | None = None, *, slug: str | None = None, limit: int = 400, max_minutes: float = 20) -> dict:
    """Monthly: the decision-support total (neutral profile) of index members with prices, recorded live."""
    from app.dss import report
    today = today or date.today()
    month = today.replace(day=1)
    deadline = time.monotonic() + max_minutes * 60
    cids = [r["id"] for r in conn.execute(
        """select c.id::text as id from companies c join price_symbols ps on ps.company_id = c.id and ps.status = 'ok'
           left join accuracy_company_state s on s.company_id = c.id
           where c.merged_into_id is null and (%s::text is null or c.slug = %s)
             and (%s::text is not null or exists (select 1 from index_members m where m.company_id = c.id))
             and (s.dss_at is null or s.dss_at < %s)
           order by s.dss_at nulls first, c.id limit %s""", (slug, slug, slug, month, limit)).fetchall()]
    total = {"companies": 0, "inserted": 0}
    for cid in cids:
        if time.monotonic() > deadline:
            total["stopped_at_budget"] = 1
            break
        try:
            d = report.build(conn, cid, "neutral")
            score = (d.get("total") or {}).get("score")
            sig = classify_dss(score)
            if sig:
                total["inserted"] += insert(conn, rows_for(sig, cid, today, today, {"total": score, "band": d["total"].get("band"),
                                                                                  "missing": d["total"].get("missing")}))
            conn.execute("""insert into accuracy_company_state (company_id, dss_total, dss_at) values (%s, %s, now())
                            on conflict (company_id) do update set dss_total = excluded.dss_total, dss_at = now()""", (cid, score))
            conn.commit()
            total["companies"] += 1
        except Exception:  # noqa: BLE001
            conn.rollback()
            total["errors"] = total.get("errors", 0) + 1
    return total


def resolve(conn, today: date | None = None, slug: str | None = None) -> dict:
    """Settle the open rows that are due, and retry voids for missing data (same rule for every row)."""
    from app import price_moves as pm
    today = today or date.today()
    rows = conn.execute(
        """select a.id, a.company_id::text as company_id, a.issued_on, a.due_on, a.expectation from accuracy_signals a
           join companies c on c.id = a.company_id
           where a.due_on <= %s and (a.status = 'open' or (a.status = 'void' and a.void_reason = any(%s)))
             and (%s::text is null or c.slug = %s)
           order by a.company_id""", (today - timedelta(days=SETTLE_DAYS), list(RETRY_VOID), slug, slug)).fetchall()
    idx = pm.index_table(conn)
    stats: dict[str, int] = {"due": len(rows)}
    by_company: dict[str, list[dict]] = {}
    for r in rows:
        by_company.setdefault(r["company_id"], []).append(r)
    for cid, rs in by_company.items():
        bars, _ = price_bars(conn, cid)
        bench = pm.benchmark_for(conn, cid, idx)
        since = min(r["issued_on"] for r in rs) - timedelta(days=10)
        levels = pm.load_levels(conn, bench, since) if bench else []
        for r in rs:
            o = outcome(r, bars, levels, bench, today)
            stats[o["status"]] = stats.get(o["status"], 0) + 1
            if o["status"] == "open":
                continue
            conn.execute(
                """update accuracy_signals set status = %(status)s, void_reason = %(void_reason)s, benchmark_code = %(benchmark_code)s,
                          start_date = %(start_date)s, end_date = %(end_date)s, stock_return = %(stock_return)s,
                          benchmark_return = %(benchmark_return)s, excess_return = %(excess_return)s, resolved_at = now()
                   where id = %(id)s""",
                {"benchmark_code": bench, "start_date": None, "end_date": None, "stock_return": None, "benchmark_return": None,
                 "excess_return": None, **o, "id": r["id"]})
        conn.commit()
    return stats
