"""Second look at the rows of a printed statement that app.financials_pdf.mapping did not name.

The whole statement is read at once, because many lines only get their meaning from where they stand: "Finanzielle Verbindlichkeiten"
is printed twice, once above the long-term total and once above the short-term one. Pure; no PDF and no database here.

Safety: a code that the first reading found is never given again. Cash flow totals must fit each other, parts must be smaller than their
total, and outflows must not be proceeds. What fits no rule stays without a code."""
from __future__ import annotations

import re

LEAD = re.compile(r"^(?:[+\-–−=>*±/]+\s*)+|^(?:\(?\d{1,2}[.)]|[ivx]{1,4}\.|[a-h][.)])\s+", re.I)
# a reference to a note at the end: "5.", "(17)", "17. / 32.", "iii.4.", "e.9", "a.3.21", "d"
TAIL = re.compile(r"\s*(?:\\[^\\]*\\|\(\s*[\d., /]+\)|\(?[a-h]\.?\d+(?:\.\d+)*\.?\)?|[ivx]{1,4}\.\s?\d+\.?|\d+(?:[.,]\d+)*\.?|/|\*+|[^\x00-\xff]+)\s*$", re.I)


def clean(label: str) -> str:
    s = re.sub(r"\s+", " ", (label or "").lower().replace("\xad", "").replace("’", "'")).strip()
    for _ in range(6):
        t = TAIL.sub("", LEAD.sub("", s)).strip(" .:,;")
        if t == s or len(t) < 4:
            break
        s = t
    return re.sub(r"\s[b-h]$", "", s)


