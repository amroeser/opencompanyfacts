"""Load SEC insider transactions (Forms 3/4/5) for the companies in this instance.

    .venv/bin/python -m app.insiders [--quarter 2026q3] [--keep-zip]

Source: SEC "Insider Transactions Data Sets" (structured extracts of Forms 3, 4, 5; US public domain),
https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets
Only issuers we hold (companies.cik) are stored; the raw zip is deleted after loading.
"""
import csv
import io
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from app.db import connect
from app.market_common import DATA, SecClient

INDEX = "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets"
csv.field_size_limit(10**8)


def latest_zip_url(sec: SecClient, quarter: str | None) -> str:
    html = sec.get(INDEX).text
    links = re.findall(r'href="([^"]*?(\d{4}q\d)_form345\.zip)"', html)
    if not links:
        sys.exit("no data-set links found on the SEC page")
    if quarter:
        links = [lk for lk in links if lk[1] == quarter] or sys.exit(f"quarter {quarter} not listed")
    href = sorted(links, key=lambda lk: lk[1])[-1][0]
    return href if href.startswith("http") else "https://www.sec.gov" + href


def rows(z: zipfile.ZipFile, name: str):
    with z.open(name) as fh:
        yield from csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8", errors="replace"), delimiter="\t")


def num(s: str | None) -> float | None:
    try:
        return float(s) if s not in (None, "") else None
    except ValueError:
        return None


def date(s: str | None):
    if not s:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:11], fmt).date()
        except ValueError:
            continue
    return None


def relationship(r: dict) -> str:
    rel = (r.get("RPTOWNER_RELATIONSHIP") or "").strip()
    title = (r.get("RPTOWNER_TITLE") or "").strip()
    if title and "officer" in rel.lower():
        return f"{rel} ({title})"
    return rel or title or "—"


def main() -> None:
    quarter = sys.argv[sys.argv.index("--quarter") + 1] if "--quarter" in sys.argv else None
    sec = SecClient()
    url = latest_zip_url(sec, quarter)
    path = sec.download(url, DATA / "sec" / "bulk" / Path(url).name)
    z = zipfile.ZipFile(path)
    with connect() as conn:
        by_cik = {r["cik"]: r["id"] for r in conn.execute(
            "select lpad(cik, 10, '0') as cik, id::text from companies where cik is not null and merged_into_id is null").fetchall()}
        subs = {}
        for r in rows(z, "SUBMISSION.tsv"):
            cik = (r["ISSUERCIK"] or "").zfill(10)
            if cik in by_cik:
                subs[r["ACCESSION_NUMBER"]] = (cik, r["DOCUMENT_TYPE"], date(r["FILING_DATE"]))
        owners: dict[str, tuple[str, str, str]] = {}
        for r in rows(z, "REPORTINGOWNER.tsv"):
            if r["ACCESSION_NUMBER"] in subs and r["ACCESSION_NUMBER"] not in owners:
                owners[r["ACCESSION_NUMBER"]] = (r["RPTOWNERNAME"], (r["RPTOWNERCIK"] or "").zfill(10), relationship(r))
        out = []
        for table, deriv, key in (("NONDERIV_TRANS.tsv", False, "NONDERIV_TRANS_SK"), ("DERIV_TRANS.tsv", True, "DERIV_TRANS_SK")):
            for r in rows(z, table):
                acc = r["ACCESSION_NUMBER"]
                if acc not in subs:
                    continue
                cik, form, filed = subs[acc]
                name, pcik, rel = owners.get(acc, ("Unknown reporting person", None, "—"))
                out.append((
                    by_cik[cik], cik, acc, form, filed, name, pcik, rel, date(r.get("TRANS_DATE")), r.get("TRANS_CODE") or None,
                    r.get("SECURITY_TITLE") or None, num(r.get("TRANS_SHARES")), num(r.get("TRANS_PRICEPERSHARE")),
                    (r.get("TRANS_ACQUIRED_DISP_CD") or None) and r["TRANS_ACQUIRED_DISP_CD"][:1],
                    num(r.get("SHRS_OWND_FOLWNG_TRANS")), (r.get("DIRECT_INDIRECT_OWNERSHIP") or None) and r["DIRECT_INDIRECT_OWNERSHIP"][:1],
                    deriv, f"{acc}:{'D' if deriv else 'N'}:{r[key]}",
                ))
        with conn.cursor() as cur:
            cur.executemany(
                """insert into insider_transactions (company_id, issuer_cik, accession, form, filed_on, person_name, person_cik,
                       relationship, transaction_date, transaction_code, security_title, shares, price, acquired_disposed,
                       shares_after, direct_indirect, is_derivative, source_row)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) on conflict (source_row) do nothing""",
                out)
        conn.commit()
        n = conn.execute("select count(*) as n, count(distinct company_id) as c from insider_transactions").fetchone()
    print(f"{Path(url).name}: {len(subs)} filings of our issuers, {len(out)} transaction rows; table now {n['n']} rows / {n['c']} companies")
    if "--keep-zip" not in sys.argv:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
