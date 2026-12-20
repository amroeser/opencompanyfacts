"""Load institutional holdings (SEC Form 13F data sets) for the companies in this instance.

    .venv/bin/python -m app.holdings [--window 01jun2026-31aug2026] [--previous] [--keep-zip]

Source: SEC "Form 13F Data Sets" (structured extracts of 13F-HR filings; US public domain),
https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets
Storage is bounded on purpose (small dev disk): per company the top 50 holders by value plus a summary row
(all holders); full portfolios only for the curated managers (app/holdings/curated.py). `--previous` also
loads the window before the latest one, for quarter-over-quarter changes of the curated managers.

Value unit: since 2023 the SEC wants VALUE in dollars, but many filers still send thousands (Baupost, Duquesne: a
$5 bn book shown as $5 m). A filing whose price per share is, in the median over its positions, about 1/1000 of what the
other filers of the same quarter imply for the same CUSIP is scaled by 1000 (value_unit_factors); the same rule repairs
stored rows (repair_value_units, run by app.guards).

CUSIP -> company: (1) FIGI given in the information table matched to company_identifiers; (2) otherwise a
unique normalised-name match against our companies (legal forms removed; see app.dedupe.norm). Every
mapping is stored in cusip_map with method and confidence; ambiguous names stay unmapped.
"""
import csv
import heapq
import io
import re
import statistics
import sys
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from app.db import connect
from app.dedupe import norm
from app.holdings.curated import CURATED_CIKS
from app.market_common import DATA, SecClient

INDEX = "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets"
TOP_N = 50
# a filing in thousands sits at 10^-3 of the consensus price; half a decade around it on either side
THOUSANDS_LOW, THOUSANDS_HIGH = 10 ** -3.5, 10 ** -2.5
MIN_PEERS = 3            # other filings needed for a consensus price of a CUSIP in a quarter
SAMPLE = 31              # prices kept per CUSIP and quarter, and per filing (bounded memory)
csv.field_size_limit(10**8)


def window_urls(sec: SecClient) -> list[tuple[str, str]]:
    html = sec.get(INDEX).text
    found = re.findall(r'href="([^"]*?/((\d{2}[a-z]{3}\d{4})-(\d{2}[a-z]{3}\d{4}))_form13f\.zip)"', html)
    out = []
    for href, window, start, _ in found:
        url = href if href.startswith("http") else "https://www.sec.gov" + href
        out.append((datetime.strptime(start, "%d%b%Y"), window, url))
    out.sort(reverse=True)
    return [(w, u) for _, w, u in out]


def rows(z: zipfile.ZipFile, name: str):
    with z.open(name) as fh:
        yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace"), delimiter="\t")


def d(s: str):
    return datetime.strptime(s, "%d-%b-%Y").date()


def pick_accessions(z: zipfile.ZipFile) -> dict[str, tuple[str, object]]:
    """accession -> (manager cik, period). Restatement amendments replace the original; 'new holdings'
    amendments add to it."""
    subs = {r["ACCESSION_NUMBER"]: r for r in rows(z, "SUBMISSION.tsv") if r["SUBMISSIONTYPE"] in ("13F-HR", "13F-HR/A")}
    cover = {r["ACCESSION_NUMBER"]: r for r in rows(z, "COVERPAGE.tsv")}
    groups = defaultdict(list)
    for acc, r in subs.items():
        groups[(r["CIK"].zfill(10), d(r["PERIODOFREPORT"]))].append((d(r["FILING_DATE"]), acc, cover.get(acc, {})))
    chosen = {}
    for (cik, period), items in groups.items():
        restated = [x for x in items if (x[2].get("AMENDMENTTYPE") or "").upper().startswith("RESTATEMENT")]
        use = [max(restated)] if restated else [x for x in items if (x[2].get("ISAMENDMENT") or "N") != "Y"
                                                 or (x[2].get("AMENDMENTTYPE") or "").upper().startswith("NEW")]
        for _, acc, _ in use:
            chosen[acc] = (cik, period)
    return chosen, {r["ACCESSION_NUMBER"]: r.get("FILINGMANAGER_NAME") or "" for r in cover.values()}


def unit_factor(ratios: list[float]) -> int:
    """1000 when a filing's prices per share are, in the median, a thousandth of the consensus (VALUE sent in thousands)."""
    if not ratios:
        return 1
    return 1000 if THOUSANDS_LOW <= statistics.median(ratios) <= THOUSANDS_HIGH else 1


