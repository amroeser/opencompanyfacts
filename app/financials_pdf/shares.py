"""Number of shares from the text of annual reports, for market capitalisation and multiples.

    .venv/bin/python -m app.financials_pdf.shares [--company <slug>] [--dry-run]

Annual reports read from PDF give the statements but rarely a share count line, so market cap, P/B and the
multiples history stayed empty for most German issuers. Every annual report states its share capital in the equity
note or the share section, in a fixed form: "The capital stock ... is divided into 982,424,082 no-par registered
shares", "Das Grundkapital ... ist eingeteilt in 2.641.318.800 ... Stückaktien". This module reads that statement
(pure function shares_from_text) and stores it as shares_outstanding of the report's fiscal year.

Rules (nothing is guessed):
- only a statement about the share capital itself: "authorised", "conditional", "up to" (authorised or conditional
  capital), and statements that name a second share class (preference shares, Vorzugsaktien, a share of the capital
  in percent) are left out: one count for a company with two listed classes would misstate its market cap;
- the count stated most often wins; it must lie between 100,000 and 30 billion;
- when the report's net income to owners and basic EPS are stored, net income / EPS (the weighted average shares)
  must agree within 20 % (buy-backs and issues move the year-end count, a wrong number is off by far more);
- stored only where the fiscal year has no share count from XBRL (method pdf_table, confidence 0.7, page cited).
"""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter

from app.db import connect
from app.storage import read_text

MAPPING_VERSION = "pdf-shares-2026.12"
NUMBER = r"(\d{1,3}(?:[.,   ]\d{3}){2,})"
STATEMENT = re.compile(
    r"(?is)(?:divided\s+into|consist(?:s|ed)?\s+of|compris(?:es|ed|ing)|composed\s+of|represented\s+by|"
    r"eingeteilt\s+in|besteht\s+aus|zerlegt\s+in|unterteilt\s+in|(?:ist|war)\s+in)\s+(?:a\s+total\s+of\s+|insgesamt\s+)?" + NUMBER +
    r"(?:\s*\([^)]{0,60}\))?\s+(?:Stück\s+)?([^.;]{0,120})")
SHARE_WORDS = re.compile(r"(?i)^(?:[\w\s,-]{0,60}?)\b(?:shares|stückaktien|namensaktien|inhaberaktien|aktien)\b")
CAPITAL_WORDS = re.compile(r"(?i)capital|grundkapital|stock")
NOT_ISSUED = re.compile(r"(?i)authori[sz]ed|conditional|contingent|bedingt|genehmigt|up\s+to\s*$|bis\s+zu\s*$|"
                        r"increase|erhöh|new\s+shares|neue[nr]?\s")
OTHER_CLASS = re.compile(r"(?i)preferen|preferred|vorzug|non-voting|stimmrechtslos|\d\s?%|\bclass\s+[ab]\b")
MIN_SHARES, MAX_SHARES = 1e5, 3e10
EPS_TOLERANCE = 0.2


def _int(s: str) -> int:
    return int(re.sub(r"\D", "", s))


def shares_from_text(md: str) -> tuple[int, int | None, str] | None:
    """(share count, page, evidence) from the share-capital statement of a report text with page markers. Pure."""
    found: list[tuple[int, int | None, str]] = []
    for m in STATEMENT.finditer(md):
        before = md[max(0, m.start() - 220):m.start()]
        tail = m.group(2)
        if not SHARE_WORDS.search(tail) or not CAPITAL_WORDS.search(before + tail[:40]):
            continue
        sentence_start = max(before.rfind(". "), before.rfind("\n\n"))
        rest = md[m.start():m.start() + 400]
        end = re.search(r"\.\s+[A-ZÄÖÜ]|\n\n", rest[len(m.group(0)) // 2:])
        sentence = before[sentence_start + 1:] + (rest[:len(m.group(0)) // 2 + end.start()] if end else rest)
        if NOT_ISSUED.search(before[-120:]) or NOT_ISSUED.search(tail[:40]) or OTHER_CLASS.search(sentence):
            continue
        n = _int(m.group(1))
        if not MIN_SHARES <= n <= MAX_SHARES:
            continue
        pages = re.findall(r"<!--\s*page\s+(\d+)\s*-->", md[:m.start()])
        found.append((n, int(pages[-1]) if pages else None, re.sub(r"\s+", " ", md[max(0, m.start() - 120):m.end()])[:400]))
    if not found:
        return None
    best, _ = Counter(n for n, _, _ in found).most_common(1)[0]
    return next(f for f in found if f[0] == best)


def agrees_with_eps(shares: float, net_income: float | None, eps: float | None) -> bool:
    """True when no check is possible or net income / basic EPS lies within EPS_TOLERANCE of the count. Pure."""
    if not net_income or not eps or net_income / eps <= 0:
        return True
    return abs(net_income / eps - shares) <= EPS_TOLERANCE * shares


TODO = """
select distinct on (f.company_id) f.id, f.company_id, ft.storage_key, f.period_end,
       coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) as fy
from filings f join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
join filing_texts ft on ft.filing_id = f.id and ft.is_current
join companies c on c.id = f.company_id
where f.withdrawn_at is null and coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) >= 2022
  and (%(slug)s::text is null or c.slug = %(slug)s)
  and not exists (select 1 from financial_values v where v.company_id = f.company_id and v.known_to is null
                  and v.fiscal_period = 'FY' and v.fiscal_year = coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1)
                  and v.line_item_code in ('shares_outstanding', 'shares_weighted_basic', 'shares_weighted_diluted'))
order by f.company_id, coalesce(f.fiscal_year, extract(year from f.released_at)::int - 1) desc, ft.char_count desc
"""


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.financials_pdf.shares")
    ap.add_argument("--company")
    ap.add_argument("--dry-run", action="store_true", help="print what would be stored")
    a = ap.parse_args(argv)
    stats = Counter()
    with connect() as conn:
        todo = conn.execute(TODO, {"slug": a.company}).fetchall()
        conn.commit()
        for f in todo:
            try:
                md = read_text(f["storage_key"])
            except FileNotFoundError:
                stats["no text"] += 1
                continue
            got = shares_from_text(md)
            if not got:
                stats["no statement"] += 1
                continue
            n, page, _evidence = got
            v = {r["line_item_code"]: r["v"] for r in conn.execute(
                """select line_item_code, value::float8 as v from financial_values where company_id = %s and fiscal_year = %s
                   and fiscal_period = 'FY' and known_to is null and line_item_code in ('net_income_parent', 'eps_basic')""",
                (f["company_id"], f["fy"])).fetchall()}
            if not agrees_with_eps(n, v.get("net_income_parent"), v.get("eps_basic")):
                stats["disagrees with EPS"] += 1
                continue
            if a.dry_run:
                print(f"  {n:>15,}  p{page}  {_evidence[:160]}")
                stats["would store"] += 1
                continue
            period_end = f["period_end"] or f"{f['fy']}-12-31"
            conn.execute("set local lock_timeout = '5s'")
            r = conn.execute(
                """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                       accounting_standard, consolidation, source_filing_id, source_page, method, mapping_version, confidence)
                   values (%s, 'shares_outstanding', %s, 'FY', %s, %s, 'N/A', 'ifrs', 'consolidated', %s, %s, 'pdf_table', %s, 0.7)
                   on conflict do nothing returning id""",
                (f["company_id"], f["fy"], period_end, n, f["id"], page, MAPPING_VERSION)).fetchone()
            conn.commit()
            stats["stored" if r else "exists"] += 1
    print(f"{len(todo)} annual reports without a share count: {dict(stats)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
