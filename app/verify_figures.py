"""Compare stored key figures with the text of the company's own annual report.

    python -m app.verify_figures --index DAX            # latest annual report of every member
    python -m app.verify_figures --slug siemens --json
    python -m app.verify_figures --index DAX --all-years

For revenue, net income, total assets and total equity the report's text is searched for lines that start with the
printed name of the figure (English or German) and carry numbers. Independent of the PDF table parser: it reads the
converted text only. Results: 'confirmed' (a line with that name prints the value), 'mismatch' (the statement page
prints the name with other numbers; the line is the evidence), 'no evidence' (no such line found: says nothing about
the value), 'no value' (nothing stored), 'restated' (the group statement of the year's own report prints another amount; the value is the prior-year figure
of a later report, which is named), 'later report' (from a later report; the own one is missing or not readable). Reads only; changes nothing.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from app.db import connect

OBJECTS = Path(__file__).resolve().parent.parent / "data" / "objects"
ITEMS = ("revenue", "net_income", "total_assets", "total_equity")
# strict names first; a name of the second list counts only when no line with a strict name stands on the page
LABELS: dict[str, tuple[str, str]] = {
    "revenue": (
        r"(?:total |group |consolidated |net )?(?:revenues?|sales)(?: from contracts with customers)?|total (?:net )?revenues?|"
        r"umsatzerlöse|umsatz|konzernumsatz|konzernumsatzerlöse|erlöse|insurance revenue|versicherungsumsatz|versicherungsumsätze|"
        r"umsatzerlöse gesamt|insurance revenue \(gross\)",
        r"gesamterträge|total income|rental income|revenue from property letting|"
        r"erlöse aus (?:vermietung|mieten und pachten|der immobilienbewirtschaftung|property management)[a-zäöü ]*|total operating income|gesamte erträge"),
    "net_income": (
        r"(?:consolidated |group )?(?:net )?(?:profit|income|result|earnings)(?:[ /]*\(?-?loss(?:es)?\)?)?(?: for the (?:period|year|financial year|fiscal year))?|"
        r"profit/loss|verlust/gewinn|(?:consolidated |group )?(?:profit|income|earnings|result)(?:[ /]*\(?loss\)?)? after (?:income )?tax(?:es)?|"
        r"profit or loss(?: for the (?:period|year))?|consolidated (?:profit|result)(?: for the (?:period|year))?|"
        r"(?:konzern)?(?:jahres|perioden)?(?:überschuss|ergebnis)(?:[ /]*\(?-?(?:konzern)?(?:jahres)?fehlbetrag\)?)?|konzern-?(?:jahres|perioden)?(?:überschuss|ergebnis)|"
        r"(?:konzern)?ergebnis nach (?:ertrag)?steuern|gewinn/verlust|gewinn(?: \(verlust\))? nach steuern|gewinn \(verlust\)|konzerngewinn|"
        r"(?:konzern)?ergebnis der periode", r""),
    "total_assets": (
        r"total assets|balance sheet total|summe (?:der )?aktiva|summe (?:der )?vermögenswerte|bilanzsumme|aktiva,? (?:gesamt|insgesamt)|"
        r"gesamtvermögen|vermögenswerte,? (?:gesamt|insgesamt)|summe vermögen|total equity and liabilities|total liabilities and equity|"
        r"summe (?:der )?passiva|total liabilities and shareholders.? equity|total shareholders.? equity and liabilities", r"assets|aktiva"),
    "total_equity": (
        r"total equity|summe (?:des )?eigenkapitals?|eigenkapital gesamt|eigenkapital,? (?:gesamt|insgesamt)|gesamtes eigenkapital|total group equity",
        r"total shareholders.? equity|shareholders.? equity|total stockholders.? equity|equity|eigenkapital|konzerneigenkapital|group equity"),
}
PAGE = re.compile(r"<!--\s*page\s+(\d+)\s*-->")
NUM = re.compile(r"(?<![\w.,])[(–−+-]{0,2}\s?(?:\d{1,3}(?:[.,'’]\d{3})+(?:[.,]\d{1,2})?|\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?|\d+[.,]\d{1,3}|\d+)\)?(?![\w%])")


def readings(tok: str) -> list[tuple[float, int]]:
    """Possible values of a printed number as (value, decimals): "1,234" is 1234 or 1.234, "55.0961" is 55.096 with a footnote 1. Pure."""
    neg = bool(re.match(r"\s*[(–−-]", tok))
    t = re.sub(r"[^\d.,]", "", tok)
    if not t:
        return []
    out = []
    if m := re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+)\d", t):
        out.append((float(re.sub(r"[.,]", "", m.group(1))), 0))
    m = re.fullmatch(r"(\d{1,3}(?:[.,]\d{3})+)(?:[.,](\d{1,2}))?", t)
    if m:
        whole = re.sub(r"[.,]", "", m.group(1))
        out.append((float(whole + ("." + m.group(2) if m.group(2) else "")), len(m.group(2) or "")))
    m = re.fullmatch(r"(\d+)[.,](\d{1,3})", t)
    if m:
        out.append((float(f"{m.group(1)}.{m.group(2)}"), len(m.group(2))))
    if re.fullmatch(r"\d+", t):
        out.append((float(t), 0))
    return [(-v if neg else v, d) for v, d in out]


def prints(tok: str, value: float) -> bool:
    """The printed number is the value at a scale of 1, thousand, million or billion, within its own rounding (the sign
    is not compared: losses are printed in brackets, with a minus or under a heading). Pure."""
    for v, dec in readings(tok):
        digits = str(abs(v)).replace(".", "").strip("0")
        if abs(v) < 1 or (len(digits) < 2 and abs(value) > 1e4):
            continue  # "3" or "20" prove nothing
        if any(abs(abs(v) * s - abs(value)) <= 0.51 * s * 10 ** -dec for s in (1, 1e3, 1e6, 1e9)):
            return True
    return False


def clean(line: str) -> str:
    s = re.sub(r"[|*_#]+", " ", line)
    s = re.sub(r"\s+", " ", s).strip()
    return re.sub(r"^(?:[=+–-]\s+|(?:[IVX]{1,4}|\d{1,2}|[A-Ha-h])[.)]\s+|\d{1,2}\s+(?=[A-Za-z]))", "", s)


def rows_for(text: str, pattern: str) -> list[tuple[str, list[str]]]:
    """(line, numbers) of lines that start with the label and go on with numbers; a wrapped label takes the next line."""
    if not pattern:
        return []
    rx = re.compile(rf"(?:{pattern})(?:\s*\((?=[^)]*[a-z€])[\w., €/-]{{1,30}}\))?[\s.:¹²³]*(?=$|[\d(–−+\-]|\[?[A-Z]?\d)", re.I)
    lines = [clean(x) for x in text.splitlines()]
    out = []
    for i, ln in enumerate(lines):
        m = rx.match(ln)
        if not m:
            continue
        rest = ln[m.end():]
        # a footnote digit between the name and the number, without blanks ("Summe Aktiva111.707 8.096", Rheinmetall 2023)
        if re.match(r"[a-zäöüß]\d\d", ln[m.end() - 1: m.end() + 2], re.I):
            rest = rest[1:] + " " + rest
        if not rest.strip() and i + 1 < len(lines) and re.match(r"^[\d(–−+-]", lines[i + 1]):
            rest = lines[i + 1]
            ln = ln + " " + rest
        nums: list[str] = []
        for n in NUM.findall(rest):
            # "835 808 586" is three columns or one number with spaces: both readings count
            nums += [n.strip()] + (n.split() if re.search(r"\d \d", n) else [])
        nums = [x for word in rest.split()[:8] for x in NUM.findall(word)] + nums  # each word on its own first
        if nums:
            out.append((ln[:160], nums))
    return out


def pages_of(text: str) -> list[tuple[int | None, str]]:
    parts = PAGE.split(text)
    out: list[tuple[int | None, str]] = [(None, parts[0])] if parts[0].strip() else []
    out += [(int(parts[i]), parts[i + 1]) for i in range(1, len(parts) - 1, 2)]
    return out


def statement_pages(pages: list[tuple[int | None, str]], item: str) -> list[tuple[int | None, str]]:
    """Pages that look like the statement of the item: balance sheet or income statement."""
    out = []
    for i, (no, t) in enumerate(pages):
        low = t.lower()
        if item in ("total_assets", "total_equity"):
            two = low + (pages[i + 1][1].lower() if i + 1 < len(pages) else "") + (pages[i - 1][1].lower() if i else "")
            if (re.search(r"balance sheet|financial position|bilanz", low)
                    and re.search(r"liabilities|schulden|verbindlichkeiten|passiva", two)
                    and re.search(r"inventories|vorräte|goodwill|firmenwert|receivables|forderungen|provisions|rückstellungen", two)
                    and (rows_for(t, LABELS[item][0]) or rows_for(t, LABELS[item][1]))):
                out.append((no, t))
        elif (re.search(r"income statement|statements? of (?:profit|income|comprehensive|operations)|gewinn- und verlust|gesamtergebnisrechnung|"
                        r"gesamterfolgsrechnung|erfolgsrechnung|profit or loss|profit and loss", low)
              and re.search(r"tax|steuer", low)
              and re.search(r"per share|je aktie|attributable|entfallend|zuzurechnen|zurechenbar", low)):
            out.append((no, t))
    return out


def group_pages(stm: list[tuple[int | None, str]], item: str) -> list[tuple[int | None, str]]:
    """The group's own statement among the pages that look like one: never the parent company's or a reconciliation, and the
    pages titled as the statement when there are any (tables of segments, subsidiaries and notes print the same names). Pure."""
    from app.financials_pdf.locate import _GROUP_WORD, title_line, wrong_page

    kinds = ("BS",) if item in ("total_assets", "total_equity") else ("IS", "CI")
    keep = [(no, t) for no, t in stm if not wrong_page(t) and not re.search(r"\bhgb\b|einzelabschluss", t[:500].lower())]
    titled = [(no, t) for no, t in keep if any(title_line(t, k) for k in kinds) and _GROUP_WORD.search(t[:700])
              and not re.search(r"notes to|anhang zum|segment", t[:250].lower())]
    return titled or keep


def titled(pages: list[tuple[int | None, str]], page: int | None, item: str) -> bool:
    """The page carries the title of the group's own statement. Pure."""
    from app.financials_pdf.locate import _GROUP_WORD, title_line

    t = dict(pages).get(page, "")
    kinds = ("BS",) if item in ("total_assets", "total_equity") else ("IS", "CI")
    return any(title_line(t, k) for k in kinds) and bool(_GROUP_WORD.search(t[:700])) and not re.search(r"notes to|anhang zum|segment", t[:250].lower())


