"""Load daily prices for companies with tickers.

    .venv/bin/python -m app.prices [--since 2015-01-01] [--max-minutes 150] [--limit N] [--company <slug>]

Plan (plan(), every symbol gets its turn, none starves):
- due: a symbol with prices whose newest bar is older than the latest closed session of its exchange; one that is
  already current is not asked at all. Symbols never tried, and retries whose pause is over, are due as well;
- order: index members first (the benchmark universe), then three queues interleaved by weight - symbols with prices
  (the longest unrefreshed first), new symbols, retries (PRICES_SHARE_NEW, PRICES_SHARE_RETRY: default 1 each against
  8 for the symbols with prices) - so retries and a newly added market move on every night without holding up the
  daily closes;
- budget: the run stops after PRICES_MAX_MINUTES (default 150, --max-minutes) instead of after a fixed number of
  symbols; what is left keeps its place (the longest unrefreshed come first next time). --limit caps the plan for a
  test run.

Per symbol (rules, not one-off fixes):
- final bars only: a bar of a session that has not ended yet (fetched intraday, e.g. Tokyo or Riyadh at a European
  noon) is never stored, and a stored bar fetched before its session ended is not taken as evidence of a
  re-adjustment (app.prices.freshness.provisional);
- incremental: only from the last stored date minus PRICES_OVERLAP_DAYS (10) of the provider that holds its bars; the
  full history from --since for a new symbol, or when the overlap shows that the provider has adjusted its history
  (split or dividend: adjusted close or close differ) - then the whole history is loaded again;
- provider chain (PRICES_PROVIDERS): a symbol the first provider does not have is asked at the next; an established
  symbol stays with the provider of its bars and moves on only when that provider says not_found or is paused;
- outcomes: ok stores bars; not_found (every provider agreed, confirmed by at least one symbol of the batch that the
  provider did answer) marks a symbol without prices as no_data and looks again after PRICES_NOT_FOUND_RECHECK_DAYS
  (30); rate_limited and error never mark a symbol: it is tried again in the next run, after the third failure in a
  row with a growing pause (fail_count, retry_after). Symbols marked no_data before outcomes were told apart carry no
  outcome and are simply due again.
Idempotent (upsert per company/date/provider; open, high, low, close, adjusted close and volume are updated).
"""
from __future__ import annotations

import argparse
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from app.db import connect
from app.prices import (_int, overlap_days, pick_listing, provider_ticker, recheck_days, yahoo_alternatives,
                        yahoo_symbol)
from app.prices.freshness import provisional, trading_days_behind
from app.prices.gate import load_states, save_states
from app.prices.market_job import log_run
from app.prices.providers import NOT_FOUND, OK, RATE_LIMITED, Request, Result, fetch_chain, provider_chain

BATCH = 40
ADJ_TOLERANCE = 0.002          # relative difference of a stored and a fetched close that counts as a re-adjustment


def retry_days(fails: int) -> int | None:
    """Pause before the next try after `fails` failures in a row: none for the first two (next run), then 2, 4, 8,
    14 days. Pure."""
    if fails <= 2:
        return None
    return min(2 ** (fails - 2), 14)


def max_minutes() -> float:
    return max(1, _int("PRICES_MAX_MINUTES", 150))


def shares() -> dict[str, int]:
    """Weights of the three interleaved queues (symbols with prices : new symbols : retries)."""
    return {"ok": 8, "new": max(0, _int("PRICES_SHARE_NEW", 1)), "retry": max(0, _int("PRICES_SHARE_RETRY", 1))}


def interleave(queues: list[tuple[list, int]]) -> list:
    """Merge queues by weight (stride scheduling): with weights 8:1:1 every tenth item comes from the second and the
    third queue while all three have items; an empty queue gives its turns to the others. Order within a queue is
    kept. Pure."""
    live = [(list(q), w, 0.0) for q, w in queues if q and w > 0]
    tail = [x for q, w in queues if q and w <= 0 for x in q]      # weight 0: only after the others
    out: list = []
    pos = [0] * len(live)
    passes = [1.0 / w for _, w, _ in live]
    while live:
        i = min(range(len(live)), key=lambda k: (passes[k], k))
        q, w, _ = live[i]
        out.append(q[pos[i]])
        pos[i] += 1
        passes[i] += 1.0 / w
        if pos[i] >= len(q):
            del live[i], pos[i], passes[i]
    return out + tail


