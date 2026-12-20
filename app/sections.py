"""Table of contents of a filing: sections with title, level, page and character range, plus standard keys.

    .venv/bin/python -m app.sections [--limit N] [--company SLUG]    precompute for annual reports with text

Three detectors, in this order:
1. Chunk section paths (ESEF reports converted from XHTML carry a heading path per chunk).
2. SEC items (10-K and 20-F "Item 1A. Risk Factors" ...), matched only where the official item title follows,
   so cross references ("see Item 1A of this Form 10-K") are not taken for headings. When an item occurs more than
   once (table of contents, then the item itself), the occurrence with the longest following text wins.
3. Known report sections by keyword (German and English), for issuer PDFs and as a supplement:
   forecast report, risk report, remuneration report, auditor's report, segment reporting, related parties.

Standard keys: business, risk_factors, mdna, outlook, remuneration, auditor_report, segments, related_parties,
governance, controls, legal_proceedings, financial_statements, auditor_fees. A section's text is
text[char_start:char_end] of the current filing text (the same offsets the viewer and the search use).
"""
from __future__ import annotations

import re
import sys
import unicodedata
from bisect import bisect_right

from app.db import connect
from app.i18n import pick

STD_LABELS = {      # (English, German), resolved per request with app.i18n.pick
    "business": ("Business", "Geschäftstätigkeit"), "risk_factors": ("Risk factors", "Risikofaktoren"),
    "mdna": ("Management report / MD&A", "Lagebericht / MD&A"), "outlook": ("Outlook / forecast report", "Ausblick / Prognosebericht"),
    "remuneration": ("Remuneration", "Vergütung"), "auditor_report": ("Auditor's report", "Bestätigungsvermerk"),
    "segments": ("Segment reporting", "Segmentberichterstattung"), "related_parties": ("Related parties", "Nahestehende Personen"),
    "governance": ("Corporate governance", "Corporate Governance"), "controls": ("Controls and procedures", "Kontrollen und Verfahren"),
    "legal_proceedings": ("Legal proceedings", "Rechtsstreitigkeiten"), "financial_statements": ("Financial statements", "Abschluss"),
    "auditor_fees": ("Auditor fees", "Abschlussprüferhonorare"),
}