CF: list[tuple[str, str]] = [
    ("operating_cash_flow", r"(?:netto-?)?(?:cash ?-?flow|kapitalfluss|mittelzufluss|mittelab-?/-?zufluss|mittelzu-?/-?abfluss|mittelzufluss/(?:-)?mittelabfluss|mittelzufluss/-abfluss|mittelveränderung|nettozahlungsmittelzufluss|zahlungsmittelzufluss|"
                            r"cash inflow ?/? ?(?:\(?)?outflow\)?|net cash|cash flows?|cash inflows?) (?:aus|from|provided by|generated from)(?: der| the)? ?(?:laufenden?r?|operativen?r?|betrieblichen?r?|operating|gewöhnlichen) (?:geschäfts)?(?:tätigkeit|activities|geschäft|business)(?:,? gesamt| total| \(a\))?"),
    ("operating_cash_flow", r"aus (?:laufender geschäftstätigkeit|betrieblicher tätigkeit|operativer tätigkeit) (?:erwirtschaftete|erzielte) (?:netto)?zahlungsmittel"),
    ("investing_cash_flow", r"(?:netto-?)?(?:cash ?-?flow|kapitalfluss|mittelabfluss|mittelzu-?/-?abfluss|mittelab-?/-?zufluss|mittelveränderung|cash flows?|net cash|cash outflow) (?:aus|für|from|used in)(?: der| die)? (?:investitionstätigkeit|investiver tätigkeit|investing activities)"),
    ("financing_cash_flow", r"(?:netto-?)?(?:cash ?-?flow|kapitalfluss|mittelabfluss|mittelzu-?/-?abfluss|mittelab-?/-?zufluss|mittelveränderung|cash flows?|net cash) (?:aus|für|from|used in)(?: der| die)? (?:finanzierungstätigkeit|financing activities)"),
    ("cf_depreciation_amortisation", r"(?!.*(?:finanz|financial|vermietfahr|fair value|anteile))(?:planmäßige )?(?:abschreibungen|depreciation|amorti[sz]ation)\b.*(?:vermögenswerte|anlagevermögen|sachanlage|immateriell|assets|property|zuschreibung|wertminderung|wertaufholung|impairment|reversal)\w*.*"),
    ("cf_depreciation_amortisation", r"(?:planmäßige )?abschreibungen|depreciation(?:,| and|/)? ?amorti[sz]ation|abschreibungen ?/ ?zuschreibungen"),
    ("capex", r"(?:auszahlungen|ausgaben|cash payments|payments|cash paid|investitionen|investments?|erwerb|purchases?|acquisition|additions)\b(?!.*(?:erlös|proceeds|einzahl|desinvest|verkauf|abgang|disposal|tochter|subsidiar|finanz|financial|wertpapier)).{0,40}?(?:sachanlage\w*|property,? plant,? and equipment|property and equipment|anlagevermögen)(?:.{0,60})"),
    ("capex_intangibles", r"(?:auszahlungen|ausgaben|cash payments|payments|cash paid|investitionen|investments?|erwerb|purchases?|acquisition|additions)\b(?!.*(?:erlös|proceeds|einzahl|desinvest|verkauf|abgang|disposal|tochter|subsidiar|finanz|financial|wertpapier|sachanlag|property)).{0,40}?(?:immateriell\w* (?:vermögenswerte\w*|anlagevermögen|anlagewerte)|intangible assets?)(?:.{0,40})"),
    ("lease_payments", r"(?!.*(?:erhalten|received|zins|interest))(?:(?:auszahlungen|zahlungen) (?:für|aus) (?:die )?tilgung|tilgung|auszahlungen|rückzahlung|repayments?|payments?).{0,40}(?:leasing|lease)\w*.{0,40}"),
    ("dividends_paid", r"(?!.*(?:erhalten|received|nicht beherrsch|non-controlling|minderheit|associates|equity))(?:gezahlte dividenden?|dividenden?zahlung\w*|auszahlungen? (?:von|für) dividenden?|dividenden?|dividends?(?: paid| payments?)?|ausschüttung\w*)(?: \(–\))?(?: an (?:die )?(?:aktionäre?|gesellschafter|kommanditaktionäre|anteilseigner)\b.*)?(?: to (?:the )?(?:shareholders|owners).*)?"),
    ("interest_paid", r"gezahlte zinsen|interest paid|zinszahlungen|auszahlungen für zinsen"),
    ("income_taxes_paid", r"gezahlte (?:ertrag)?steuern|steuerzahlungen|income tax(?:es)? paid"),
]
IS: list[tuple[str, str]] = [
    ("raw_materials_used", r"materialaufwand(?: und aufwand für bezogene leistungen)?|materialaufwendungen(?:/aufwendungen für bezogene leistungen)?|cost of materials|material (?:costs|expenses?)|expenses for materials and supplies and for goods purchased"),
    ("employee_benefits_expense", r"personalaufwand|personalaufwendungen|staff costs|personnel (?:expenses?|costs)|employee benefits? expenses?"),
    ("gross_profit", r"bruttoergebnis|bruttogewinn|rohertrag|rohergebnis vom umsatz|gross profit on sales|gross margin on sales|bruttomarge"),
    ("depreciation_amortisation", r"(?!.*(?:ebitda|vor |before |davon|thereof|finanz|financial|vermietfahr))(?:planmäßige )?(?:abschreibungen|depreciation)(?:,| and|/|\b).{0,110}"),
    ("profit_before_tax", r"(?:konzern)?ergebnis vor (?:ertrag)?steuern(?: \(ebt\))?|earnings before (?:income )?tax(?:es)?(?: \(ebt\))?|(?:result|income|profit)(?: \(loss\))? before (?:income )?tax(?:es)?|(?:earnings|profit|income) before tax(?:es)? from continu(?:ing|ed) operations|"
                          r"konzernergebnis vor (?:ertrag)?steuern aus fortgeführten (?:aktivitäten|geschäftsbereichen)|ergebnis vor ertragsteuern aus fortgeführten (?:aktivitäten|geschäftsbereichen)|net income(?: \(loss\))? before taxes|ebt"),
    ("income_tax", r"ertragsteueraufwand|ertragsteuern?|income tax(?:es)?(?: \(?expenses?\)?)?(?: benefits)?|steuern vom einkommen und vom ertrag|steueraufwand|tax expenses?"),
    ("operating_income", r"(?:betriebs|operatives |betriebliches )ergebnis(?: \(ebit\))?|ebit|operating (?:profit|result|income)(?: \(ebit\))?"),
]
ASSETS: list[tuple[str, str]] = [
    ("intangible_assets", r"(?:sonstige |übrige |andere |other )?(?:immaterielle vermögenswerte|intangible assets)(?: \(ohne .{3,40}\))?"),
    ("intangibles_and_goodwill", r"intangible assets (?:and|&) goodwill|goodwill (?:and|&) (?:other )?intangible assets|geschäfts- oder firmenwerte? und (?:sonstige )?immaterielle vermögenswerte"),
    ("goodwill", r"goodwill|geschäfts- (?:oder|und) firmenwerte?|firmenwerte?"),
    ("right_of_use_assets", r"nutzungsrechte?(?: (?:aus|an|als) leas\w+| leasing| aus leasing / miete)?|leasingnutzungsrechte|right-of-use assets(?: (?:from|under) leases)?|rights of use|vermögenswerte aus nutzungsrechten"),
    ("ppe", r"sachanlagen?(?:vermögen)?|property,? plant,? and equipment"),
    ("inventories", r"vorräte|inventories|vorratsvermögen"),
    ("trade_receivables", r"trade (?:accounts )?receivables?|accounts receivable|forderungen aus lieferungen und leistungen(?: und sonstige forderungen)?"),
    ("cash", r"liquide mittel|flüssige mittel|zahlungsmittel(?: und (?:zahlungsmittel)?-? ?äquivalente)?|zahlungsmittel und zahlungsmitteläquivalente|cash and cash equivalents|cash on hand and cash on demand"),
]
DEBT = r"(?:finanzielle verbindlichkeiten|finanzverbindlichkeiten|finanzschulden|finanzierungsverbindlichkeiten|financial (?:liabilities|debt)|borrowings|interest-bearing (?:loans|liabilities|debt|borrowings)(?: and borrowings)?|verzinsliche (?:darlehen|verbindlichkeiten|finanzverbindlichkeiten)|" \
       r"bankverbindlichkeiten|bankdarlehen|darlehen|verbindlichkeiten gegenüber (?:kreditinstituten|banken)|(?:liabilities|amounts owed|loans) (?:due )?(?:to|from) banks|bank (?:loans|borrowings|liabilities)|anleihen?|bonds?|schuldscheindarlehen|promissory notes?|wandelanleihen?|convertible bonds?|loans(?: and borrowings)?)"
