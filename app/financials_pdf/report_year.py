"""The fiscal year of a German issuer's annual report, where the source names none or a wrong one.

    python -m app.financials_pdf.report_year            # list
    python -m app.financials_pdf.report_year --apply

A report without a year is never the own report of any year (its figures count as comparatives and replace nothing), and a report
under a wrong year gives no figures at all (app.pipeline_de.no_own_year). The year is read from the report itself: the dates of
its year end that it prints again and again ("31 December 2025"). Reports whose year does not end in December and that carry a
year already stay as they are (sources count "2024/25" from its start). Also withdraws the figures of half-year reports that were
filed as annual reports. Reads stored text; opens no PDF.
"""
from __future__ import annotations

import re
import sys
from collections import Counter

from app.db import connect
from app.storage import read_text

_M = {"january": 1, "januar": 1, "february": 2, "februar": 2, "march": 3, "märz": 3, "april": 4, "may": 5, "mai": 5, "june": 6, "juni": 6, "july": 7, "juli": 7,
      "august": 8, "september": 9, "october": 10, "oktober": 10, "november": 11, "december": 12, "dezember": 12}
_DAY_FIRST = re.compile(rf"\b(\d{{1,2}})\.?\s({'|'.join(_M)})\s(20\d\d)", re.I)
_MONTH_FIRST = re.compile(rf"\b({'|'.join(_M)})\s(\d{{1,2}}),?\s(20\d\d)", re.I)
_NUMBERS = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(20\d\d)")
MIN_DATES = 10
SHARE = 0.4  # the report's own year end stands at least this often, next to the most frequent one


def year_end(text: str) -> tuple[int, str] | None:
    """(year, MM-DD) of the report's own balance sheet date, None when its text does not settle it. Pure."""
    dates: Counter = Counter()
    for d, m, y in _DAY_FIRST.findall(text):
        dates[(_M[m.lower()], int(d), int(y))] += 1
    for m, d, y in _MONTH_FIRST.findall(text):
        dates[(_M[m.lower()], int(d), int(y))] += 1
    for d, m, y in _NUMBERS.findall(text):
        dates[(int(m), int(d), int(y))] += 1
    ends = Counter()
    for (m, d, _y), n in dates.items():
        if d >= 28:
            ends[(m, 28 if m == 2 else d)] += n
    if not ends:
        return None
    (month, day), _n = ends.most_common(1)[0]
    years = Counter()
    for (m, d, y), n in dates.items():
        if m == month and (d == day or month == 2 and d in (28, 29)):
            years[y] += n
    top = years.most_common(1)[0][1]
    if top < MIN_DATES:
        return None
    year = max(y for y, n in years.items() if n >= SHARE * top)
    return year, f"{month:02d}-{day:02d}"


def decide(fiscal_year: int | None, end: tuple[int, str] | None) -> int | None:
    """The year to store, None to leave the filing as it is. Pure."""
    if end is None or end[0] == fiscal_year:
        return None
    if fiscal_year is not None and end[1] != "12-31":
        return None
    return end[0]


def interim(text: str) -> str | None:
    """The report names itself a half-year or quarterly report on its first two pages. Pure."""
    from app.financials_pdf.locate import split_pages
    from app.financials_pdf.textread import INTERIM

    pages = split_pages(text)
    m = INTERIM.search("\n".join(pages.get(n, "") for n in (1, 2))[:1500])
    return m.group(0) if m else None


def run(conn, apply: bool = False, slug: str | None = None) -> list[dict]:
    out = []
    for f in conn.execute(
            """select distinct on (f.id) f.id, c.slug, f.fiscal_year as fy, f.title, ft.storage_key,
                      (select count(*) from financial_values v where v.source_filing_id = f.id and v.known_to is null and v.method = 'pdf_table') as n
               from filings f join companies c on c.id = f.company_id join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
               join sources s on s.id = f.source_id and s.key in ('de_issuer_ir', 'eu_issuer_ir')
               join filing_texts ft on ft.filing_id = f.id and ft.is_current
               join filing_documents d on d.filing_id = f.id and d.role = 'main' and d.mime_type = 'application/pdf'
               where f.withdrawn_at is null and c.country_code = any(%s) and (%s::text is null or c.slug = %s) order by f.id""",
            (["DE", "LU", "AT", "NL"], slug, slug)).fetchall():
        conn.commit()
        try:
            text = read_text(f["storage_key"])
        except OSError:
            continue
        if why := interim(text):
            if f["n"]:
                out.append({**f, "what": f"{f['n']} figures withdrawn: {why}"})
                if apply:
                    conn.execute("""update financial_values set known_to = now(), qc_flags = array(select distinct x from unnest(qc_flags || 'implausible'::text) x)
                                    where source_filing_id = %s and known_to is null and method = 'pdf_table'""", (f["id"],))
                    conn.execute("update pdf_extract_state set keys = '{}' where filing_id = %s and extractor = 'statements'", (f["id"],))
            continue
        end = year_end(text)
        year = decide(f["fy"], end)
        if year is None:
            continue
        out.append({**f, "what": f"fiscal year {f['fy']} -> {year} (year end {end[1]})"})
        if apply:
            conn.execute("update filings set fiscal_year = %s, period_end = %s where id = %s", (year, f"{year}-{end[1]}", f["id"]))
    if apply:
        conn.commit()
    return out


def main(argv: list[str]) -> int:
    with connect() as conn:
        res = run(conn, "--apply" in argv, argv[argv.index("--company") + 1] if "--company" in argv else None)
    for r in res:
        print(f"{r['slug']:36} {r['title'][:50]:50} {r['what']}")
    print(f"{len(res)} reports")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