# official item titles: the start of the title must follow "Item <n>." for a match
ITEMS_10K = {
    "1": ("Business", "business"), "1A": ("Risk Factors", "risk_factors"), "1B": ("Unresolved Staff Comments", None),
    "1C": ("Cybersecurity", None), "2": ("Properties", None), "3": ("Legal Proceedings", "legal_proceedings"),
    "4": ("Mine Safety Disclosures", None), "5": ("Market for Registrant", None), "6": ("[Reserved]", None),
    "7": ("Management’s Discussion and Analysis", "mdna"), "7A": ("Quantitative and Qualitative Disclosures", None),
    "8": ("Financial Statements and Supplementary Data", "financial_statements"),
    "9": ("Changes in and Disagreements", None), "9A": ("Controls and Procedures", "controls"), "9B": ("Other Information", None),
    "9C": ("Disclosure Regarding Foreign Jurisdictions", None), "10": ("Directors, Executive Officers", "governance"),
    "11": ("Executive Compensation", "remuneration"), "12": ("Security Ownership", None),
    "13": ("Certain Relationships and Related Transactions", "related_parties"),
    "14": ("Principal Account", "auditor_fees"), "15": ("Exhibit", None), "16": ("Form 10-K Summary", None),
}
ITEMS_20F = {
    "1": ("Identity of Directors", None), "2": ("Offer Statistics", None), "3": ("Key Information", "risk_factors"),
    "4": ("Information on the Company", "business"), "4A": ("Unresolved Staff Comments", None),
    "5": ("Operating and Financial Review", "mdna"), "6": ("Directors, Senior Management", "remuneration"),
    "7": ("Major Shareholders and Related Party", "related_parties"), "8": ("Financial Information", None),
    "9": ("The Offer and Listing", None), "10": ("Additional Information", None),
    "11": ("Quantitative and Qualitative Disclosures", None), "12": ("Description of Securities", None),
    "13": ("Defaults, Dividend Arrearages", None), "14": ("Material Modifications", None), "15": ("Controls and Procedures", "controls"),
    "16": ("[Reserved]", None), "16A": ("Audit Committee Financial Expert", None), "16B": ("Code of Ethics", None),
    "16C": ("Principal Accountant Fees", "auditor_fees"), "16D": ("Exemptions from the Listing Standards", None),
    "16E": ("Purchases of Equity Securities", None), "16F": ("Change in Registrant", None), "16G": ("Corporate Governance", "governance"),
    "16H": ("Mine Safety Disclosure", None), "16I": ("Disclosure Regarding Foreign Jurisdictions", None),
    "16J": ("Insider Trading Policies", None), "16K": ("Cybersecurity", None),
    "17": ("Financial Statements", "financial_statements"), "18": ("Financial Statements", "financial_statements"),
    "19": ("Exhibits", None),
}
# full titles where the matching prefix above is shortened
DISPLAY = {
    "Market for Registrant": "Market for Registrant’s Common Equity and Related Stockholder Matters",
    "Management’s Discussion and Analysis": "Management’s Discussion and Analysis of Financial Condition and Results of Operations",
    "Quantitative and Qualitative Disclosures": "Quantitative and Qualitative Disclosures About Market Risk",
    "Changes in and Disagreements": "Changes in and Disagreements with Accountants on Accounting and Financial Disclosure",
    "Directors, Executive Officers": "Directors, Executive Officers and Corporate Governance",
    "Security Ownership": "Security Ownership of Certain Beneficial Owners and Management",
    "Certain Relationships and Related Transactions": "Certain Relationships and Related Transactions, and Director Independence",
    "Principal Account": "Principal Accountant Fees and Services", "Exhibit": "Exhibits and Financial Statement Schedules",
    "Identity of Directors": "Identity of Directors, Senior Management and Advisers", "Offer Statistics": "Offer Statistics and Expected Timetable",
    "Operating and Financial Review": "Operating and Financial Review and Prospects",
    "Directors, Senior Management": "Directors, Senior Management and Employees",
    "Major Shareholders and Related Party": "Major Shareholders and Related Party Transactions",
    "Description of Securities": "Description of Securities Other than Equity Securities",
    "Defaults, Dividend Arrearages": "Defaults, Dividend Arrearages and Delinquencies",
    "Material Modifications": "Material Modifications to the Rights of Security Holders and Use of Proceeds",
    "Principal Accountant Fees": "Principal Accountant Fees and Services",
    "Disclosure Regarding Foreign Jurisdictions": "Disclosure Regarding Foreign Jurisdictions that Prevent Inspections",
}
ITEM_RX = re.compile(r"(?<![a-z0-9])[Ii][Tt][Ee][Mm][\s\u00a0]*(\d{1,2}[A-Ka-k]?)[\s\u00a0]*[.:\-–—]?[\s\u00a0*]*")