LEASE = r"(?:leasing-?verbindlichkeiten|verbindlichkeiten aus (?:miet- und )?leasingverhältnissen|lease liabilities|finanz(?:schulden|verbindlichkeiten) aus leasing\w*|leasingverpflichtungen)"
TERM = r"(?:lang-? ?fristige|kurz-? ?fristige|non-current|current|long-term|short-term)"
PENSION = r"(?:rückstellungen? für )?(?:pensionen|pensionsrückstellungen|pensionsverpflichtungen)(?: und (?:ähnliche|andere)[a-zäöü -]*)?|(?:provisions? for )?pensions?(?: provisions?)?(?: and (?:similar|other)[a-z -]*)?|pension provisions?(?: and similar obligations)?|pension liabilities"
CODES = {c for c, _ in (*CF, *IS, *ASSETS)} | {"noncurrent_borrowings", "current_borrowings", "noncurrent_lease_liabilities", "current_lease_liabilities", "pension_liabilities", "trade_payables", "equity_parent"}
LONG = re.compile(r"lang-? ?fristig|non-? ?current|long-term", re.I)
SHORT = re.compile(r"kurz-? ?fristig|(?<!non-)(?<!non )\bcurrent\b|short-term", re.I)
CASH_ROW = re.compile(r"zahlungsmittel|finanzmittel|liquide|flüssige|veränderung des (?:bestands|finanz)|zahlungswirksam|^veränderung$|cash|change in|net (?:increase|decrease)", re.I)
FX_ROW = re.compile(r"wechselkurs|währung|exchange|currency|konsolidierungskreis|bewertungsbedingt|scope of consolidation", re.I)
RIVAL = re.compile(r"^(?!.*(?:ebitda|vor |before |davon|thereof|finanz|financial|gewinn|verlust|income from)).*(?:abschreib|depreciation|amorti[sz]ation)", re.I)
LIAB = re.compile(r"schulden|fremdkapital|verbindlichkeiten|liabilities|debt", re.I)


def _full(pattern: str, s: str) -> bool:
    return re.fullmatch(pattern, s) is not None


def _num(vals: list) -> list[float | None]:
    return [None if v is None else float(v) for v in vals]


def _close(a: float, b: float, tol: float = 0.005) -> bool:
    return abs(a - b) <= max(2.0, tol * max(abs(a), abs(b)))


def _term(label: str, section: str) -> str | None:
    for s in (label, section or ""):
        lo, sh = LONG.search(s), SHORT.search(s)
        if lo and not sh:
            return "long"
        if sh and not lo:
            return "short"
    return None


