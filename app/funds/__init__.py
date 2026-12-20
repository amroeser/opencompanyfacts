"""Fund holdings from SEC Form N-PORT data sets (DERA structured data, quarterly).

    .venv/bin/python -m app.funds [path/to/YYYYqN_nport.zip] [--keep-zip]
    .venv/bin/python -m app.funds                # newest quarter from sec.gov, if not loaded yet (scheduled weekly)

Matching of a holding to one of our companies, strongest first (match_method lei | isin | cusip):
  1. ISSUER_LEI = companies.lei                         (confidence 1.0)
  2. IDENTIFIER_ISIN in company_identifiers (isin)      (0.95)
  3. ISSUER_CUSIP = CUSIP part of a US/CA ISIN we hold  (0.9)
Name-only matches are not used (too many false positives). Only equity holdings (ASSET_CAT EC/EP) count.
The zip is read member by member without extracting (disk is tight) and deleted afterwards unless --keep-zip.
Source: U.S. Securities and Exchange Commission, Form N-PORT data sets (public domain).
"""
from __future__ import annotations

import csv
import io
import re
import shutil
import sys
import zipfile
from pathlib import Path

from app.db import connect

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ZIP = ROOT / "data" / "sec" / "2026q3_nport.zip"
SOURCE = "U.S. SEC, Form N-PORT data sets (public domain)"
csv.field_size_limit(10_000_000)


def _rows(z: zipfile.ZipFile, name: str):
    with z.open(name) as raw:
        yield from csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline=""), delimiter="\t")


def _num(v: str | None) -> float | None:
    try:
        return float(v) if v not in (None, "", "N/A") else None
    except ValueError:
        return None


def _usd(r: dict) -> float:
    """CURRENCY_VALUE is the position's value in USD (N-PORT valUSD). Checked on Samsung Electronics,
    2026Q3: per-share values ~USD 175–220 across KRW and USD lines, total USD 155 bn. EXCHANGE_RATE is
    filled inconsistently (0.000701 vs 1507 for KRW), so it is not used."""
    return _num(r.get("CURRENCY_VALUE")) or 0.0


def _date(v: str | None):
    """N-PORT dates come as DD-MON-YYYY (older files) or YYYY-MM-DD."""
    from datetime import datetime
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime((v or "").strip()[:11], fmt).date()
        except ValueError:
            continue
    return None


def matcher(conn, z: zipfile.ZipFile):
    """match(row) -> (company id, method, confidence) or None, for a row of FUND_REPORTED_HOLDING (see the module docstring)."""
    by_lei = {r["lei"]: r["id"] for r in conn.execute(
        "select lei, id::text from companies where lei is not null and merged_into_id is null").fetchall()}
    by_isin = {r["value"]: r["company_id"] for r in conn.execute(
        "select value, company_id::text from company_identifiers where scheme = 'isin'").fetchall()}
    by_cusip = {isin[2:11]: cid for isin, cid in by_isin.items() if isin[:2] in ("US", "CA")}
    hold_isin: dict[str, str] = {}
    for r in _rows(z, "IDENTIFIERS.tsv"):
        isin = (r.get("IDENTIFIER_ISIN") or "").strip()
        if isin in by_isin:
            hold_isin[r["HOLDING_ID"]] = by_isin[isin]

    def match(r: dict) -> tuple[str, str, float] | None:
        lei, cusip = (r.get("ISSUER_LEI") or "").strip(), (r.get("ISSUER_CUSIP") or "").strip()
        if lei in by_lei:
            return by_lei[lei], "lei", 1.0
        if r["HOLDING_ID"] in hold_isin:
            return hold_isin[r["HOLDING_ID"]], "isin", 0.95
        if cusip in by_cusip:
            return by_cusip[cusip], "cusip", 0.9
        return None
    return match


def load(zip_path: Path) -> dict:
    z = zipfile.ZipFile(zip_path)
    with connect() as conn:
        match = matcher(conn, z)

    agg: dict[tuple[str, str], dict] = {}
    scanned = matched = 0
    for r in _rows(z, "FUND_REPORTED_HOLDING.tsv"):
        scanned += 1
        if (r.get("ASSET_CAT") or "") not in ("EC", "EP"):
            continue
        hit = match(r)
        if not hit:
            continue
        cid, method, conf = hit
        cusip = (r.get("ISSUER_CUSIP") or "").strip()
        matched += 1
        key = (r["ACCESSION_NUMBER"], cid)
        a = agg.setdefault(key, {"issuer_name": (r.get("ISSUER_NAME") or "")[:300], "cusip": cusip or None, "isin": None,
                                 "balance": 0.0, "value": 0.0, "pct": 0.0, "method": method, "conf": conf})
        a["balance"] += _num(r.get("BALANCE")) or 0.0
        a["value"] += _usd(r)
        a["pct"] += _num(r.get("PERCENTAGE")) or 0.0
        a["conf"] = max(a["conf"], conf)

    accessions = {k[0] for k in agg}
    info = {r["ACCESSION_NUMBER"]: r for r in _rows(z, "FUND_REPORTED_INFO.tsv") if r["ACCESSION_NUMBER"] in accessions}
    reg = {r["ACCESSION_NUMBER"]: r for r in _rows(z, "REGISTRANT.tsv") if r["ACCESSION_NUMBER"] in accessions}
    sub = {r["ACCESSION_NUMBER"]: r for r in _rows(z, "SUBMISSION.tsv") if r["ACCESSION_NUMBER"] in accessions}
    z.close()

    with connect() as conn:
        fund_ids: dict[str, str] = {}
        for acc in accessions:
            i, g, s = info.get(acc, {}), reg.get(acc, {}), sub.get(acc, {})
            name = i.get("SERIES_NAME") or g.get("REGISTRANT_NAME") or acc
            row = conn.execute(
                """insert into funds (series_id, filer_cik, name, report_date, total_net_assets, accession)
                   values (%s, %s, %s, %s, %s, %s)
                   on conflict (accession) do update set name = excluded.name, report_date = excluded.report_date returning id::text""",
                (i.get("SERIES_ID") or None, g.get("CIK") or None, name[:300],
                 _date(s.get("REPORT_DATE") or s.get("REPORT_ENDING_PERIOD")), _num(i.get("NET_ASSETS")), acc)).fetchone()
            if row is None:
                continue
            fund_ids[acc] = row["id"]
        with conn.cursor() as cur:
            cur.executemany(
                """insert into fund_holdings (fund_id, company_id, issuer_name, cusip, isin, balance, value_usd, pct_of_nav, match_method, match_confidence)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   on conflict (fund_id, company_id, issuer_name) do update set balance = excluded.balance, value_usd = excluded.value_usd,
                     pct_of_nav = excluded.pct_of_nav, match_confidence = excluded.match_confidence""",
                [(fund_ids[acc], cid, a["issuer_name"], a["cusip"], a["isin"], a["balance"], a["value"], a["pct"], a["method"], a["conf"])
                 for (acc, cid), a in agg.items() if acc in fund_ids])
        conn.commit()
    return {"holdings_scanned": scanned, "holdings_matched": matched, "funds": len(accessions), "fund_company_pairs": len(agg)}