# known report sections, German and English; matched at the start of a line (after numbering or bold markers)
KEYWORDS: list[tuple[str, str]] = [
    ("outlook", r"prognosebericht|prognose-?\s*,?\s*chancen-\s*und\s*risikobericht|ausblick|outlook|report on expected developments|forecast report|expected developments"),
    ("risk_factors", r"risiko-\s*und\s*chancenbericht|chancen-\s*und\s*risikobericht|risikobericht|risk and opportunity report|"
                     r"risks and opportunities|opportunity and risk report|risk report|risk factors|principal risks"),
    ("remuneration", r"vergütungsbericht|remuneration report|compensation report|executive compensation|directors'? remuneration report"),
    ("auditor_report", r"bestätigungsvermerk des unabhängigen abschlussprüfers|bestätigungsvermerk|independent auditor[’']?s report|"
                       r"report of independent registered public accounting firm|independent auditors[’']? report"),
    ("segments", r"segmentberichterstattung|segmentinformationen|segment reporting|segment information|operating segments"),
    ("related_parties", r"beziehungen zu nahestehenden unternehmen und personen|nahestehende unternehmen und personen|"
                        r"related part(?:y|ies)(?: transactions| disclosures)?"),
    ("governance", r"erklärung zur unternehmensführung|corporate governance (?:statement|report)|governance report"),
    ("mdna", r"zusammengefasster lagebericht|konzernlagebericht|lagebericht|wirtschaftsbericht|combined management report|"
             r"group management report|management report|strategic report|operating and financial review"),
]
KW_RX = [(k, re.compile(rf"^[\s>*#_|]*(?:[A-Z]?\d{{1,2}}(?:\.\d{{1,2}}){{0,3}}\.?\s*)?\**({p})\b[^\n]{{0,80}}$", re.I | re.M))
         for k, p in KEYWORDS]
TOC_LINE = re.compile(r"(\.{3,}|\s\d{1,3})\s*\**\s*$")  # a line ending in leaders or a page number: table of contents
PAGE_RX = re.compile(r"<!--\s*page\s+(\d+)\s*-->")
MAX_NODES = 400


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("’", "'").replace("‘", "'")
    return re.sub(r"[\s *_]+", " ", s).strip().lower()


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60] or "section"


def std_key_for_title(title: str) -> str | None:
    t = title.strip()
    for key, rx in KW_RX:
        if rx.match(t):
            return key
    return None


class Pages:
    """Page number for a character offset, from <!-- page N --> markers (PDF texts) or chunk page ranges."""

    def __init__(self, text: str, chunk_pages: list[tuple[int, int | None]] | None = None):
        self.pos: list[int] = []
        self.num: list[int] = []
        for m in PAGE_RX.finditer(text):
            self.pos.append(m.start())
            self.num.append(int(m.group(1)))
        if not self.pos and chunk_pages:
            for start, page in chunk_pages:
                if page is not None:
                    self.pos.append(start)
                    self.num.append(page)

    def at(self, offset: int) -> int | None:
        i = bisect_right(self.pos, offset) - 1
        return self.num[i] if i >= 0 else None


def _line_start(text: str, pos: int) -> int:
    return text.rfind("\n", 0, pos) + 1


def sec_items(text: str, form: str | None) -> list[dict]:
    """Item headings of a 10-K or 20-F. Pure function (tested)."""
    items = ITEMS_20F if form and form.upper().startswith("20-F") else ITEMS_10K
    cands: list[tuple[int, str]] = []
    for m in ITEM_RX.finditer(text):
        no = m.group(1).upper()
        if no not in items:
            continue
        line = text[_line_start(text, m.start()): m.start()]
        if line.lstrip().startswith("|"):
            continue  # a table row: the table of contents
        title, _ = items[no]
        after = _norm(text[m.end(): m.end() + len(title) + 20])
        if not after.startswith(_norm(title)[: min(18, len(title))]):
            continue  # a cross reference, not a heading
        cands.append((m.start(), no))
    if not cands:
        return []
    cands.sort()
    best: dict[str, tuple[int, int]] = {}  # item -> (start, span)
    for i, (pos, no) in enumerate(cands):
        nxt = cands[i + 1][0] if i + 1 < len(cands) else len(text)
        span = nxt - pos
        if no not in best or span > best[no][1]:
            best[no] = (pos, span)
    order = sorted(best.items(), key=lambda kv: kv[1][0])
    out = []
    for i, (no, (pos, _)) in enumerate(order):
        end = order[i + 1][1][0] if i + 1 < len(order) else len(text)
        title, std = items[no]
        out.append({"title": f"Item {no}. {DISPLAY.get(title, title)}",
                    "level": 1, "std_key": std, "char_start": pos, "char_end": end, "method": "sec_item"})
    return out