def is_date_row(nums: list[str]) -> bool:
    """A column header ("Aktiva 31.12.2025 31.12.2024"), not a row of amounts. Pure."""
    return all(re.fullmatch(r"(?:\d{1,2}\.){0,2}(?:19|20)\d\d|\d{1,2}(?:\.\d{1,2}\.?)?|\d{1,2}\.\d{4}", n.strip("()[] ")) for n in nums)


def other_year(text: str, line: str, value: float, fy: int | None) -> bool:
    """The row prints the value in the prior year's column and another amount in the report's own. Only where the page's column
    header names both years, and the row has no other column than these two (and a note number). Pure."""
    from app.financials_pdf.textread import _tail, _SIGN, current_first

    first = current_first(text, fy) if fy else None
    # a footnote digit between the name and the first number belongs to neither ("Summe Aktiva111.707 8.096")
    line = re.sub(r"(?<=[a-zäöüß])\d(?=\d{1,3}(?:[.,]\d{3})+\b|\d{3}\b)", " ", line)
    tail = [t for t in _tail(_SIGN.sub("-", line))[1] if re.search(r"\d", t)]
    tail = tail[1:] if len(tail) == 3 and re.fullmatch(r"[\[(]?\d{1,2}[\])]?", tail[0]) else tail
    if first is None or len(tail) != 2:
        return False
    own, prior = tail if first else tail[::-1]
    return prints(prior, value) and not prints(own, value)