def classify(r: dict, now: datetime) -> str | None:
    """The queue of one candidate: index, ok (prices behind the latest session), new, retry; None when its prices are
    current (nothing to ask). Pure."""
    if r["status"] is None:
        return "index" if r.get("in_index") else "new"
    if r["status"] == "ok" and r.get("last_date"):
        if trading_days_behind(r["last_date"], now, r.get("stored_mic") or r.get("mic")) == 0:
            return None
        return "index" if r.get("in_index") else "ok"
    if r["status"] == "ok":                        # ok without bars of its provider (a switch): load again
        return "index" if r.get("in_index") else "new"
    return "retry"


def plan(rows: list[dict], now: datetime, limit: int | None = None, weights: dict[str, int] | None = None) -> list[dict]:
    """Order the due candidates (see the module doc): index members, then symbols with prices, new symbols and
    retries interleaved by weight. Within a queue: the longest unrefreshed first, then companies listed in Germany and
    with financials. Pure."""
    w = weights or shares()
    queues: dict[str, list] = {"index": [], "ok": [], "new": [], "retry": []}
    for r in rows:
        k = classify(r, now)
        if k:
            queues[k].append(r)
    far = datetime(1900, 1, 1, tzinfo=UTC)
    for q in queues.values():
        q.sort(key=lambda r: (r.get("last_fetched_at") or far, not r.get("listed"), not r.get("has_fin"), r.get("name") or ""))
    out = queues["index"] + interleave([(queues["ok"], w["ok"]), (queues["new"], w["new"]), (queues["retry"], w["retry"])])
    return out[:limit] if limit else out


def candidates(conn, limit: int | None, company: str | None, now: datetime | None = None) -> list[dict]:
    """Every company with a ticker that is due (plan()), as symbols with their listing."""
    now = now or datetime.now(UTC)
    rows = conn.execute(
        """select c.id::text as company_id, c.country_code, c.name,
                  json_agg(json_build_object('ticker', i.value, 'mic', i.mic, 'is_primary', i.is_primary)) as listings,
                  exists (select 1 from financial_values fv where fv.company_id = c.id and fv.known_to is null) as has_fin,
                  exists (select 1 from index_members im where im.company_id = c.id) as in_index,
                  exists (select 1 from de_listed l where l.company_id = c.id) as listed,
                  min(ps.status) as status, min(ps.symbol) as stored_symbol, min(ps.mic) as stored_mic,
                  min(ps.provider) as provider, min(ps.currency) as currency, coalesce(min(ps.fail_count), 0) as fail_count,
                  min(ps.last_fetched_at) as last_fetched_at,
                  (select max(b.date) from price_bars b where b.company_id = c.id and b.provider = min(ps.provider)) as last_date
           from companies c join company_identifiers i on i.company_id = c.id and i.scheme = 'ticker'
           left join price_symbols ps on ps.company_id = c.id
           where c.merged_into_id is null
             -- due: never tried, or no pause set (every ok symbol, the first retries, no_data marked before outcomes
             -- were told apart), or the pause is over; a single company (--company) is always due
             and (ps.company_id is null or ps.retry_after is null or ps.retry_after <= now() or %(slug)s::text is not null)
             and (%(slug)s::text is null or c.slug = %(slug)s)
           group by c.id""",
        {"slug": company}).fetchall()
    if company:     # one company: always asked, whatever its state
        todo = list(rows)
    else:
        todo = plan([dict(r) for r in rows], now, limit)
    out = []
    for r in todo:
        listings = r["listings"]
        best = pick_listing(listings, r["country_code"])
        # an established symbol keeps its listing while it is still listed: a home listing found later must not switch
        # a series with years of bars to another currency (a new listing is taken for companies without prices)
        if r["status"] == "ok" and r["stored_mic"] and any(x.get("mic") == r["stored_mic"] for x in listings):
            best = next(x for x in listings if x.get("mic") == r["stored_mic"])
        sym = yahoo_symbol(best["ticker"], best["mic"]) if best else None
        if not sym:
            continue
        # an established symbol of the same listing stays (e.g. the hyphenated Nordic share class found earlier)
        if r["status"] == "ok" and r["stored_symbol"] and r["stored_mic"] == best["mic"]:
            sym = r["stored_symbol"]
        out.append({"company_id": r["company_id"], "symbol": sym, "mic": best["mic"],
                    "ticker": provider_ticker(best["ticker"], best["mic"]),
                    "status": r["status"], "provider": r["provider"], "currency": r["currency"], "fail_count": r["fail_count"]})
    return out


