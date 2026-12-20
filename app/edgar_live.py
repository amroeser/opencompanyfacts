"""New EDGAR filings of tracked companies during the day, from addresses that the SEC's robots.txt permits.

    .venv/bin/python -m app.edgar_live            # one round (the worker runs it every 10 minutes)
    .venv/bin/python -m app.edgar_live --dry-run  # read only, change nothing

The "latest filings" Atom feed (/cgi-bin/browse-edgar) is not used: www.sec.gov/robots.txt disallows /cgi-bin (ADR-0015).
1. /Archives/edgar/xbrlrss.all.xml, the newest 200 filings with XBRL (10-K, 10-Q, 8-K, 20-F, 40-F, some 6-K). The SEC
   builds it every 10 minutes, Monday to Friday, 6 am to 10 pm Eastern. Asked with If-Modified-Since: an unchanged
   feed costs one empty answer. Outside these hours nothing is asked.
2. /Archives/edgar/daily-index/: one list of all filings per business day, published about 10 pm Eastern. It fills what
   the feed does not hold (6-K without XBRL, 13D/13G, proxy statements, more than 200 filings in 10 minutes). A missing
   file (weekend, holiday, not built yet) is normal: only files named in the folder's index.json are asked for.
3. data.sec.gov/submissions for a few foreign issuers per round, in turn: their 6-K are mostly without XBRL.

A company with a new accession is read again with app.ingest_edgar.ingest_submissions (idempotent). An accession that
does not show up there yet is tried again in the next rounds. State and measured delays: ingest_cursors, key "live".
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from app.db import connect

FEED = "https://www.sec.gov/Archives/edgar/xbrlrss.all.xml"
INDEX = "https://www.sec.gov/Archives/edgar/daily-index/{year}/QTR{q}/"
EDGAR_NS = "{https://www.sec.gov/Archives/edgar}"
EASTERN = ZoneInfo("America/New_York")
FEED_FORMS = {"10-K", "10-Q", "8-K", "20-F", "40-F", "6-K"}
FOREIGN_FORMS = ["6-K", "6-K/A", "20-F", "20-F/A", "40-F", "40-F/A"]
ACC_RE = re.compile(r"(\d{10}-\d{2}-\d{6})\.txt$")
TEXT_PRIORITY = 5000        # above every revenue-rank priority (1000 - rank)
ROTATE = 20                 # foreign issuers per round (about 470 of them: once in four hours)
MAX_COMPANIES = 150         # per round; the rest waits for the next one
MAX_TRIES = 6
INDEX_BACK_DAYS, INDEX_RETRY_MIN = 7, 30
FEED_ERRORS_ALERT = 12      # two hours of failed feed requests: the job reports a failure
KEEP_DELAYS = 300


@dataclass(frozen=True)
class Entry:
    form: str
    cik: str
    name: str
    accession: str
    updated: str
    via: str = "feed"


# ───────────────────────── reading ─────────────────────────

def parse_feed(xml: bytes | str) -> list[Entry]:
    """Items of the XBRL RSS feed; one Entry per filer named (cikNumber first, then otherCikNumbers)."""
    out: list[Entry] = []
    for x in ET.fromstring(xml).iter(f"{EDGAR_NS}xbrlFiling"):
        def t(tag: str, x=x) -> str:
            return (x.findtext(EDGAR_NS + tag) or "").strip()
        try:
            at = datetime.strptime(t("acceptanceDatetime"), "%Y%m%d%H%M%S").replace(tzinfo=EASTERN).isoformat()
        except ValueError:
            at = ""
        for cik in [t("cikNumber"), *re.findall(r"\d+", t("otherCikNumbers"))]:
            if cik and t("accessionNumber"):
                out.append(Entry(t("formType"), cik.zfill(10), t("companyName"), t("accessionNumber"), at))
    return out


def parse_master(text: str) -> list[Entry]:
    """master.YYYYMMDD.idx: CIK|Company Name|Form Type|Date Filed|File Name."""
    out = []
    for line in text.splitlines():
        c = line.split("|")
        if len(c) == 5 and c[0].isdigit() and (m := ACC_RE.search(c[4])):
            out.append(Entry(c[2].strip(), c[0].zfill(10), c[1].strip(), m[1], c[3].strip(), "index"))
    return out


def feed_open(now: datetime) -> bool:
    """The SEC builds the feed Monday to Friday 6:00-22:00 Eastern; half an hour more for the last build."""
    e = now.astimezone(EASTERN)
    return e.weekday() < 5 and (6, 0) <= (e.hour, e.minute) < (22, 30)


def index_days(last: date, now: datetime) -> list[date]:
    """Business days after `last` whose list can exist by now (today's from 22:15 Eastern)."""
    e = now.astimezone(EASTERN)
    end = e.date() if (e.hour, e.minute) >= (22, 15) else e.date() - timedelta(days=1)
    return [d for i in range(1, (end - last).days + 1) if (d := last + timedelta(days=i)).weekday() < 5]


def read_feed(state: dict) -> list[Entry]:
    from app.ingest_edgar import sec_get

    lm = state.get("feed_last_modified")
    try:
        r = sec_get(FEED, {"If-Modified-Since": lm} if lm else None)
    except RuntimeError:            # sec_get gave up after its own retries
        r = None
    state["feed_status"] = r.status_code if r is not None else None
    if r is None or r.status_code not in (200, 304):
        state["feed_errors"] = state.get("feed_errors", 0) + 1
        return []
    state["feed_errors"] = 0
    if r.status_code == 304:
        return []
    try:
        entries = parse_feed(r.content)
    except ET.ParseError:           # cut off while the SEC replaced the file: next round
        state["feed_errors"] = 1
        return []
    stamps = [e.updated for e in entries if e.updated]
    # no overlap with the last reading: filings may have dropped out of the 200 (the daily index brings them)
    if stamps and state.get("newest_updated") and datetime.fromisoformat(min(stamps)) > datetime.fromisoformat(state["newest_updated"]):
        state["feed_gap_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    state["feed_last_modified"] = r.headers.get("last-modified")
    if stamps:
        state["newest_updated"] = max(stamps, key=datetime.fromisoformat)
    return entries


def read_index(state: dict, now: datetime) -> list[Entry]:
    """Entries of the daily lists not read yet. Asks for nothing when no new list can exist."""
    from app.ingest_edgar import sec_get

    today = now.astimezone(EASTERN).date()
    last = date.fromisoformat(state["index_day"]) if state.get("index_day") else today - timedelta(days=INDEX_BACK_DAYS)
    days = index_days(last, now)
    checked = state.get("index_checked_at")
    if not days or (checked and now - datetime.fromisoformat(checked) < timedelta(minutes=INDEX_RETRY_MIN)):
        return []
    state["index_checked_at"] = now.isoformat(timespec="seconds")
    out: list[Entry] = []
    for year, q in sorted({(d.year, (d.month - 1) // 3 + 1) for d in days}):
        base = INDEX.format(year=year, q=q)
        in_q = [d for d in days if (d.year, (d.month - 1) // 3 + 1) == (year, q)]
        try:
            r = sec_get(base + "index.json")
            names = {i["name"] for i in r.json()["directory"]["item"]} if r.status_code == 200 else set()
            for d in in_q:
                name = f"master.{d:%Y%m%d}.idx"
                if name in names:
                    f = sec_get(base + name)
                    if f.status_code != 200:
                        break       # listed but not readable yet: this day and the later ones wait for the next check
                    out += parse_master(f.content.decode("latin-1"))
                    state["index_day"] = d.isoformat()
        except (RuntimeError, ValueError, KeyError) as e:
            print(f"  daily index: {e.__class__.__name__}, next check in {INDEX_RETRY_MIN} minutes", flush=True)
            return out
    # a holiday never gets a list: after four days it is not waited for any more
    old = [d for d in days if (today - d).days > 4]
    if old and max(old).isoformat() > state.get("index_day", ""):
        state["index_day"] = max(old).isoformat()
    return out


# ───────────────────────── choosing ─────────────────────────

def new_by_company(conn, entries: list[Entry]) -> dict[str, list[Entry]]:
    """CIK -> new entries, for tracked companies and accessions not stored yet; every accession once. The daily index also
    names companies whose history was never read: for those only the main report forms count, as before."""
    from app.ingest_edgar import FORMS

    wanted = [e for e in entries if e.form in FORMS]
    if not wanted:
        return {}
    known = {r["accession"] for r in conn.execute(
        "select accession from sec_filing_meta where accession = any(%s)", ([e.accession for e in wanted],)).fetchall()}
    tracked = {r["cik"]: r["read"] for r in conn.execute(
        """select m.cik, m.submissions_fetched_at is not null as read from sec_company_meta m join companies c on c.id = m.company_id
           where m.cik = any(%s) and c.merged_into_id is null""", (list({e.cik for e in wanted}),)).fetchall()}
    out: dict[str, list[Entry]] = {}
    taken: set[str] = set()
    for e in wanted:
        if e.accession in known or e.accession in taken or e.cik not in tracked:
            continue
        if not tracked[e.cik] and e.form.removesuffix("/A") not in FEED_FORMS:
            continue
        taken.add(e.accession)
        out.setdefault(e.cik, []).append(e)
    return out


def enqueue_annual(conn, accessions: list[str]) -> int:
    rows = conn.execute(
        """insert into sec_text_queue (filing_id, priority)
           select s.filing_id, %s from sec_filing_meta s
           where s.accession = any(%s) and s.form in ('10-K', '20-F', '40-F') and s.primary_doc_url is not null
           on conflict (filing_id) do update set priority = greatest(sec_text_queue.priority, excluded.priority)
           returning filing_id""", (TEXT_PRIORITY, accessions)).fetchall()
    return len(rows)


def company(conn, cik: str) -> dict | None:
    return conn.execute(
        """select m.company_id::text, m.cik, c.name, m.submissions_fetched_at from sec_company_meta m join companies c on c.id = m.company_id
           where m.cik = %s and c.merged_into_id is null""", (cik,)).fetchone()


def foreign_turn(conn, after: str, n: int = ROTATE) -> list[str]:
    """The next n foreign issuers (by CIK, starting again at the top)."""
    rows = conn.execute(
        """select m.cik from sec_company_meta m join companies c on c.id = m.company_id
           where c.merged_into_id is null and m.submissions_fetched_at is not null and exists (
             select 1 from sec_filing_meta s where s.cik = m.cik and s.form = any(%s) and s.filing_date > current_date - 400)
           order by m.cik""", (FOREIGN_FORMS,)).fetchall()
    ciks = [r["cik"] for r in rows]
    return ([c for c in ciks if c > after] + [c for c in ciks if c <= after])[:n]


def unknown_recent(conn, sub: dict, today: date) -> list[str]:
    """Accessions of the last ten days in a submissions answer that are not stored yet."""
    from app.ingest_edgar import FORMS

    rec = sub["filings"]["recent"]
    since = (today - timedelta(days=10)).isoformat()
    accs = [a for a, f, d in zip(rec["accessionNumber"], rec["form"], rec["filingDate"], strict=True) if f in FORMS and d >= since]
    known = {r["accession"] for r in conn.execute("select accession from sec_filing_meta where accession = any(%s)", (accs,)).fetchall()}
    return [a for a in accs if a not in known]


# ───────────────────────── state ─────────────────────────

def load_state(conn, src: str) -> dict:
    r = conn.execute("select cursor->'live' as live from ingest_cursors where source_id = %s", (src,)).fetchone()
    return dict((r and r["live"]) or {})


def save_cursor(conn, src: str, state: dict) -> None:
    conn.execute(
        """insert into ingest_cursors (source_id, cursor, last_success_at, updated_at) values (%s, %s::jsonb, now(), now())
           on conflict (source_id) do update set cursor = coalesce(ingest_cursors.cursor, '{}'::jsonb) || excluded.cursor,
             last_success_at = case when %s then now() else ingest_cursors.last_success_at end, updated_at = now()""",
        (src, json.dumps({"live": state}), not state.get("feed_errors")))


def stored(conn, accessions: list[str]) -> set[str]:
    return {r["accession"] for r in conn.execute("select accession from sec_filing_meta where accession = any(%s)", (accessions,)).fetchall()}


def accepted(sub: dict) -> dict[str, datetime]:
    """Accession -> acceptance by the SEC. acceptanceDateTime is UTC, as its 'Z' says (compared with the feed and the filing
    index pages on 2026-12-03). filings.released_at holds the same time since migration 0068."""
    rec, out = sub["filings"]["recent"], {}
    for a, t in zip(rec["accessionNumber"], rec["acceptanceDateTime"], strict=True):
        try:
            out[a] = datetime.fromisoformat(t).astimezone(UTC)
        except ValueError:
            continue
    return out


def measure(sub: dict, accessions: set[str], via: str, at: datetime) -> list[list]:
    """[accession, via, minutes from acceptance to storage]; older than three days is catching up after a pause, not a delay."""
    times = accepted(sub)
    rows = [[a, via, round((at - times[a]).total_seconds() / 60, 1)] for a in sorted(accessions) if a in times]
    return [r for r in rows if r[2] <= 3 * 24 * 60]


def delays(state: dict) -> dict:
    """Median, 90th percentile and count of the measured minutes, per way."""
    out = {}
    for via in ("feed", "submissions", "index"):
        v = sorted(m for _, w, m in state.get("delays", []) if w == via)
        if v:
            out[via] = {"n": len(v), "median_min": v[len(v) // 2], "p90_min": v[min(len(v) - 1, int(len(v) * 0.9))]}
    return out


# ───────────────────────── one round ─────────────────────────

def poll(dry_run: bool = False, now: datetime | None = None) -> dict:
    from app.ingest_edgar import ingest_submissions, sec_get, source_id, type_ids

    t0, now = time.time(), now or datetime.now(UTC)
    today = now.astimezone(EASTERN).date()
    stats = {"feed_entries": 0, "index_entries": 0, "companies": 0, "new_accessions": 0, "stored": 0, "text_enqueued": 0, "rotated": 0}
    with connect() as conn:
        src, types = source_id(conn), type_ids(conn)
        state = load_state(conn, src)
        conn.rollback()             # no open transaction during the network part
        before = json.dumps(state, sort_keys=True)
        open_ = feed_open(now)
        feed = read_feed(state) if open_ else []
        index = read_index(state, now)
        stats["feed_entries"], stats["index_entries"] = len(feed), len(index)
        pending: dict = state.get("pending", {})            # accession -> [cik, form, via, tries]
        given_up: list = state.get("given_up", [])
        fresh = [e for e in feed + index if e.accession not in pending and e.accession not in given_up]
        for cik, es in new_by_company(conn, fresh).items():
            for e in es:
                pending[e.accession] = [cik, e.form, e.via, 0]
                stats["new_accessions"] += 1
        by_cik: dict[str, list[str]] = {}
        for acc, p in sorted(pending.items(), key=lambda kv: kv[1][2] != "feed"):
            by_cik.setdefault(p[0], []).append(acc)
        stats["companies"] = len(by_cik)
        if dry_run:
            for cik, accs in list(by_cik.items())[:20]:
                print(f"  would read {cik}: {', '.join(pending[a][1] + ' via ' + pending[a][2] for a in accs)}")
            return {**stats, "newest_filing": state.get("newest_updated"), "feed_last_modified": state.get("feed_last_modified")}
        log: list[list] = []
        def clock() -> datetime:
            return now + timedelta(seconds=time.time() - t0)

        for cik, accs in list(by_cik.items())[:MAX_COMPANIES]:
            comp, got = company(conn, cik), set()
            conn.rollback()
            if comp:
                try:
                    r = sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json")
                    if r.status_code == 200:
                        sub = r.json()
                        ingest_submissions(conn, comp, src, types, sub=sub, recent_only=comp["submissions_fetched_at"] is not None)
                        stats["text_enqueued"] += enqueue_annual(conn, accs)
                        conn.commit()
                        got = stored(conn, accs)
                        stats["stored"] += len(got)
                        for via in {pending[a][2] for a in accs}:
                            log += measure(sub, {a for a in got if pending[a][2] == via}, via, clock())
                except (RuntimeError, ValueError) as e:     # data.sec.gov not answering: next round
                    conn.rollback()
                    print(f"  {cik}: {e}", flush=True)
            for a in accs:
                pending[a][3] += 1
                if a in got or not comp or pending[a][3] >= MAX_TRIES:
                    if a not in got:
                        given_up.append(a)      # the daily SEC job reads the company again
                    del pending[a]
            conn.rollback()
        if open_ and not state.get("feed_errors"):
            turn = foreign_turn(conn, state.get("turn_after", ""))
            for cik in turn:
                comp = company(conn, cik)
                conn.rollback()
                try:
                    r = sec_get(f"https://data.sec.gov/submissions/CIK{cik}.json")
                    sub = r.json() if r.status_code == 200 else None
                except (RuntimeError, ValueError):
                    break
                stats["rotated"] += 1
                state["turn_after"] = cik
                new = unknown_recent(conn, sub, today) if sub and comp else []
                if new:
                    ingest_submissions(conn, comp, src, types, sub=sub, recent_only=True)
                    stats["text_enqueued"] += enqueue_annual(conn, new)
                    conn.commit()
                    got = stored(conn, new)
                    log += measure(sub, got, "submissions", clock())
                    stats["new_accessions"] += len(new)
                    stats["stored"] += len(got)
                conn.rollback()
        state.update(pending=pending, given_up=given_up[-500:], delays=(state.get("delays", []) + log)[-KEEP_DELAYS:])
        if json.dumps(state, sort_keys=True) != before or open_:
            # the numbers of the last round that found something stay readable on quiet rounds
            if stats["new_accessions"] or stats["stored"]:
                state["last_new"] = {"at": now.isoformat(timespec="seconds"), **stats}
            state["polled_at"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
            save_cursor(conn, src, state)
            conn.commit()
    stats["seconds"] = round(time.time() - t0, 1)
    return {**stats, "pending": len(pending), "feed_errors": state.get("feed_errors", 0)}


def freshness(conn) -> dict:
    """For the data status page: when the feed was asked, how old its newest build was, how long filings took."""
    r = conn.execute("""select cursor->'live' as live from ingest_cursors c join sources s on s.id = c.source_id where s.key = 'sec_edgar'""").fetchone()
    st = (r and r["live"]) or {}
    lm = st.get("feed_last_modified")
    return {"polled_at": st.get("polled_at"), "feed_built_at": parsedate_to_datetime(lm).isoformat() if lm else None,
            "newest_filing_at": st.get("newest_updated"), "feed_errors": st.get("feed_errors", 0), "feed_gap_at": st.get("feed_gap_at"),
            "index_day": st.get("index_day"), "pending": len(st.get("pending", {})), "delays": delays(st)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    from app.ingest_edgar import user_agent

    user_agent()  # refuse to run without a declared contact
    s = poll(a.dry_run)
    if a.dry_run or s["new_accessions"] or s["stored"] or s["feed_errors"]:
        print(json.dumps(s))
    return 1 if s.get("feed_errors", 0) >= FEED_ERRORS_ALERT else 0


if __name__ == "__main__":
    sys.exit(main())