# any row of the own statement page whose name speaks of the item; stricter names decide elsewhere
LOOSE = {
    "revenue": (r"umsatz|revenue|\bsales\b|erlöse|income before risk result|operative erträge|operating income|income from operating business|versicherungstechnische erträge", r"cost|kosten|aufwend|other|sonstige|deferred|abgrenz"),
    "net_income": (r"profit|income|result|earnings|ergebnis|überschuss|fehlbetrag|verlust|\bloss", r"before|\bvor\b|operat|betrieb|^(?:income )?tax|taxes on|^(?:ertrag)?steuern|steuern vom|per share|je aktie|comprehensive|gesamterg|gross|brutto|interest|zins|finan(?!cial year)"),
    "total_assets": (r"total assets|bilanzsumme|aktiva|^vermögenswerte$|^assets$|summe .*vermögen|total equity and liabilities|passiva|eigenkapital und (?:schulden|verbindlichkeiten)", r"current|fristig|held for sale"),
    "total_equity": (r"equity|eigenkapital", r"liabilit|schulden|verbindlich|passiva|equity[- ]method|at[- ]equity|accounted|investment|beteilig|instrument|capital|rücklage|reserve"),
}


def segments(line: str) -> list[str]:
    """A line of two tables side by side, cut after each run of two or more numbers ("Other assets 6,552 3,456 Total equity 509,969
    552,032", Redcare). Pure."""
    out, row, run = [], [], 0
    for tok in line.split():
        number = bool(NUM.fullmatch(tok))
        if not number and run >= 2:
            out.append(" ".join(row))
            row = []
        row.append(tok)
        run = run + 1 if number else 0
    return [*out, " ".join(row)]