def adjusted(stored: dict[date, tuple], bars) -> bool:
    """True when a fetched bar of the overlap differs from the stored one (adjusted close, else close) by more than
    ADJ_TOLERANCE: the provider has re-adjusted its history for a split or a dividend. A stored bar marked provisional
    (third item True: fetched before its session ended) is no evidence: its close was a price during the day. Pure."""
    for b in bars:
        old = stored.get(b.date)
        if not old or (len(old) > 2 and old[2]):
            continue
        old_close, old_adj = old[0], old[1]
        for new, prev in ((b.adj_close, old_adj), (b.close, old_close)):
            if new is not None and prev not in (None, 0) and abs(float(new) / float(prev) - 1) > ADJ_TOLERANCE:
                return True
    return False


def final_bars(res: Result, mic: str | None, now: datetime) -> Result:
    """Drop the bars of sessions that had not ended at `now` (an intraday price is not a close). Pure."""
    if res.status == OK and res.bars:
        res.bars = [x for x in res.bars if not provisional(x.date, mic, now)]
    return res


def load_symbol(chain: list, b: dict, last: dict, overlap: dict, since: date, lap: int, now: datetime | None = None) -> Result:
    """Fetch one symbol along the provider chain, incrementally where bars exist; reload the full history when the
    overlap shows a re-adjustment. `last`: (company, provider) -> last stored date; `overlap`: (company, provider) ->
    {date: (close, adj_close, provisional)}. Only bars of ended sessions are kept (final_bars). Sets res.reloaded and
    res.incremental."""
    now = now or datetime.now(UTC)
    cid = b["company_id"]
    order = sorted(chain, key=lambda p: p.name != b.get("provider")) if b.get("status") == "ok" else chain
    has_bars = any(last.get((cid, p.name)) for p in chain)

    def request_for(p, sym=b["symbol"]):
        ld = last.get((cid, p.name))
        start = max(since, ld - timedelta(days=lap)) if ld else since
        return Request(sym, start, ticker=b.get("ticker"), mic=b.get("mic"),
                       need_currency=not (b.get("currency") and b.get("provider") == p.name))

    # an established symbol keeps its provider on a passing rate limit or error (no switch of the bar series)
    fallback_on = frozenset({NOT_FOUND}) if b.get("status") == "ok" and has_bars else frozenset({NOT_FOUND, RATE_LIMITED, "error"})
    res, attempts = fetch_chain(order, request_for, fallback_on)
    final_bars(res, b.get("mic"), now)
    res.attempts = attempts
    res.reloaded = False
    if res.status == OK:
        p = next(x for x in chain if x.name == res.provider)
        req = request_for(p)
        res.incremental = req.since > since
        if res.incremental and adjusted(overlap.get((cid, p.name), {}), res.bars):
            full = final_bars(p.fetch(Request(req.symbol, since, ticker=req.ticker, mic=req.mic, need_currency=req.need_currency)),
                              b.get("mic"), now)
            if full.status != OK:     # never mix two adjustment bases: try again next run
                full.attempts = attempts + [full]
                full.reloaded = False
                full.message = f"history re-adjusted, full reload failed: {full.message}"
                return full
            full.attempts, full.reloaded, full.incremental = attempts + [full], True, False
            return full
    return res


def _stored_state(conn, ids: list[str], lap: int, since: date, mics: dict[str, str | None] | None = None) -> tuple[dict, dict]:
    """Last stored date per (company, provider) and the bars of the overlap window, each marked provisional when it
    was fetched before its session ended (mics: company -> MIC of its listing)."""
    mics = mics or {}
    last = {(r["company_id"], r["provider"]): r["d"] for r in conn.execute(
        "select company_id::text, provider, max(date) as d from price_bars where company_id = any(%s::uuid[]) group by 1, 2",
        (ids,)).fetchall()}
    overlap: dict = {}
    if last:
        lo = max(since, min(last.values()) - timedelta(days=lap))
        for r in conn.execute(
                """select company_id::text, provider, date, close::float8, adj_close::float8, fetched_at from price_bars
                   where company_id = any(%s::uuid[]) and date >= %s""", (ids, lo)).fetchall():
            ld = last[(r["company_id"], r["provider"])]
            if r["date"] >= ld - timedelta(days=lap):
                early = bool(r["fetched_at"] and provisional(r["date"], mics.get(r["company_id"]), r["fetched_at"]))
                overlap.setdefault((r["company_id"], r["provider"]), {})[r["date"]] = (r["close"], r["adj_close"], early)
    return last, overlap