def _subtotals(rows: list[dict], start: int) -> dict[int, str]:
    """Row index -> 'long' | 'short' for the liabilities, from subtotals that are proven to be the sum of the rows above them."""
    out: dict[int, str] = {}
    begin = start
    for i in range(start, len(rows)):
        v = _num(rows[i]["values"])
        lab = clean(rows[i]["label"])
        t = _term(lab, "")
        if not v or v[0] is None or not t or not re.match(rf"(?:summe |total |gesamt(?:e|summe)? )?(?:der )?{TERM}[rns]? (?:schulden|fremdkapital|verbindlichkeiten|liabilities)", lab):
            continue
        for a in range(i - 1, begin - 1, -1):
            part = [x for x in ((_num(rows[j]["values"]) or [None])[0] for j in range(a, i)) if x is not None]
            if len(part) >= 2 and _close(sum(part), v[0]):
                out.update({j: t for j in range(a, i)})
                begin = i + 1
                break
    return out


def note_column_rows(rows: list[list]) -> set[int]:
    """Indexes of rows whose last "value" is the number of a note in brackets: "(9)" was read as minus nine and pushed the real figures
    one column on, so the row shows last year's figure as this year's. Told by many such rows in one statement, not by one. Pure."""
    hit = {i for i, v in enumerate(rows) if len(v) >= 2 and v[-1] is not None and v[0] is not None and float(v[-1]).is_integer() and -99 <= v[-1] <= -1 and abs(v[0]) >= 100}
    full = sum(1 for v in rows if len(v) >= 2 and v[-1] is not None and v[0] is not None)
    return hit if len(hit) >= 6 and len(hit) >= 0.4 * full else set()


def classify(statement: str, rows: list[dict], found: set[str]) -> dict[int, str]:
    """rows: [{label, section, values: [newest year, ...], code}] in print order -> {row index: code}. A borrowing code may be given to
    several rows (bank loans and bonds): the caller adds them up."""
    out: dict[int, str] = {}
    taken = set(found)

    def give(i: int, code: str, many: bool = False) -> None:
        if code not in taken or many:
            out[i] = code
            taken.add(code)

    def first(r: dict) -> float | None:
        return (_num(r["values"]) or [None])[0]

    if statement in ("IS", "CF"):
        for i, r in enumerate(rows):
            if r.get("code") or first(r) is None:
                continue
            lab = clean(r["label"])
            code = next((c for c, p in (IS if statement == "IS" else CF) if c not in taken and _full(p, lab)), None)
            if code and _sane(code, r, rows):
                give(i, code)
        # depreciation in several rows: the first is the total only when it is the sum of the rest, or when the rest are its parts "a) b) c)"
        for code in ("depreciation_amortisation", "cf_depreciation_amortisation"):
            idx = [i for i, r in enumerate(rows) if first(r) is not None and not r.get("code") and RIVAL.search(clean(r["label"]))]
            k = next((i for i, c in out.items() if c == code), None)
            rest = [i for i in idx if i != k and not re.match(r"\s*[a-e]\)", rows[i]["label"])]
            if k is not None and rest and not _close(first(rows[k]), sum(first(rows[i]) for i in rest)):
                del out[k]
        if statement == "CF":
            _check_totals(rows, out)
        return out
    if statement != "BS":
        return out
    side = next((i for i, r in enumerate(rows) if r.get("code") == "total_assets"), None)
    for i, r in enumerate(rows if side is None else rows[:side]):
        v = first(r)
        if r.get("code") or v is None or v < 0:
            continue
        lab = clean(r["label"])
        code = next((c for c, p in ASSETS if c not in taken and _full(p, lab)), None)
        if code == "trade_receivables" and not _only(rows, i, lab):
            continue
        if code:
            give(i, code)
    start = side + 1 if side is not None else 0
    pos = _subtotals(rows, start)
    for i in range(start, len(rows)):
        r, v = rows[i], first(rows[i])
        if r.get("code") or v is None or v < 0:
            continue
        lab = clean(r["label"])
        if re.search(r"\b(?:davon|thereof)\b", lab):
            continue
        bare = re.sub(rf"^{TERM} ", "", lab)
        term = _term(lab, "") or pos.get(i) or _term("", r.get("section") or "")
        if _full(LEASE, bare) and term:
            give(i, "noncurrent_lease_liabilities" if term == "long" else "current_lease_liabilities")
        elif _full(DEBT, bare) and term:
            code = "noncurrent_borrowings" if term == "long" else "current_borrowings"
            if code not in found:
                give(i, code, many=True)
        elif _full(PENSION, bare) and term != "short":
            give(i, "pension_liabilities")
        elif _full(r"trade (?:accounts )?payables?|accounts payable|verbindlichkeiten aus lieferungen und leistungen(?: und sonstige verbindlichkeiten)?", bare) and term != "long" and _only(rows, i, lab):
            give(i, "trade_payables")
        elif _full(r"eigenkapital der (?:eigentümer|anteilseigner|aktionäre)(?: des mutterunternehmens)?|auf die (?:eigentümer|anteilseigner|aktionäre)(?: des mutterunternehmens)? entfallendes eigenkapital|eigenkapital ohne anteile nicht beherrschender gesellschafter|"
                   r"aktionär\w*(?:/ ?aktionären)? der .{2,40} zuzurechnendes eigenkapital|den (?:anteilsinhabern|anteilseignern|aktionären|gesellschaftern)(?: des mutterunternehmens)? zurechenbares eigenkapital", lab):
            give(i, "equity_parent")
    # a total and its parts printed together would be counted twice: when one row is the sum of the others, only the others count
    for code in ("noncurrent_borrowings", "current_borrowings"):
        idx = [i for i, c in out.items() if c == code]
        for i in idx:
            if len(idx) > 2 and _close(first(rows[i]), sum(first(rows[j]) for j in idx if j != i)):
                del out[i]
                break
    return out