def own_page(pages: list[tuple[int | None, str]], item: str, value: float, fy: int | None, page: int | None, prior: bool = False) -> dict | None:
    """The page the figure says it was read from prints it: in a row whose name speaks of the item, or in a row without a name
    where the page's own sums show which row it is. The owners' part is not total equity where the page prints minorities,
    and the prior year's column never counts (with prior only that one: fy is then the report's own year). Pure."""
    from app.financials_pdf.locate import wrong_page
    from app.financials_pdf.textread import NCI, OWNERS, balance, current_first, extra_columns, header_lines, norm_label, page_lines

    texts = dict(pages)
    t = texts.get(page)
    if page is None or not t or wrong_page(t):
        return None
    yes, no = (re.compile(x, re.I) for x in LOOSE[item])
    minorities = bool(NCI.search(t.lower()))
    for raw in (x for line in t.splitlines() for x in segments(line)):
        ln = clean(raw)
        label = norm_label(re.split(r"\s[(–−-]{0,2}\d{1,3}[.,]\d", ln)[0])
        if not yes.search(label) or no.search(label):
            continue
        if item in ("total_equity", "net_income") and minorities and (OWNERS.search(label) or NCI.search(label)):
            continue
        nums = [x for w in ln.split() for x in NUM.findall(w)]
        if any(prints(n, value) and len(re.sub(r"\D", "", n).strip("0")) >= 3 for n in nums) and (prior or not other_year(t, ln, value, fy)):
            return {"result": "confirmed", "page": page, "line": ln[:160], "where": "own statement page"}
    if item == "total_assets":
        # one amount per line, the total under each side (Einhell)
        alone = [x for x in t.splitlines() if re.fullmatch(r"[\d.,]{5,}", clean(x)) and prints(clean(x), value)]
        if len(alone) >= 2 and re.search(r"aktiva|passiva|assets|liabilities", t.lower()):
            return {"result": "confirmed", "page": page, "line": clean(alone[0]), "where": "row without a name on both sides"}
    if item in ("total_assets", "total_equity"):
        # balance sheets that print totals without a name
        for group in ([page - 1, page], [page], [page, page + 1], [page - 1, page, page + 1]):
            ts = [texts[p] for p in group if texts.get(p)]
            if not ts:
                continue
            first = current_first(ts[0], fy) if fy else None
            if first is None and fy and header_lines(ts[0]):
                first = current_first(ts[0], fy, 18)
            if first is None:
                continue
            for skip in extra_columns(ts[0], fy):
                got = balance([x for i, p in enumerate(ts) for x in page_lines(p, i, skip, first)]).get(item)
                col = (got[0].prev if prior else got[0].cur) if got else None
                if col is not None and not got[0].left and any(abs(abs(col) * s - abs(value)) <= 0.51 * s * 10 ** -got[0].dec for s in (1, 1e3, 1e6, 1e9)):
                    return {"result": "confirmed", "page": page, "line": got[0].full or "(row without a name)", "where": got[1]}
    if item == "revenue" and fy:
        # a total of rows the statement prints, proven by its own sums (textread stores it with the same proof)
        from app.financials_pdf.textread import header_below, property_total, revenue

        first = current_first(t, fy)
        first = header_below(t, fy) if first is None else first
        if first is not None:
            lines = page_lines(t, page, 0, first)
            got = revenue(lines, True) or property_total(lines, "\n".join(f"<!-- page {n} -->\n{x}" for n, x in pages if n), fy)
            col = (got[0].prev if prior else got[0].cur) if got else None
            if col is not None and any(abs(col * s - value) <= 0.51 * s * 10 ** -got[0].dec for s in (1, 1e3, 1e6, 1e9)):
                return {"result": "confirmed", "page": page, "line": got[0].full, "where": got[1]}
    return None