def keyword_sections(text: str) -> list[dict]:
    """Known report sections found by heading keywords. Pure function (tested)."""
    hits: list[tuple[int, str, str]] = []
    for key, rx in KW_RX:
        for m in rx.finditer(text):
            line = m.group(0)
            word = m.group(1)
            if ("|" in line or TOC_LINE.search(line) or len(line.strip()) > 110
                    or not (word[0].isupper() or word[0].isdigit())):
                continue  # table-of-contents line, running text, or a wrapped line that starts mid-sentence
            hits.append((m.start(), key, line.strip(" >*#_|\t")))
    if not hits:
        return []
    hits.sort()
    best: dict[str, tuple[int, int, str]] = {}
    for i, (pos, key, title) in enumerate(hits):
        nxt = next((p for p, k, _ in hits[i + 1:] if k != key), len(text))
        span = nxt - pos
        if span < 400:
            continue  # a heading followed by almost nothing is a running header or a reference
        if key not in best or span > best[key][1]:
            best[key] = (pos, span, title)
    order = sorted(best.items(), key=lambda kv: kv[1][0])
    out = []
    for i, (key, (pos, _, title)) in enumerate(order):
        end = order[i + 1][1][0] if i + 1 < len(order) else len(text)
        clean = re.sub(r"^[#\s]+", "", re.sub(r"\*+", "", title)).strip()
        clean = re.sub(r"^(\d+(?:\.\d+)*)(?=[A-Za-zÄÖÜ])", r"\1 ", clean)
        out.append({"title": clean[:120] or pick(STD_LABELS[key]), "level": 1, "std_key": key, "char_start": pos,
                    "char_end": end, "method": "keyword"})
    return out


def path_sections(chunks: list[dict]) -> list[dict]:
    """Sections from chunk heading paths (ESEF). chunks: ordinal order, with section_path, char_start, char_end."""
    nodes: dict[tuple, dict] = {}
    for ch in chunks:
        path = tuple(p.strip() for p in (ch["section_path"] or []) if p and p.strip())
        for lvl in range(1, min(len(path), 3) + 1):
            pre = path[:lvl]
            n = nodes.get(pre)
            if n is None:
                if len(nodes) >= MAX_NODES:
                    break
                nodes[pre] = {"title": re.sub(r"^(\d+(?:\.\d+)*)(?=[A-Za-zÄÖÜ])", r"\1 ", pre[-1])[:200], "level": lvl, "std_key": std_key_for_title(pre[-1]),
                              "char_start": ch["char_start"], "char_end": ch["char_end"], "method": "section_path"}
            else:
                n["char_end"] = max(n["char_end"], ch["char_end"])
    return sorted(nodes.values(), key=lambda n: (n["char_start"], n["level"]))


def build(text: str, form: str | None, chunks: list[dict]) -> list[dict]:
    """All sections of one filing text, with unique keys and pages. Pure function (tested)."""
    pages = Pages(text, [(c["char_start"], c.get("page_from")) for c in chunks])
    secs = path_sections(chunks) if any(c.get("section_path") for c in chunks) else []
    if form and form.upper().split("/")[0] in ("10-K", "20-F", "10-KT", "20-FT"):
        secs = sec_items(text, form) + [s for s in secs if s["level"] > 1]
    have = {s["std_key"] for s in secs if s["std_key"]}
    for s in keyword_sections(text):
        if s["std_key"] not in have:
            secs.append({**s, "level": 1 if not secs else 2})
    secs.sort(key=lambda s: (s["char_start"], s["level"]))
    seen: dict[str, int] = {}
    for i, s in enumerate(secs):
        k = s["std_key"] if s["std_key"] and s["std_key"] not in seen else slug(s["title"])
        if k in seen:
            seen[k] += 1
            k = f"{k}-{seen[k]}"
        else:
            seen[k] = 1
        s["key"] = k
        s["ordinal"] = i
        s["page_from"] = pages.at(s["char_start"])
        s["page_to"] = pages.at(max(s["char_start"], s["char_end"] - 1))
    return secs