def confirm_not_found(results: dict[str, Result]) -> int:
    """A not_found counts only when the same provider answered ok for another symbol of the batch: Yahoo reports a
    failed time-zone look-up (often a block) as "possibly delisted", so a batch in which a provider found nothing at
    all proves nothing. Unconfirmed ones become errors (tried again). Returns how many were downgraded."""
    answered = {a.provider for r in results.values() for a in (r.attempts or [r]) if a.status == OK}
    n = 0
    for r in results.values():
        if r.status == NOT_FOUND and r.provider not in answered:
            r.status, r.message = "error", f"not confirmed (no symbol of the batch answered at {r.provider}): {r.message}"
            n += 1
    return n


UPSERT_SYMBOL = """insert into price_symbols (company_id, symbol, mic, provider, currency, status, last_error, last_fetched_at,
                                               last_outcome, fail_count, retry_after, last_ok_at)
   values (%(cid)s, %(symbol)s, %(mic)s, %(provider)s, %(currency)s, %(status)s, %(error)s, now(),
           %(outcome)s, %(fails)s, case when %(days)s::int is null then null else now() + make_interval(days => %(days)s::int) end,
           case when %(outcome)s = 'ok' then now() end)
   on conflict (company_id) do update set symbol = excluded.symbol, mic = excluded.mic, provider = excluded.provider,
     currency = coalesce(excluded.currency, case when price_symbols.provider = excluded.provider then price_symbols.currency end),
     status = excluded.status, last_error = excluded.last_error, last_fetched_at = now(), last_outcome = excluded.last_outcome,
     fail_count = excluded.fail_count, retry_after = excluded.retry_after,
     last_ok_at = coalesce(excluded.last_ok_at, price_symbols.last_ok_at)"""

UPSERT_BARS = """insert into price_bars (company_id, symbol, date, open, high, low, close, adj_close, volume, currency, provider)
   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
   on conflict (company_id, date, provider) do update set symbol = excluded.symbol, open = excluded.open,
     high = excluded.high, low = excluded.low, close = excluded.close, adj_close = excluded.adj_close,
     volume = excluded.volume, currency = coalesce(excluded.currency, price_bars.currency), fetched_at = now()
   where (price_bars.open, price_bars.high, price_bars.low, price_bars.close, price_bars.adj_close, price_bars.volume)
         is distinct from (excluded.open, excluded.high, excluded.low, excluded.close, excluded.adj_close, excluded.volume)"""


def store(cur, b: dict, res: Result, primary: str, has_bars: bool) -> str:
    """Write one outcome. Returns the counter it falls under (ok, not_found, rate_limited, error, skipped)."""
    base = {"cid": b["company_id"], "symbol": b["symbol"], "mic": b["mic"], "provider": res.provider or b.get("provider") or primary}
    if res.status == OK:
        cur_code = res.currency or (b.get("currency") if b.get("provider") == res.provider else None)
        cur.execute(UPSERT_SYMBOL, {**base, "currency": cur_code, "status": "ok", "error": None, "outcome": OK, "fails": 0, "days": None})
        if res.bars:
            cur.executemany(UPSERT_BARS, [(b["company_id"], res.provider_symbol or b["symbol"], x.date, x.open, x.high, x.low, x.close,
                                           x.adj_close, x.volume, cur_code, res.provider) for x in res.bars])
        if res.dividends:   # cash dividends by ex-date from the same download (shown by dividends-history, never exported)
            cur.executemany(
                """insert into price_dividends (company_id, symbol, ex_date, amount, currency, provider)
                   values (%s,%s,%s,%s,%s,%s)
                   on conflict (company_id, ex_date, provider) do update set amount = excluded.amount,
                     symbol = excluded.symbol, currency = excluded.currency, fetched_at = now()""",
                [(b["company_id"], b["symbol"], d, amt, cur_code, res.provider) for d, amt in res.dividends])
        return OK
    if not res.attempted:
        return "skipped"         # nobody was asked (provider paused or budget used): nothing learned, nothing written
    was_ok = b.get("status") == "ok" and has_bars
    if res.status == NOT_FOUND and not was_ok:
        cur.execute(UPSERT_SYMBOL, {**base, "currency": None, "status": "no_data", "error": res.message, "outcome": NOT_FOUND,
                                    "fails": 0, "days": recheck_days()})
        return NOT_FOUND
    # a symbol with prices keeps them (status stays ok); throttling is not the symbol's fault (no count)
    fails = int(b.get("fail_count") or 0) + (0 if res.status == RATE_LIMITED else 1)
    if was_ok:
        base["provider"] = b.get("provider") or base["provider"]
    cur.execute(UPSERT_SYMBOL, {**base, "currency": b.get("currency") if was_ok else None, "status": "ok" if was_ok else "error",
                                "error": res.message, "outcome": res.status, "fails": fails, "days": retry_days(fails)})
    return res.status


