"""Bulk helper: every annual report of an index for one fiscal year (fix:data-access).

    .venv/bin/python -m app.bulk_reports --index DAX --year 2024 [--out data/bulk] [--originals] [--include-issuer-text]

Writes <out>/<INDEX>-<YEAR>/ with
  manifest.csv     one row per annual report: company, identifiers, filing, source, licence, links
  financials.csv   standardised annual figures of that fiscal year (line item, value, currency, filing, method, page)
  markdown/        converted text of the reports whose source licence allows redistribution
  originals/       (--originals) the original files, copied from the object store or fetched from the public source
  README.txt       what is in the folder and what may be shared

What is left out, always: prices and anything derived from them (provider terms). Text of reports taken from issuer
websites (de_issuer_ir, eu_issuer_ir) is reproduced for research only; it is written only with --include-issuer-text
(or include_issuer_text=true on the API) and the folder is then labelled "local research use, do not redistribute".
The same rules apply to the ZIP served by GET /v1/indices/{code}/reports.
"""
from __future__ import annotations

import argparse
import csv
import io
import shutil
import zipfile
from pathlib import Path

from app.db import connect
from app.storage import OBJECTS, read_text

# sources whose documents are reproduced under a research exception and must not be passed on
RESTRICTED_SOURCES = {"de_issuer_ir", "eu_issuer_ir"}
MANIFEST_FIELDS = ["company", "slug", "lei", "country", "filing_id", "title", "type", "fiscal_year", "period_end", "published",
                   "source", "source_key", "licence", "redistributable", "has_text", "has_financials", "source_url",
                   "document_path", "markdown_path"]
FIN_FIELDS = ["company", "slug", "fiscal_year", "period_end", "line_item", "label", "value", "currency", "method", "page",
              "filing_id"]
MAX_ZIP_MEMBERS = 200  # larger universes (S&P 500 ...) go through the CLI, which writes to disk instead of memory


def reports(conn, index_code: str, fiscal_year: int) -> list[dict]:
    """Annual reports (type AR) of the index members for the fiscal year; companies without one get an empty row."""
    return conn.execute(
        """select c.name as company, c.slug, c.lei, c.country_code as country, c.id::text as company_id,
                  f.id::text as filing_id, f.title, t.code as type, f.fiscal_year, f.period_end::text,
                  f.released_at::date::text as published, s.name as source, s.key as source_key, s.licence, f.source_url,
                  exists (select 1 from filing_texts ft where ft.filing_id = f.id and ft.is_current) as has_text,
                  exists (select 1 from financial_values fv where fv.source_filing_id = f.id and fv.known_to is null) as has_financials
           from index_members im join companies c on c.id = im.company_id
           left join lateral (
               select f.* from filings f join filing_types t2 on t2.id = f.filing_type_id
               where f.company_id = c.id and t2.code = 'AR' and f.fiscal_year = %(fy)s and f.withdrawn_at is null
           ) f on true
           left join filing_types t on t.id = f.filing_type_id
           left join sources s on s.id = f.source_id
           where im.index_code = upper(%(idx)s)
           order by c.name, f.released_at""", {"idx": index_code, "fy": fiscal_year}).fetchall()


