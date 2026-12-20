"""Per-filing fingerprints of the PDF extractors (app.financials_pdf.run, app.financials_pdf.segments).

A PDF report is read again only when something its result depends on changed: the stored document, its page map,
the parser code, the mapping version, ... (the caller hashes what applies to it). Stored in pdf_extract_state
(migration 0056); a filing without a row is read. `keys` holds the values a reading printed ("line_item|year");
gaps() finds filings with a printed key that has no current value any more, so they are read again too.
"""
from __future__ import annotations

import hashlib
import json
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _pkg(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "-"


def code_version(*files: Path) -> str:
    """Hash of the given source files and of the PDF libraries: a code or library change reads every PDF again once."""
    h = hashlib.sha256()
    for f in files:
        h.update(f.name.encode() + b"\0" + f.read_bytes() + b"\0")
    h.update(f"pdfplumber {_pkg('pdfplumber')} pdfminer {_pkg('pdfminer.six')}".encode())
    return h.hexdigest()[:16]


def fingerprint(**parts) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def load(conn, extractor: str) -> dict[str, str]:
    """filing id -> fingerprint of its last reading."""
    return {str(r["filing_id"]): r["fingerprint"] for r in conn.execute(
        "select filing_id, fingerprint from pdf_extract_state where extractor = %s", (extractor,)).fetchall()}


def save(conn, filing_id, extractor: str, fp: str, keys: list[str] | None = None) -> None:
    conn.execute(
        """insert into pdf_extract_state (filing_id, extractor, fingerprint, keys, read_at) values (%s, %s, %s, %s, now())
           on conflict (filing_id, extractor) do update set fingerprint = excluded.fingerprint, keys = excluded.keys,
             read_at = excluded.read_at""", (filing_id, extractor, fp, keys or []))


def gaps(conn, extractor: str) -> set[str]:
    """Filings with a printed FY value (key "line_item|year") for which no current value exists now: what a full
    re-read would write again (prefer_xbrl retired the PDF value and the XBRL value went away, or the value of the
    year's own report that blocked a comparative went away)."""
    return {str(r["filing_id"]) for r in conn.execute(
        """select s.filing_id from pdf_extract_state s join filings f on f.id = s.filing_id
           where s.extractor = %s and exists (
             select 1 from unnest(s.keys) k where not exists (
               select 1 from financial_values v
               where v.company_id = f.company_id and v.line_item_code = split_part(k, '|', 1)
                 and v.fiscal_year = split_part(k, '|', 2)::smallint and v.fiscal_period = 'FY'
                 and v.consolidation = 'consolidated' and v.known_to is null))""", (extractor,)).fetchall()}