def _say(s: str) -> None:
    print(s, flush=True)


def run(conn, chain: list, todo: list[dict], since: date, log=_say, deadline: float | None = None,
        clock=time.monotonic) -> Counter:
    """Fetch and store every candidate in batches; no transaction stays open during the downloads. `deadline`
    (clock() value): no symbol is started after it; the rest is counted as skipped and keeps its place."""
    stats: Counter = Counter()
    lap = overlap_days()
    gates = [p.gate for p in chain]
    load_states(conn, gates)
    conn.commit()
    primary = chain[0].name
    for i in range(0, len(todo), BATCH):
        if all(g.unavailable() for g in gates):
            stats["skipped"] += len(todo) - i
            log("  every provider paused: " + "; ".join(g.unavailable() or "" for g in gates))
            break
        if deadline is not None and clock() >= deadline:
            stats["skipped"] += len(todo) - i
            log(f"  time budget used: {len(todo) - i} symbols left for the next run")
            break
        batch = todo[i:i + BATCH]
        ids = [b["company_id"] for b in batch]
        last, overlap = _stored_state(conn, ids, lap, since, {b["company_id"]: b.get("mic") for b in batch})
        conn.commit()
        results: dict[str, Result] = {}
        for n, b in enumerate(batch):
            if deadline is not None and clock() >= deadline:
                stats["skipped"] += len(batch) - n
                batch = batch[:n]
                break
            res = load_symbol(chain, b, last, overlap, since, lap)
            has_bars = any(last.get((b["company_id"], p.name)) for p in chain)
            # a symbol the providers do not have is tried once in its other spellings: the hyphenated Nordic share
            # class, the other Korean or Taiwanese board
            if res.status == NOT_FOUND and not has_bars:
                for alt in yahoo_alternatives(b["symbol"]):
                    alt_res = load_symbol(chain, {**b, "symbol": alt, "status": None}, last, overlap, since, lap)
                    if alt_res.status == OK:
                        b["symbol"], res = alt, alt_res
                        break
                    res.attempts = res.attempts + alt_res.attempts
            results[b["company_id"]] = res
        stats["unconfirmed"] += confirm_not_found(results)
        with conn.cursor() as cur:
            for b in batch:
                res = results[b["company_id"]]
                has_bars = any(last.get((b["company_id"], p.name)) for p in chain)
                kind = store(cur, b, res, primary, has_bars)
                stats[kind] += 1
                if kind == OK:
                    stats["bars"] += len(res.bars)
                    stats["reloaded"] += int(res.reloaded)
                    stats["incremental"] += int(res.incremental)
                    if res.provider != primary:
                        stats[f"via_{res.provider}"] += 1
        save_states(conn, gates)
        conn.commit()
        log(f"  {i + len(batch)}/{len(todo)} done ({dict(stats)})")
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2015-01-01")
    ap.add_argument("--limit", type=int, default=None, help="cap the plan (a test run); default: every due symbol")
    ap.add_argument("--max-minutes", type=float, default=None, help="time budget of the run (PRICES_MAX_MINUTES, 150)")
    ap.add_argument("--company")
    a = ap.parse_args()
    chain = provider_chain()
    if not chain:
        print("no price provider enabled (set PRICES_PROVIDERS=yfinance[,twelvedata] or TWELVEDATA_API_KEY); nothing to do")
        return
    since = date.fromisoformat(a.since)
    names = ",".join(p.name for p in chain)
    with connect() as conn:
        started = conn.execute("select now() as t").fetchone()["t"]
        todo = candidates(conn, a.limit, a.company)
        conn.commit()  # no open transaction during the provider downloads
        budget = a.max_minutes or max_minutes()
        print(f"providers {names}: {len(todo)} symbols due, time budget {budget:.0f} min")
        stats = run(conn, chain, todo, since, deadline=time.monotonic() + budget * 60)
        stats["targets"] = len(todo)
        log_run(conn, "prices", names, stats, started)
        conn.commit()
    print(f"finished: {dict(stats)}")
    from app.prices.market_job import refresh  # market multiples for the screener (derived, never exported)
    print(f"market metrics: {refresh(a.company)}")


if __name__ == "__main__":
    main()