def value_unit_factors(z: zipfile.ZipFile, chosen: dict) -> dict[str, int]:
    """accession -> factor that brings VALUE to dollars. Consensus = median price per share (long shares only) of a CUSIP
    in a quarter over all filings of the window; each filing is judged by the median of its prices against it."""
    consensus: dict[tuple, list[float]] = defaultdict(list)
    seen: dict[tuple, set] = defaultdict(set)
    own: dict[str, list[tuple]] = defaultdict(list)
    for r in rows(z, "INFOTABLE.tsv"):
        acc = r["ACCESSION_NUMBER"]
        if acc not in chosen or (r.get("PUTCALL") or "").strip() or (r.get("SSHPRNAMTTYPE") or "").upper() != "SH":
            continue
        try:
            val, sh = float(r["VALUE"] or 0), float(r["SSHPRNAMT"] or 0)
        except ValueError:
            continue
        if val <= 0 or sh <= 0:
            continue
        key, p = (chosen[acc][1], r["CUSIP"]), val / sh
        if len(consensus[key]) < SAMPLE and acc not in seen[key]:
            consensus[key].append(p)
            seen[key].add(acc)
        if len(own[acc]) < SAMPLE:
            own[acc].append((key, p))
    out = {}
    for acc, items in own.items():
        ratios = [p / statistics.median(consensus[k]) for k, p in items
                  if len(consensus[k]) >= MIN_PEERS and statistics.median(consensus[k]) > 0]
        f = unit_factor(ratios)
        if f != 1:
            out[acc] = f
    return out


def repair_value_units(conn, rounds: int = 5) -> int:
    """Stored filings in thousands (same rule as at ingest, the consensus taken from stored rows): values x1000, and the
    company summaries they were summed into raised by the difference. Repeated until none is left, since a repaired
    filing moves the consensus that may have hidden another one. Returns the number of filings repaired."""
    total = 0
    for _ in range(rounds):
        accs = [r["accession"] for r in conn.execute(VALUE_UNIT_SQL, (MIN_PEERS, THOUSANDS_LOW, THOUSANDS_HIGH)).fetchall()]
        if not accs:
            break
        conn.execute(
            """with d as (select company_id, period_end, sum(value_usd) * 999 as add from holdings_13f
                          where accession = any(%s) and company_id is not null and put_call is null group by 1, 2)
               update holdings_13f_summary s set value_usd = s.value_usd + d.add from d
               where s.company_id = d.company_id and s.period_end = d.period_end""", (accs,))
        conn.execute("update holdings_13f set value_usd = value_usd * 1000 where accession = any(%s)", (accs,))
        total += len(accs)
    return total


# filings whose median price per share is a thousandth of the other stored filings' for the same CUSIP and quarter
VALUE_UNIT_SQL = """
with px as (select accession, manager_cik, period_end, cusip, value_usd / shares as p from holdings_13f
            where share_type = 'SH' and put_call is null and shares > 0 and value_usd > 0),
cons as (select period_end, cusip, percentile_cont(0.5) within group (order by p) as mp from px
         group by 1, 2 having count(distinct accession) >= %s),
r as (select x.accession, x.manager_cik, x.period_end, percentile_cont(0.5) within group (order by x.p / c.mp) as ratio,
             count(*) as positions
      from px x join cons c using (period_end, cusip) where c.mp > 0 group by 1, 2, 3)
select accession, manager_cik, period_end, ratio, positions from r where ratio between %s and %s order by ratio"""


def build_cusip_map(conn, z: zipfile.ZipFile, accs: set[str]) -> dict[str, tuple[str, float, str]]:
    issuers: dict[str, tuple[str, str]] = {}
    for r in rows(z, "INFOTABLE.tsv"):
        if r["ACCESSION_NUMBER"] in accs and r["CUSIP"] and r["CUSIP"] not in issuers:
            issuers[r["CUSIP"]] = (r["NAMEOFISSUER"], (r.get("FIGI") or "").strip())
    figi = {r["value"]: r["company_id"] for r in conn.execute(
        """select i.value, coalesce(c.merged_into_id, c.id)::text as company_id from company_identifiers i
           join companies c on c.id = i.company_id where i.scheme in ('figi', 'composite_figi')""").fetchall()}
    names = defaultdict(list)
    for r in conn.execute("select id::text, name from companies where merged_into_id is null and (cik is not null or country_code = 'US')").fetchall():
        k = norm(r["name"])
        if len(k) >= 3:
            names[k].append(r["id"])
    out = {}
    for cusip, (issuer, f) in issuers.items():
        if f and f in figi:
            out[cusip] = (figi[f], 1.0, "figi")
            continue
        cands = names.get(norm(issuer), [])
        if len(cands) == 1:
            out[cusip] = (cands[0], 0.8, "name")
    with conn.cursor() as cur:
        cur.executemany(
            """insert into cusip_map (cusip, issuer_name, company_id, confidence, method) values (%s,%s,%s,%s,%s)
               on conflict (cusip) do update set issuer_name = excluded.issuer_name, company_id = excluded.company_id,
                 confidence = excluded.confidence, method = excluded.method, updated_at = now()""",
            [(c, issuers[c][0][:300], *out.get(c, (None, None, "unmapped"))) for c in issuers])
    conn.commit()
    print(f"  CUSIPs: {len(issuers)} distinct, mapped {len(out)} ({sum(1 for v in out.values() if v[2] == 'figi')} by FIGI)")
    return out