def manifest_rows(rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        fid = r["filing_id"]
        free = bool(fid) and r["source_key"] not in RESTRICTED_SOURCES
        out.append({**{k: r.get(k) for k in MANIFEST_FIELDS if k in r},
                    "redistributable": "yes" if free else ("no" if fid else ""),
                    "document_path": f"/v1/filings/{fid}/document" if fid else "",
                    "markdown_path": f"/v1/filings/{fid}/markdown" if fid and r["has_text"] else ""})
    return out


def financial_rows(conn, rows: list[dict], fiscal_year: int) -> list[dict]:
    cids = sorted({r["company_id"] for r in rows})
    if not cids:
        return []
    from app.routers.financials import tree_order
    place = tree_order(conn)
    out = conn.execute(
        """select c.name as company, c.slug, d.statement, fv.fiscal_year, fv.period_end::text, fv.line_item_code as line_item,
                  d.name as label, fv.value::float8 as value, fv.currency, fv.method, fv.source_page as page,
                  fv.source_filing_id::text as filing_id
           from financial_values fv join companies c on c.id = fv.company_id
           join line_item_definitions d on d.code = fv.line_item_code
           where fv.company_id = any(%s::uuid[]) and fv.fiscal_year = %s and fv.fiscal_period = 'FY' and fv.known_to is null
           order by c.name, d.statement""", (cids, fiscal_year)).fetchall()
    return sorted(out, key=lambda r: (r["company"], r["statement"], place.get(r["line_item"], ())))   # parent before its lines


def _csv(rows: list[dict], fields: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def readme(index_code: str, fiscal_year: int, n_reports: int, n_text: int, issuer_text: bool) -> str:
    lines = [f"Open Company Facts bulk download: {index_code.upper()} annual reports, fiscal year {fiscal_year}", "",
             f"Reports listed: {n_reports}. Converted texts included: {n_text}.", "",
             "manifest.csv    one row per report with source, licence and links (paths are relative to this instance's API)",
             "financials.csv  standardised annual figures; every value names its filing, extraction method and page",
             "markdown/       converted report text", "",
             "Not included: share prices or anything derived from them (provider terms forbid redistribution)."]
    if issuer_text:
        lines += ["", "LOCAL RESEARCH USE ONLY - DO NOT REDISTRIBUTE.",
                  "This folder contains text of reports taken from issuer websites (sources de_issuer_ir / eu_issuer_ir),",
                  "reproduced for research under the text-and-data-mining exceptions (Section 60d UrhG, Art. 3 Directive 2019/790).",
                  "Keep it on this machine or inside your research group."]
    else:
        lines += ["", "Text of reports taken from issuer websites is left out (column redistributable = no);",
                  "on a self-hosted instance it can be added for local research with --include-issuer-text."]
    return "\n".join(lines) + "\n"


def _texts(conn, rows: list[dict], issuer_text: bool):
    """(file name, markdown) for every report with text whose licence allows it (or all, for local research)."""
    for r in rows:
        if not r["filing_id"] or not r["has_text"]:
            continue
        if r["source_key"] in RESTRICTED_SOURCES and not issuer_text:
            continue
        t = conn.execute("select storage_key from filing_texts where filing_id = %s and is_current", (r["filing_id"],)).fetchone()
        try:
            md = read_text(t["storage_key"])
        except (FileNotFoundError, TypeError):
            continue
        yield f"markdown/{r['slug']}-{r['fiscal_year']}-{r['filing_id'][:8]}.md", md


def build_zip(conn, index_code: str, fiscal_year: int, content: str, issuer_text: bool) -> tuple[bytes, dict]:
    """ZIP in memory: manifest + README always; financials.csv and/or markdown/ by `content` (manifest|financials|markdown|all)."""
    rows = reports(conn, index_code, fiscal_year)
    man = manifest_rows(rows)
    buf = io.BytesIO()
    n_text = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.csv", _csv(man, MANIFEST_FIELDS))
        if content in ("financials", "all"):
            z.writestr("financials.csv", _csv(financial_rows(conn, rows, fiscal_year), FIN_FIELDS))
        if content in ("markdown", "all"):
            for name, md in _texts(conn, rows, issuer_text):
                z.writestr(name, md)
                n_text += 1
        n_reports = sum(1 for r in rows if r["filing_id"])
        z.writestr("README.txt", readme(index_code, fiscal_year, n_reports, n_text, issuer_text and n_text > 0))
    return buf.getvalue(), {"members": len({r["company_id"] for r in rows}), "reports": n_reports, "texts": n_text}


def _fetch_original(conn, filing_id: str, dest: Path) -> str:
    """Copy the stored original, or fetch it from its public source (allowed hosts only). Returns a status word."""
    from urllib.parse import urlparse

    import httpx

    from app.main import DOCUMENT_SOURCE_HOSTS, DOCUMENT_UA
    d = conn.execute("select storage_key, original_name, stored, source_url from filing_documents where filing_id = %s and role = 'main' limit 1",
                     (filing_id,)).fetchone()
    if not d:
        return "no document"
    target = dest / f"{filing_id[:8]}-{d['original_name']}"
    src = OBJECTS / d["storage_key"] if d["storage_key"] else None
    if d["stored"] and src and src.exists():
        shutil.copyfile(src, target)
        return "copied"
    if not d["source_url"] or urlparse(d["source_url"]).hostname not in DOCUMENT_SOURCE_HOSTS:
        return "not stored, no public source"
    with httpx.stream("GET", d["source_url"], timeout=120, follow_redirects=True, headers={"User-Agent": DOCUMENT_UA}) as r:
        if r.status_code != 200:
            return f"source returned {r.status_code}"
        with target.open("wb") as f:
            for chunk in r.iter_bytes(1 << 16):
                f.write(chunk)
    return "downloaded"


def write_folder(index_code: str, fiscal_year: int, out: Path, originals: bool, issuer_text: bool) -> Path:
    import time

    target = out / f"{index_code.upper()}-{fiscal_year}"
    (target / "markdown").mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        rows = reports(conn, index_code, fiscal_year)
        (target / "manifest.csv").write_text(_csv(manifest_rows(rows), MANIFEST_FIELDS), encoding="utf-8")
        (target / "financials.csv").write_text(_csv(financial_rows(conn, rows, fiscal_year), FIN_FIELDS), encoding="utf-8")
        n_text = 0
        for name, md in _texts(conn, rows, issuer_text):
            (target / name).write_text(md, encoding="utf-8")
            n_text += 1
        if originals:
            (target / "originals").mkdir(exist_ok=True)
            for r in rows:
                if not r["filing_id"]:
                    continue
                if r["source_key"] in RESTRICTED_SOURCES and not issuer_text:
                    continue
                status = _fetch_original(conn, r["filing_id"], target / "originals")
                print(f"  {r['company']}: {status}")
                if status == "downloaded":
                    time.sleep(0.2)  # SEC fair access: well below 10 requests per second
        n_reports = sum(1 for r in rows if r["filing_id"])
    (target / "README.txt").write_text(readme(index_code, fiscal_year, n_reports, n_text, issuer_text and n_text > 0), encoding="utf-8")
    print(f"wrote {target} ({n_reports} reports, {n_text} texts)")
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--index", required=True)
    ap.add_argument("--year", type=int, required=True)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "data" / "bulk"))
    ap.add_argument("--originals", action="store_true", help="also copy or download the original files")
    ap.add_argument("--include-issuer-text", action="store_true", help="local research use: include issuer-website reports")
    a = ap.parse_args()
    write_folder(a.index, a.year, Path(a.out), a.originals, a.include_issuer_text)


if __name__ == "__main__":
    main()