def check(text: str, item: str, value: float | None, fy: int | None = None, page: int | None = None) -> dict:
    """Result for one figure: {"result", "page", "line", "others"}. fy: the report's own year, to tell its column; page: where
    the figure says it was read, looked at first (other tables of the report print the same names). Pure."""
    if value is None:
        return {"result": "no value"}
    pages = pages_of(re.sub(rf"(?<=\d){chr(0xFFFD)}(?=\d)", ".", text))  # unreadable thousands separator (Munich Re)
    from app.financials_pdf.textread import footnote_digits, spaced_rows, spaced_thousands
    pages = [(no, footnote_digits(t)) for no, t in pages]  # "5.0741" is 5.074 with footnote 1 (Porsche SE 2024)
    pages = [(no, spaced_rows(t, 1) if spaced_thousands(t) else t) for no, t in pages]  # "477 438 467 409 2,1" (Commerzbank)
    strict, weak = LABELS[item]
    wrong: list[tuple] = []
    from app.financials_pdf.locate import wrong_page
    for no, t in pages:
        if page is None or no != page or wrong_page(t):
            continue
        for ln, nums in rows_for(t, strict) + rows_for(t, weak):
            # the owners' part is not total equity when the page prints the total as well
            if not is_date_row(nums) and any(prints(n, value) for n in nums[:16]) and not other_year(t, ln, value, fy):
                first = rows_for(t, strict)
                if item == "total_equity" and first and not any(prints(n, value) for _l, ns in first for n in ns[:16]):
                    continue
                return {"result": "confirmed", "page": no, "line": ln}
    if hit := own_page(pages, item, value, fy, page):
        return hit
    for no, t in pages:  # its own page prints it as the year before: a five-year table elsewhere proves nothing
        if page is not None and no == page and not wrong_page(t):
            for ln, nums in rows_for(t, strict) + rows_for(t, weak):
                if not is_date_row(nums) and any(prints(n, value) for n in nums[:16]) and other_year(t, ln, value, fy):
                    return {"result": "mismatch", "page": no, "line": ln, "why": "the prior year's column", "titled": titled(pages, no, item)}
    for no, t in group_pages(statement_pages(pages, item), item):
        rows = [(ln, nums) for ln, nums in rows_for(t, strict) or rows_for(t, weak) if not is_date_row(nums)]
        for ln, nums in rows:
            if any(prints(n, value) for n in nums[:16]):
                if other_year(t, ln, value, fy):
                    return {"result": "mismatch", "page": no, "line": ln, "why": "the prior year's column"}
                return {"result": "confirmed", "page": no, "line": ln}
        wrong += [(no, ln) for ln, nums in rows if max((len(re.sub(r"\D", "", n)) for n in nums), default=0) >= 3]
    for no, t in pages:  # elsewhere in the report (key figures, notes): the strict name with the value
        for ln, nums in rows_for(t, strict):
            if any(prints(n, value) for n in nums[:16]):
                if wrong:
                    return {"result": "mismatch", "page": wrong[0][0], "line": wrong[0][1], "elsewhere": [no, ln], "others": wrong[:6],
                            "titled": titled(pages, wrong[0][0], item)}
                return {"result": "confirmed", "page": no, "line": ln, "where": "outside the statement"}
    if wrong:
        return {"result": "mismatch", "page": wrong[0][0], "line": wrong[0][1], "others": wrong[:6], "titled": titled(pages, wrong[0][0], item)}
    return {"result": "no evidence"}


REPORTS = """
select c.slug, c.name, f.id::text as filing_id, f.fiscal_year as fy, f.title, ft.storage_key
from filings f join companies c on c.id = f.company_id join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
join filing_texts ft on ft.filing_id = f.id and ft.is_current join sources s on s.id = f.source_id
where f.withdrawn_at is null and f.fiscal_year is not null and c.merged_into_id is null
  and (%(slug)s::text is null or c.slug = %(slug)s)
  and (%(index)s::text is null or c.id in (select m.company_id from index_members m where upper(m.index_code) = upper(%(index)s)))
order by c.slug, f.fiscal_year desc, (s.key = 'sec_edgar'), ft.char_count desc
"""