def load_window(conn, sec: SecClient, window: str, url: str, curated_only: bool, keep: bool) -> None:
    path = sec.download(url, DATA / "sec" / "bulk" / Path(url).name)
    z = zipfile.ZipFile(path)
    chosen, manager_names = pick_accessions(z)
    factors = value_unit_factors(z, chosen)
    print(f"  {len(factors)} filings sent VALUE in thousands: scaled to dollars")
    if curated_only:
        chosen = {a: v for a, v in chosen.items() if v[0] in CURATED_CIKS}
    cmap = build_cusip_map(conn, z, set(chosen))
    # aggregate per (manager, period, cusip, put/call, class)
    agg: dict[tuple, list] = {}
    for r in rows(z, "INFOTABLE.tsv"):
        acc = r["ACCESSION_NUMBER"]
        if acc not in chosen:
            continue
        cik, period = chosen[acc]
        cusip = r["CUSIP"]
        if cusip not in cmap and cik not in CURATED_CIKS:
            continue
        key = (cik, period, cusip, (r.get("PUTCALL") or "").upper() or None, (r.get("TITLEOFCLASS") or "")[:80] or None)
        a = agg.get(key)
        val = float(r["VALUE"] or 0) * factors.get(acc, 1)
        sh = float(r["SSHPRNAMT"] or 0)
        if a is None:
            agg[key] = [val, sh, r.get("SSHPRNAMTTYPE") or None, r["NAMEOFISSUER"][:300], acc]
        else:
            a[0] += val
            a[1] += sh
    # summary per company (all managers, long positions only = no put/call)
    summary: dict[tuple, list] = defaultdict(lambda: [set(), 0.0, 0.0])
    per_company: dict[tuple, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for (cik, period, cusip, pc, _cls), (val, sh, _t, _n, _a) in agg.items():
        if cusip in cmap and pc is None:
            cid = cmap[cusip][0]
            s = summary[(cid, period)]
            s[0].add(cik)
            s[1] += val
            s[2] += sh
            per_company[(cid, period)][cik] += val
    keep_keys = set()
    for (cid, period), holders in per_company.items():
        for cik, _ in heapq.nlargest(TOP_N, holders.items(), key=lambda kv: kv[1]):
            keep_keys.add((cid, period, cik))
    out = []
    managers = {}
    for (cik, period, cusip, pc, cls), (val, sh, typ, issuer, acc) in agg.items():
        cid, conf, method = cmap.get(cusip, (None, None, None))
        if cik in CURATED_CIKS or (cid and (cid, period, cik) in keep_keys):
            out.append((cik, period, cusip, issuer, cls, val, sh, typ, pc, cid, conf, method, acc))
            managers[cik] = manager_names.get(acc) or CURATED_CIKS.get(cik) or cik
    with conn.cursor() as cur:
        cur.executemany(
            """insert into managers_13f (cik, name, is_curated) values (%s,%s,%s)
               on conflict (cik) do update set name = excluded.name, is_curated = excluded.is_curated, updated_at = now()""",
            [(cik, name[:300], cik in CURATED_CIKS) for cik, name in managers.items()])
        periods = sorted({k[1] for k in agg})
        cur.execute("delete from holdings_13f where period_end = any(%s)" + (" and manager_cik = any(%s)" if curated_only else ""),
                    (periods, list(CURATED_CIKS)) if curated_only else (periods,))
        cur.executemany(
            """insert into holdings_13f (manager_cik, period_end, cusip, issuer_name, title_of_class, value_usd, shares,
                   share_type, put_call, company_id, match_confidence, match_method, accession)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict do nothing""", out)
        if not curated_only:
            cur.executemany(
                """insert into holdings_13f_summary (company_id, period_end, holders, value_usd, shares) values (%s,%s,%s,%s,%s)
                   on conflict (company_id, period_end) do update set holders = excluded.holders, value_usd = excluded.value_usd, shares = excluded.shares""",
                [(cid, period, len(s[0]), s[1], s[2]) for (cid, period), s in summary.items()])
    conn.commit()
    missing = [c for c in CURATED_CIKS if c not in {v[0] for v in chosen.values()}]
    print(f"{window}: {len(chosen)} filings, {len(agg)} aggregated positions, stored {len(out)} rows, "
          f"{len(summary)} company summaries; curated not filed in window: {missing}")
    if not keep:
        path.unlink(missing_ok=True)


def main() -> None:
    sec = SecClient()
    windows = window_urls(sec)
    if "--window" in sys.argv:
        w = sys.argv[sys.argv.index("--window") + 1]
        windows = [x for x in windows if x[0] == w] + [x for x in windows if x[0] != w]
    keep = "--keep-zip" in sys.argv
    with connect() as conn:
        load_window(conn, sec, *windows[0], curated_only=False, keep=keep)
        if "--previous" in sys.argv and len(windows) > 1:
            load_window(conn, sec, *windows[1], curated_only=True, keep=keep)


if __name__ == "__main__":
    main()