LISTING = "https://www.sec.gov/data-research/sec-markets-data/form-n-port-data-sets"
MARKER = ROOT / "data" / "sec" / "nport_loaded.txt"  # the quarter loaded last ("2026q3")
_ZIP_LINK = re.compile(r'href="(/files/dera/data/form-n-port-data-sets/(\d{4}q[1-4])_nport\.zip)"')


def newest_quarter(html: str) -> tuple[str, str] | None:
    """(absolute zip URL, quarter) of the newest data set linked from the SEC listing page."""
    found = sorted({(q, href) for href, q in _ZIP_LINK.findall(html)}, reverse=True)
    return (f"https://www.sec.gov{found[0][1]}", found[0][0]) if found else None


def fetch_newest() -> Path | None:
    """Download the newest quarter's zip unless it was loaded already (SEC fair access: declared User-Agent,
    throttled requests via app.ingest_edgar). Returns the local path, or None when there is nothing new."""
    from app.ingest_edgar import MIN_FREE_GB, client, sec_get
    hit = newest_quarter(sec_get(LISTING).text)
    if not hit:
        print("no N-PORT data set linked on the SEC page")
        return None
    url, quarter = hit
    if MARKER.exists() and MARKER.read_text().strip() == quarter:
        print(f"N-PORT {quarter} already loaded")
        return None
    dest = ROOT / "data" / "sec" / f"{quarter}_nport.zip"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(dest.parent).free / 1e9 < MIN_FREE_GB + 5:
        print(f"less than {MIN_FREE_GB + 5:.0f} GB free; N-PORT {quarter} not downloaded")
        return None
    with client().stream("GET", url, timeout=900) as r:
        r.raise_for_status()
        with dest.open("wb") as f:
            for part in r.iter_bytes(1 << 20):
                f.write(part)
    print(f"downloaded {url} ({dest.stat().st_size / 1e6:.0f} MB)")
    return dest


def main(argv: list[str]) -> None:
    args = [a for a in argv if not a.startswith("--")]
    if args:
        path = Path(args[0])
    elif DEFAULT_ZIP.exists():
        path = DEFAULT_ZIP
    else:
        path = fetch_newest()
        if path is None:
            refresh_extras()       # prospectuses come every month, not only with a new quarter
            return
    if not path.exists():
        sys.exit(f"{path} not found; download the quarter's N-PORT zip from sec.gov/dera first")
    from app.funds import lookthrough      # every filing with its whole portfolio; writes fund_holdings too (load() is the older, narrower pass)
    print(lookthrough.load(path))
    if m := re.match(r"(\d{4}q[1-4])_nport\.zip$", path.name):
        MARKER.parent.mkdir(parents=True, exist_ok=True)
        MARKER.write_text(m.group(1))
        with connect() as conn:      # app.funds.history knows it is loaded
            conn.execute("insert into fund_quarters (quarter, filings) values (%s, 0) on conflict (quarter) do update set loaded_at = now()", (m.group(1),))
            conn.commit()
    if "--keep-zip" not in argv:
        path.unlink()
        print(f"deleted {path.name} (disk)")
    refresh_extras()


def _latest() -> str:
    from app.funds.lookthrough import mark_latest
    with connect() as conn:
        mark_latest(conn)
        conn.commit()
    return "newest filing per fund marked"


def refresh_extras() -> None:
    """After a quarter: one fund per series (trusts that filed with and without series id joined), share-class tickers, costs
    from the prospectus data sets, the SEC's words for the codes, peers by overlap. Each is an extra: a failure is printed and
    the others still run."""
    from app.funds import fees, history, labels, names, peers
    for name, step in (("newest filings", _latest), ("readable names", names.refresh), ("share classes", history.classes), ("fees", fees.load), ("code words", labels.refresh),
                       ("peers", peers.refresh)):
        try:
            print(f"{name}: {step()}", flush=True)
        except Exception as e:  # noqa: BLE001
            print(f"{name}: {e.__class__.__name__}: {str(e)[:160]}", flush=True)