VALUE = """
select v.value::float8 as value, v.currency, v.method, v.source_filing_id::text as fid, v.source_page, f.title,
       (select max(o.fiscal_year) from financial_values o where o.source_filing_id = v.source_filing_id and o.company_id = v.company_id
          and o.fiscal_period = 'FY' and o.known_to is null and o.line_item_code in ('revenue', 'net_income', 'total_assets', 'total_equity'))::int as report_year,
       (select ft.storage_key from filing_texts ft where ft.filing_id = v.source_filing_id and ft.is_current limit 1) as text_key
from financial_values v join companies c on c.id = v.company_id join filings f on f.id = v.source_filing_id
where c.slug = %s and v.line_item_code = %s and v.fiscal_year = %s and v.fiscal_period = 'FY'
  and v.consolidation = 'consolidated' and v.known_to is null
"""


def read(key: str | None) -> str:
    try:
        return (OBJECTS / key).read_text(encoding="utf-8", errors="replace") if key else ""
    except OSError:
        return ""


def from_later(source: str, item: str, value: float, page: int | None, own: dict, report_year: int | None = None) -> dict | None:
    """A value that stands in the comparative column of a later report: 'restated' when the year's own report prints another
    amount, else 'later report' (the own report is missing or not readable). None when the later report does not print it. Pure."""
    got = check(source, item, value, None, page)
    if got["result"] != "confirmed":
        got = own_page(pages_of(re.sub(rf"(?<=\d){chr(0xFFFD)}(?=\d)", ".", source)), item, value, report_year, page, prior=True) or got
    if got["result"] != "confirmed":
        return None
    # restated: the group statement of the year's own report prints another amount, and not merely more digits of this one
    restated = own["result"] == "mismatch" and own.get("titled", False) and "why" not in own and not any(
        abs(abs(x) * s - abs(value)) <= 0.001 * abs(value) for n in NUM.findall(own["line"]) for x, _d in readings(n) for s in (1, 1e3, 1e6, 1e9))
    out = {**got, "result": "restated" if restated else "later report"}
    if restated:
        out["own_report_prints"] = [own["page"], own["line"]]
    return out


def verify(conn, index: str | None, slug: str | None, all_years: bool = False) -> list[dict]:
    out, seen, latest = [], set(), {}
    for r in conn.execute(REPORTS, {"index": index, "slug": slug}).fetchall():
        latest.setdefault(r["slug"], r["fy"])
        if (r["slug"], r["fy"]) in seen or (not all_years and r["fy"] != latest[r["slug"]]):
            continue
        seen.add((r["slug"], r["fy"]))
        text = read(r["storage_key"])
        for item in ITEMS:
            v = conn.execute(VALUE, (r["slug"], item, r["fy"])).fetchone()
            same_year = bool(v and v["fid"] != r["filing_id"] and v["report_year"] == r["fy"] and v["text_key"])
            # a year can have two reports (PDF and tagged file, German and English): the value is compared with the one it is from
            own_text = read(v["text_key"]) if same_year else text
            res = check(own_text, item, v["value"] if v else None, r["fy"], v["source_page"] if v and (same_year or v["fid"] == r["filing_id"]) else None)
            if same_year and res["result"] != "confirmed":
                other = check(text, item, v["value"], r["fy"])
                res = other if other["result"] == "confirmed" else res
            if v and res["result"] != "confirmed" and v["report_year"] and v["report_year"] > r["fy"] and v["text_key"]:
                res = from_later(read(v["text_key"]), item, v["value"], v["source_page"], res, v["report_year"]) or res
            out.append({"slug": r["slug"], "fy": r["fy"], "report": r["title"], "item": item,
                        "value": v["value"] if v else None, "method": v["method"] if v else None,
                        "own_report": bool(v and (v["fid"] == r["filing_id"] or same_year)), "value_page": v["source_page"] if v else None,
                        "value_report": v["title"] if v else None, "value_report_year": v["report_year"] if v else None, **res})
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.verify_figures")
    ap.add_argument("--index")
    ap.add_argument("--slug")
    ap.add_argument("--all-years", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    with connect() as conn:
        res = verify(conn, a.index, a.slug, a.all_years)
    if a.json:
        print(json.dumps(res, ensure_ascii=False))
        return 0
    counts: dict[str, int] = {}
    for r in res:
        counts[r["result"]] = counts.get(r["result"], 0) + 1
        if r["result"] != "confirmed":
            v = f"{r['value'] / 1e6:,.3f}m" if r["value"] is not None else "-"
            print(f"{r['slug']:34} {r['fy']} {r['item']:13} {r['result']:12} {v:>18} {r['method'] or '':10} p{r.get('page')} {r.get('line', '')}"
                  + (f" [from: {r['value_report']}]" if r["result"] in ("restated", "later report") else ""))
    print(f"{len({r['slug'] for r in res})} companies, {len(res)} figures: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