# ───────────────────────── database ─────────────────────────

def _filing(conn, filing_id: str) -> dict | None:
    return conn.execute(
        """select f.id::text as id, f.title, f.source_form, f.company_id::text as company_id, c.name as company, c.slug,
                  ft.id::text as text_id, ft.storage_key, ft.char_count
           from filings f join companies c on c.id = f.company_id
           left join filing_texts ft on ft.filing_id = f.id and ft.is_current
           where f.id = %s""", (filing_id,)).fetchone()


def _chunks(conn, filing_id: str) -> list[dict]:
    return conn.execute(
        """select ordinal, char_start, char_end, page_from, section_path, content from filing_chunks
           where filing_id = %s order by ordinal""", (filing_id,)).fetchall()


def text_of(f: dict, chunks: list[dict]) -> tuple[str, bool]:
    """The current filing text; when the stored object is missing (a fixture or a pruned instance), the text is
    rebuilt from the chunks (offsets stay valid, gaps are blank). Returns (text, complete)."""
    from app.storage import read_text

    if f.get("storage_key"):
        try:
            return read_text(f["storage_key"]), True
        except FileNotFoundError:
            pass
    if not chunks:
        return "", False
    end = max(c["char_end"] for c in chunks)
    buf = [" "] * end
    for c in chunks:
        part = c["content"] or ""
        buf[c["char_start"]: c["char_start"] + len(part)] = list(part[: c["char_end"] - c["char_start"]])
    return "".join(buf), False


def sections_for(conn, filing_id: str, refresh: bool = False) -> tuple[dict | None, list[dict]]:
    """Stored sections of a filing; computed and stored on first use or when the current text changed."""
    f = _filing(conn, filing_id)
    if not f or not f["text_id"]:
        return f, []
    rows = conn.execute(
        """select key, ordinal, title, level, std_key, char_start, char_end, page_from, page_to, method, filing_text_id::text
           from filing_sections where filing_id = %s order by ordinal""", (filing_id,)).fetchall()
    if rows and not refresh and rows[0]["filing_text_id"] == f["text_id"]:
        return f, rows
    chunks = _chunks(conn, filing_id)
    text, complete = text_of(f, chunks)
    secs = build(text, f["source_form"], chunks) if text else []
    conn.execute("delete from filing_sections where filing_id = %s", (filing_id,))
    if complete:  # sections from a partial (chunk-rebuilt) text are returned but not stored
        conn.cursor().executemany(
            """insert into filing_sections (filing_id, filing_text_id, ordinal, key, title, level, std_key, char_start,
                                            char_end, page_from, page_to, method)
               values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [(filing_id, f["text_id"], s["ordinal"], s["key"], s["title"], s["level"], s["std_key"], s["char_start"],
              s["char_end"], s["page_from"], s["page_to"], s["method"]) for s in secs])
    conn.commit()
    return f, [{**s, "filing_text_id": f["text_id"]} for s in secs]


def main() -> None:
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 200
    slug_arg = sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None
    with connect() as conn:
        rows = conn.execute(
            """select f.id::text as id from filings f join filing_types t on t.id = f.filing_type_id
               join filing_texts ft on ft.filing_id = f.id and ft.is_current join companies c on c.id = f.company_id
               where t.code = 'AR' and (%(slug)s::text is null or c.slug = %(slug)s)
                 and not exists (select 1 from filing_sections s where s.filing_id = f.id and s.filing_text_id = ft.id)
               order by f.released_at desc limit %(limit)s""", {"slug": slug_arg, "limit": limit}).fetchall()
        n = 0
        for r in rows:
            _, secs = sections_for(conn, r["id"])
            n += bool(secs)
        print(f"sections computed for {n} of {len(rows)} annual reports")


if __name__ == "__main__":
    main()