def _only(rows: list[dict], i: int, lab: str) -> bool:
    """A trade line printed twice (long-term and short-term): only the one that says it is short-term."""
    same = [j for j, r in enumerate(rows) if clean(r["label"]) == lab and r["values"] and r["values"][0] is not None]
    return len(same) < 2 or _term(lab, rows[i].get("section") or "") == "short"


def _sane(code: str, r: dict, rows: list[dict]) -> bool:
    v = _num(r["values"])[0]

    def val(c: str) -> float | None:
        return next((_num(x["values"])[0] for x in rows if x.get("code") == c and x["values"] and x["values"][0] is not None), None)
    rev = val("revenue")
    if code in ("gross_profit", "raw_materials_used", "employee_benefits_expense", "depreciation_amortisation") and rev and abs(v) > abs(rev):
        return False
    if code == "gross_profit" and rev and val("cost_of_sales") is not None and not _close(rev - abs(val("cost_of_sales")), v, 0.02):
        return False
    if code in ("capex", "capex_intangibles", "lease_payments", "dividends_paid") and v > 0 and not re.match(r"auszahl|ausgaben|gezahlte|payments|cash pa|erwerb|purchase|tilgung|repay|investitionen in|investments? in", clean(r["label"])):
        return False
    return not (code == "cf_depreciation_amortisation" and v < 0)


def _check_totals(rows: list[dict], out: dict[int, str]) -> None:
    """A newly named cash flow total must fit: operating + investing + financing = a change of cash that the statement prints."""
    def val(code: str) -> float | None:
        i = next((i for i, c in out.items() if c == code), None)
        if i is not None:
            return _num(rows[i]["values"])[0]
        return next((_num(r["values"])[0] for r in rows if r.get("code") == code and r["values"] and r["values"][0] is not None), None)
    new = [i for i, c in out.items() if c in ("operating_cash_flow", "investing_cash_flow", "financing_cash_flow")]
    o, n, f = (val(c) for c in ("operating_cash_flow", "investing_cash_flow", "financing_cash_flow"))
    if not new or None in (o, n, f):
        return
    cash = [_num(r["values"])[0] for r in rows if r["values"] and r["values"][0] is not None and CASH_ROW.search(clean(r["label"]))]
    fx = [0.0] + [_num(r["values"])[0] for r in rows if r["values"] and r["values"][0] is not None and FX_ROW.search(clean(r["label"]))]
    slack = max(3.0, 0.02 * abs(o))
    sums = [o + n + f + x for x in fx]
    ok = any(abs(x - t) <= slack for x in cash for t in sums) or any(abs(a - b - t) <= slack for a in cash for b in cash if a is not b for t in sums)
    if not ok:
        for i in new:
            del out[i]
