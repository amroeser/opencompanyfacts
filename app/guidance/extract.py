"""Rule-based extraction of company guidance from report text (English and German).

Pure functions, no database: `extract(text, report_fiscal_year, source_kind)` returns one dict per guided metric.

Steps
  1. `outlook_regions` finds the forecast section ("Report on expected developments", "Outlook", "Prognosebericht",
     "Ausblick" ...) and skips the table of contents. Earnings releases without such a heading are read in full.
  2. `sentences` splits the region into sentences and keeps their character offsets in the original text, so every
     statement links back to its passage in the viewer.
  3. `parse_sentence` keeps forward-looking sentences (expect, anticipate, erwarten, prognostizieren ...) that name a
     company metric, drops retrospective ones ("had forecast", "wurde erreicht"), and reads per metric: range, point,
     direction or qualitative; unit, currency and scale; basis (reported, organic, comparable, constant currency);
     target fiscal year; scope (group or a named segment).

Nothing is guessed: a field the sentence does not state stays None, and the sentence itself is kept (<= 300 characters)
as the citation.
"""
from __future__ import annotations

import re

EXTRACTOR_VERSION = "guidance-rules-1.0"
MAX_SENTENCE = 300
REGION_MAX = 40_000

# ── outlook section ───────────────────────────────────────────────────────────────────────────────────────────────
HEAD_START = re.compile(
    r"(?i)^[\s#*_|]*(?:(?:[A-Z]\.?)?\d+(?:\.\d+)*\.?\s+)?"
    r"(report on expected developments?|expected (?:business )?developments?|expected business performance|outlook|forecast report|forecast|guidance"
    r"|prognosebericht|prognose|ausblick|erwartete entwicklung|voraussichtliche entwicklung)\b")
HEAD_END = re.compile(
    r"(?i)^[\s#*_|]*(?:(?:[A-Z]\.?)?\d+(?:\.\d+)*\.?\s+)?"
    r"(risk|risks|opportunit|risiko|risiken|chancen|internal control|internes kontroll|takeover|übernahme"
    r"|corporate governance|non-financial|nichtfinanziell|remuneration|vergütung|consolidated financial statements"
    r"|konzernabschluss|responsibility statement|versicherung der gesetzlichen|disclosures pursuant|angaben nach)")
PAGE = re.compile(r"<!-- page (\d+) -->")
# earnings releases: "Fourth Quarter Fiscal 2027 Outlook", "**Full-Year 2026 Guidance**"
HEAD_ANY = re.compile(r"(?i)\b(outlook|guidance|forecast)\b")


def _is_heading(line: str) -> bool:
    s = line.strip()
    first = s.lstrip("#*_| ")[:1]
    return (0 < len(s) <= 90 and not s.endswith((".", ",", ";", ":")) and len(s.split()) <= 12
            and (first.isupper() or first.isdigit()))


def _prose_follows(text: str, pos: int) -> bool:
    """A table-of-contents line is followed by more short heading-like lines; a real heading by sentences."""
    lines = [ln for ln in text[pos:pos + 2500].splitlines() if ln.strip() and not PAGE.search(ln)][:8]
    if sum(1 for ln in lines[:6] if len(ln.strip()) < 40) >= 4:
        return False  # a list of short entries right below: table of contents
    window = text[pos:pos + 1500]
    ends = len(re.findall(r"[a-zäöüß0-9%)][.!?]\s+[A-ZÄÖÜ]", window))
    if ends >= 3:
        return True
    short = sum(1 for ln in lines if len(ln.strip()) < 60)
    return short < 6 and ends >= 2


def outlook_regions(text: str, anywhere: bool = False) -> list[tuple[int, int]]:
    regions: list[tuple[int, int]] = []
    pos = 0
    for line in text.splitlines(keepends=True):
        start = pos
        pos += len(line)
        if not _is_heading(line) or not (HEAD_START.match(line) or (anywhere and HEAD_ANY.search(line))):
            continue
        if line.count("|") >= 2 and not anywhere:
            continue  # running page header ("Prognosebericht | Chancen- und Risikobericht | ...")
        if not _prose_follows(text, pos):
            continue
        end = min(len(text), start + REGION_MAX)
        p2 = pos
        for nxt in text[pos:end].splitlines(keepends=True):
            if p2 - pos > 150 and _is_heading(nxt) and HEAD_END.match(nxt):
                end = p2
                break
            p2 += len(nxt)
        regions.append((start, end))
    regions.sort()
    merged: list[tuple[int, int]] = []
    for s, e in regions:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(e, merged[-1][1]))
        else:
            merged.append((s, e))
    return merged


def page_at(text: str, offset: int) -> int | None:
    page = None
    for m in PAGE.finditer(text, 0, offset):
        page = int(m.group(1))
    return page


# ── sentences ─────────────────────────────────────────────────────────────────────────────────────────────────────
ABBREV = re.compile(r"(?i)(?:\b(?:ca|approx|mio|mrd|bn|no|nr|vs|bzw|ggf|inkl|etc|e\.g|i\.e|z\.b|u\.a|d\.h|s|p|ff|jan|feb|mar"
                    r"|apr|jun|jul|aug|sep|sept|oct|okt|nov|dec|dez|inc|corp|co|ltd|st|dr|mr|ms)\.)$")


BULLETS = "\u2022\u25aa\u25cf\u203a\u25ba\u25a0"  # bullet, small square, circle, single angle quote, pointer, square (PDF bullet lists)


def sentences(text: str, start: int = 0, end: int | None = None) -> list[tuple[int, str]]:
    """(offset, sentence) pairs. Line breaks inside a paragraph are joined; headings, blank lines and page markers
    end a block; blocks are split at sentence punctuation (abbreviations such as "Mio." or "ca." do not split)."""
    end = len(text) if end is None else end
    out: list[tuple[int, str]] = []
    blocks: list[tuple[int, str]] = []
    cur_start, cur = None, []
    pos = start
    for line in text[start:end].splitlines(keepends=True):
        lpos = pos
        pos += len(line)
        s = line.rstrip("\n")
        brk = not s.strip() or PAGE.search(s)
        if brk:
            if cur:
                blocks.append((cur_start, " ".join(cur)))
            cur_start, cur = None, []
            continue
        if cur_start is None:
            cur_start = lpos
        cur.append(s)
        if _is_heading(s) and len(s.split()) <= 6 and not re.search(r"\d%|\d\s*%", s):
            blocks.append((cur_start, " ".join(cur)))
            cur_start, cur = None, []
    if cur:
        blocks.append((cur_start, " ".join(cur)))
    for bstart, block in blocks:
        i, last = 0, 0
        while i < len(block):
            ch = block[i]
            if ch in BULLETS and i > last:
                sent = block[last:i].strip()
                if sent:
                    out.append((bstart + last + (len(block[last:i]) - len(block[last:i].lstrip())), sent))
                last = i + 1
            elif ch in ".!?" and (i + 1 == len(block) or block[i + 1] == " "):
                head = block[last:i + 1]
                nxt = block[i + 2:i + 3]
                if not ABBREV.search(head.split(" ")[-1] if head.split(" ") else head) and (not nxt or nxt.isupper()
                                                                                              or nxt in "„\"(€$"):
                    sent = head.strip()
                    if sent:
                        out.append((bstart + last + (len(head) - len(head.lstrip())), sent))
                    last = i + 2
            i += 1
        tail = block[last:].strip()
        if tail:
            out.append((bstart + last, tail))
    return out


# ── metric vocabulary ─────────────────────────────────────────────────────────────────────────────────────────────
# (pattern, metric, line_item_code used for checking against reported figures, unit kind)
METRICS: list[tuple[str, str, str | None, str]] = [
    (r"adjusted ebitda[- ]margin|bereinigte[n]? ebitda-marge", "adjusted_ebitda_margin", None, "pct"),
    (r"ebitda[- ]margin|ebitda-marge", "ebitda_margin", "ebitda", "pct"),
    (r"adjusted ebit[- ]margin|bereinigte[n]? ebit-marge|ebit margin before special items|adjusted return on sales|bereinigte[n]? umsatzrendite"
     r"|profit margin before special items|margin before special items", "adjusted_ebit_margin", None, "pct"),
    (r"ebit[- ]margin|ebit-marge|operating margin|operative marge|profit margin|return on sales|umsatzrendite", "ebit_margin", "ebit", "pct"),
    (r"organic (?:revenue |sales )?growth|organisches? (?:umsatz)?wachstum", "revenue_growth", "revenue", "pct"),
    (r"comparable (?:revenue|sales) growth|vergleichbare[sn]? umsatzwachstum", "revenue_growth", "revenue", "pct"),
    (r"(?:revenue|sales|top[- ]line) growth|growth in (?:revenue|sales)|umsatzwachstum|umsatzsteigerung|umsatzanstieg",
     "revenue_growth", "revenue", "pct"),
    (r"adjusted ebitda|bereinigte[sn]? ebitda|ebitda before special items|ebitda vor sondereinflüssen", "adjusted_ebitda", None, "money"),
    (r"\bebitda\b", "ebitda", "ebitda", "money"),
    (r"adjusted ebit\b|bereinigte[sn]? ebit\b|ebit before special items|ebit vor sondereinflüssen|ebit pre\b", "adjusted_ebit", None, "money"),
    (r"\bebit\b|operating profit|operating income|operatives ergebnis|betriebsergebnis", "ebit", "ebit", "money"),
    (r"(?:adjusted|core|basic|diluted)?\s*(?:eps|earnings per share|ergebnis je aktie)(?: pre ppa| before purchase price allocation)?",
     "eps", "eps_diluted", "per_share"),
    (r"net income|net profit|profit after tax|konzernergebnis|jahresüberschuss|nettogewinn|konzernjahresüberschuss",
     "net_income", "net_income", "money"),
    (r"free cash ?flow|freier cashflow|free cashflow|fcf\b", "free_cash_flow", "free_cash_flow", "money"),
    (r"capital expenditures?|capex\b|investitionen\b|investitionsausgaben", "capex", "capex", "money"),
    (r"dividend per share|dividende je aktie|\bdividend\b|\bdividende\b", "dividend_per_share", "dividends_per_share", "per_share"),
    (r"order intake|orders\b|book-to-bill|auftragseingang", "orders", None, "money"),
    (r"gross margins?|bruttomarge|rohertragsmarge", "gross_margin", "gross_profit", "pct"),
    (r"operating expenses|opex\b|betriebliche aufwendungen", "operating_expenses", None, "money"),
    (r"(?:effective )?tax rate|steuerquote", "tax_rate", None, "pct"),
    (r"\baffo\b|\bffo\b|funds from operations", "ffo", None, "money"),
    (r"return on equity|\broe\b|eigenkapitalrendite", "roe", None, "pct"),
    (r"unit sales|vehicle sales|deliveries|auslieferungen|\babsatz\b|share of [\w -]{0,40} in (?:total )?(?:unit )?sales", "unit_sales", None, "money"),
    (r"\brevenues?\b|\bnet sales\b|\bsales\b|\bturnover\b|\bumsatz(?:erlöse|es)?\b|\berlöse\b", "revenue", "revenue", "money"),
]
METRIC_RX = [(re.compile(p, re.I), m, li, u) for p, m, li, u in METRICS]

FORWARD = re.compile(
    r"(?i)\b(expect\w*|anticipat\w*|forecast\w*|projects? (?:to|that)|projected|projecting|guid\w*|target\w*|aim\w*|plan(?:s|ned|ning)?|outlook"
    r"|intend\w*|assum\w*|estimat\w*|will (?:be|reach|grow|increase|decline|amount)|should (?:be|reach|grow|increase)"
    r"|erwart\w*|rechne\w*|gehe\w* .{0,60}aus|prognostiz\w*|plan\w*|ziel\w*|soll(?:en|te|ten)?|voraussichtlich|anstreb\w*"
    r"|dürfte\w*|ausblick)\b")
RETRO = re.compile(
    r"(?i)\b(had (?:been )?(?:forecast|expected|projected|guided|anticipated)|was (?:forecast|expected|projected)"
    r"|were (?:forecast|expected)|achieved|reached our|in line with (?:our|the) (?:forecast|outlook|guidance)"
    r"|exceeded (?:our|the)|fell short|hatte\w* .{0,80}(?:prognostiziert|erwartet|definiert|festgesetzt)|erreicht"
    r"|erzielt|lag (?:innerhalb|über|unter|im)|wurde\w* .{0,40}(?:erreicht|übertroffen|verfehlt)|übertroffen|verfehlt"
    r"|konkretisierte|actual development|tatsächlich\w*|beliefen sich|belief sich|amounted to|betrug\w*|totaled|totalled|came in|in the reporting year"
    r"|(?:we|wir|the company|management|the group|der konzern) (?:had )?(?:expected|anticipated|forecast|projected|guided|erwarteten|prognostizierten)|im berichtsjahr"
    r"|in (?:fiscal )?20\d\d (?:was|were)|(?:was|were) (?:a |an )?(?:loss|profit|\$|€|eur|usd|\d)|delivered|we reported|it was anticipated|was anticipated"
    r"|exclud\w*|calculated as|reconcil\w*|impact of|wurde\w* .{0,30}erwartet|had (?:aimed|targeted|planned)|hatten? .{0,40}angestrebt|differences between|compared with the prior[- ]year (?:figure|value) of)\b")
SKIP = re.compile(r"(?i)working capital|as a percentage of (?:sales|revenue)|in % of (?:sales|revenue)|percent of (?:sales|revenue)"
                  r"|share of (?:sales|revenue)|anteil am umsatz|in % des umsatzes|according to|in the markets? for|markets? (?:volume|growth)|\bindustry\b|\biata\b|\bgdp\b|\bbip\b|branche|gesamtmarkt"
                  r"|marktvolumen|today (?:announced|reported)|\b(?:n\.y\.|n\.c\.|calif\.)\s*[-–—]|forward-looking statements|our ability to"
                  r"|backlog|auftragsbestand|je (?:qm|quadratmeter)|per square|pro (?:qm|m²|quadratmeter)|per employee|je mitarbeiter")
MIDTERM = re.compile(r"(?i)mid[- ]term|medium[- ]term|mittelfristig|long[- ]term|langfristig|over (?:a|the) cycle|compound annual|\bcagr\b"
                     r"|(?:by|through|until) (20\d\d)|bis (?:zum jahr |ende )?(20\d\d)")
SEGMENT = re.compile(r"(?:[Ff]or|[Ii]n|[Oo]f) the ([A-Z][\w&-]*(?: [A-Z&][\w&-]*){0,3}) (?:segment|division|business|field of business|reporting segment)"
                     r"|(?:[Ii]m|[Ff]ür das|[Dd]as) (?:Segment|Geschäftsfeld|Geschäftsbereich) ([A-ZÄÖÜ][\w&-]*(?: [A-ZÄÖÜ&][\w&-]*){0,3})")
# a noun right before "revenue" that names a part of it ("cement revenue", "cloud revenue", "retail revenue")
PART_WORDS = {"cement", "retail", "service", "services", "software", "cloud", "product", "products", "hardware", "subscription",
              "license", "licence", "segment", "division", "aggregates", "concrete", "consumer", "e-commerce", "online", "digital",
              "recurring", "project", "projects", "aftermarket", "transaction", "trading", "advertising", "gaming", "data", "center",
              "reinsurance", "life", "health", "property", "casualty", "automotive", "industrial", "healthcare", "pharma",
              "crop", "chemicals", "yeezy", "wholesale", "direct-to-consumer", "dtc", "region", "regional", "domestic", "international"}
UNKNOWN_SEGMENT = re.compile(r"(?i)\b(?:in|for) (?:this|that|each|the) (?:business )?(?:segment|division|field of business)\b|\bin diesem (?:segment|geschäftsbereich)\b")
UP_TO = re.compile(r"(?i)(?:up to|bis zu|maximal|at most|höchstens)\s*$")
AT_LEAST = re.compile(r"(?i)(?:at least|mindestens|more than|über|above|mehr als|exceed\w*)\s*$")
VERB = re.compile(
    r"(?i)\b(expects?|expected to|anticipates?|forecasts?|projects? (?:to|that)|projected|aims?|plans?|intends?|guides?|targets?|sees|will|should|is expected"
    r"|are expected|erwartet|erwarten|rechnet|rechnen|geht|gehen|prognostiziert|prognostizieren|plant|planen|soll|sollen|strebt|streben)\b")
GERMAN = re.compile(r"(?i)\b(der|die|das|und|wir|erwarten|für|geschäftsjahr|im|von|bis|mit|einen?)\b")

YEAR = re.compile(r"(?i)(?:fiscal(?: year)?|financial year|fy|geschäftsjahr(?:es)?|jahr(?:es)?|for|für|in|im)\s*'?(20\d\d)\b|\b(20\d\d)\b")
FY_SHORT = re.compile(r"(?i)\b(?:fy|fiscal |geschäftsjahr )'?(\d{2})\b")
PAST = re.compile(r"(?i)\b(grew|rose|fell|increased|decreased|declined|improved|was up|were up|was down|stieg|stiegen|wuchs|wuchsen|sank|sanken"
                  r"|approved|declared|beschlossen|respectively|jeweils)\b")
CHANGE = re.compile(r"(?i)(?:increase|grow|rise|improve|decrease|decline|steigen|wachsen|sinken)\w*\s+(?:by\s+|um\s+)(?:about\s+|approximately\s+|around\s+|rund\s+|ca\.\s*)?$")
NUM = r"[-−–]?\d{1,3}(?:[.,   ]\d{3})*(?:[.,]\d+)?|[-−–]?\d+(?:[.,]\d+)?"
SCALE = r"(billion|bn|million|mn|m\b|mio\.?|millionen|mrd\.?|milliarden|thousand|tsd\.?)"
CUR = r"(€|eur(?:o)?|us\$|usd|\$|chf|£|gbp|sek|dkk|nok|¥|jpy)"
RANGE_PCT = re.compile(rf"(?i)(?:between\s+|zwischen\s+|von\s+|of\s+|range of\s+|bandbreite von\s+)?({NUM})\s*(?:%|percent|prozent)?\s*"
                       rf"(?:to|and|bis|und|–|-|—)\s*({NUM})\s*(%|percent|prozent|percentage points|prozentpunkte|pp)")
POINT_PCT = re.compile(rf"(?i)({NUM})\s*(%|percent|prozent|percentage points|prozentpunkte|pp)")
MONEY = rf"(?:{CUR}\s*({NUM})\s*{SCALE}?|({NUM})\s*{SCALE}?\s*{CUR})"
RANGE_MONEY = re.compile(rf"(?i){MONEY}\s*(?:to|and|bis|und|–|-|—)\s*{MONEY}")
RANGE_MONEY_SHARED = re.compile(rf"(?i)(?:between\s+|zwischen\s+|von\s+)?{CUR}?\s*({NUM})\s*(?:to|and|bis|und|–|-|—)\s*{CUR}?\s*({NUM})\s*{SCALE}\s*{CUR}?")
POINT_MONEY = re.compile(rf"(?i){MONEY}")

UP = re.compile(r"(?i)\b(slightly|moderately|significantly|strongly|substantially|considerably|clearly|deutlich|leicht|moderat|stark|spürbar|erheblich)?\s*"
                r"(above (?:the )?(?:prior|previous|last)[- ]year|higher than|increase\w*|grow\w*|rise|rising|improv\w*|über (?:dem )?vorjahr\w*"
                r"|über dem niveau|steigen\w*|ansteig\w*|anstieg|wachs\w*|steigerung|verbesser\w*|zunehmen\w*)")
DOWN = re.compile(r"(?i)\b(slightly|moderately|significantly|strongly|substantially|considerably|clearly|deutlich|leicht|moderat|stark|spürbar|erheblich)?\s*"
                  r"(below (?:the )?(?:prior|previous|last)[- ]year|lower than|declin\w*|decreas\w*|fall\w*|unter (?:dem )?vorjahr\w*"
                  r"|rückläufig\w*|sinken\w*|rückgang|zurückgehen\w*|abnehmen\w*)")
STABLE = re.compile(r"(?i)(on the (?:same )?level of|at the (?:prior|previous)[- ]year(?:'s)? level|stable|flat|roughly unchanged|in line with (?:the )?prior year"
                    r"|auf vorjahresniveau|auf dem niveau des vorjahres|stabil|unverändert|seitwärts|auf dem niveau)")
STRENGTH = {"slightly": "slight", "leicht": "slight", "moderately": "moderate", "moderat": "moderate", "significantly": "significant",
            "strongly": "significant", "substantially": "significant", "considerably": "significant", "clearly": "significant",
            "deutlich": "significant", "stark": "significant", "spürbar": "significant", "erheblich": "significant"}
BASIS = [(re.compile(r"(?i)organic|organisch"), "organic"), (re.compile(r"(?i)comparable|vergleichbar|like-for-like"), "comparable"),
         (re.compile(r"(?i)constant currenc|currency[- ]adjusted|currency[- ]neutral|währungsbereinigt|währungsneutral|at constant exchange"), "constant_currency"),
         (re.compile(r"(?i)\bnominal|reported|berichtet"), "reported")]
QUARTER = re.compile(r"(?i)\b(first|second|third|fourth|q1|q2|q3|q4|1st|2nd|3rd|4th)[- ]quarter\b|\bq([1-4])\b|\b([1-4])\.\s*quartal|\bquartal\b")
GROUP_WORDS = re.compile(r"(?i)^(?:for |für )?(?:the )?(?:we|wir|our|unser\w*|group|konzern|company|the company|unternehmen|gesellschaft|management|vorstand|it|es|this|dies\w*|overall|insgesamt)\b")
LEAD = re.compile(r"(?i)^(?:(?:for|in|für|im)\s+(?:the|das|dem)?\s*(?:fiscal|financial|laufende|kommende)?\s*(?:geschäfts)?(?:year|jahr)?\s*(?:20\d\d)\s*,?\s*"
                  r"|(?:zudem|außerdem|darüber hinaus|furthermore|in addition|moreover|also|insgesamt|overall|allerdings|jedoch|hier|dabei|daher|somit|thus|therefore|however)\s*,?\s*)+")
FILLER = re.compile(r"(?i)^(?:die|der|das|the)\s+")


def _num(s: str, german: bool) -> float | None:
    s = s.replace(" ", "").replace(" ", "").replace(" ", "").replace("−", "-").replace("–", "-")
    if german:
        if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
            s = s.replace(".", "")
        s = s.replace(",", ".")
    else:
        if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
            s = s.replace(",", "")
        elif re.fullmatch(r"-?\d+,\d{1,2}", s):  # "10,5" in an English sentence is a decimal comma
            s = s.replace(",", ".")
        s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return None


def _scale(word: str | None) -> float:
    if not word:
        return 1.0
    w = word.lower().rstrip(".")
    if w in ("billion", "bn", "mrd", "milliarden"):
        return 1e9
    if w in ("million", "mn", "m", "mio", "millionen"):
        return 1e6
    if w in ("thousand", "tsd"):
        return 1e3
    return 1.0


def _currency(sym: str | None) -> str | None:
    if not sym:
        return None
    s = sym.lower()
    return {"€": "EUR", "eur": "EUR", "euro": "EUR", "us$": "USD", "usd": "USD", "$": "USD", "chf": "CHF", "£": "GBP",
            "gbp": "GBP", "sek": "SEK", "dkk": "DKK", "nok": "NOK", "¥": "JPY", "jpy": "JPY"}.get(s)


def _metric_spans(sentence: str) -> list[tuple[int, int, str, str | None, str]]:
    spans: list[tuple[int, int, str, str | None, str]] = []
    taken = [False] * len(sentence)
    for m in re.finditer(r"\([^()]{0,120}\)", sentence):  # "(before dividend payments ...)" qualifies, it is not a metric
        for i in range(m.start(), m.end()):
            taken[i] = True
    for rx, metric, li, unit in METRIC_RX:  # ordered: specific phrases first
        for m in rx.finditer(sentence):
            a, b = m.start(), m.end()
            if a == b or any(taken[a:b]):
                continue
            for i in range(a, b):
                taken[i] = True
            spans.append((a, b, metric, li, unit))
    spans.sort()
    return spans


def _values(window: str, unit: str, german: bool) -> dict | None:
    if unit == "pct":
        m = RANGE_PCT.search(window)
        if m:
            lo, hi = _num(m.group(1), german), _num(m.group(2), german)
            if lo is not None and hi is not None:
                u = "pp" if m.group(3).lower() in ("percentage points", "prozentpunkte", "pp") else "%"
                return {"kind": "range", "low": min(lo, hi), "high": max(lo, hi), "unit": u}
        m = POINT_PCT.search(window)
        if m:
            v = _num(m.group(1), german)
            if v is not None:
                u = "pp" if m.group(2).lower() in ("percentage points", "prozentpunkte", "pp") else "%"
                return {"kind": "point", "low": v, "high": v, "unit": u}
        return None
    m = RANGE_MONEY.search(window)
    if m:
        g = m.groups()
        # groups: cur1, n1, sc1, n1b, sc1b, cur1b, cur2, n2, sc2, n2b, sc2b, cur2b
        n1, s1, c1 = (g[1], g[2], g[0]) if g[1] else (g[3], g[4], g[5])
        n2, s2, c2 = (g[7], g[8], g[6]) if g[7] else (g[9], g[10], g[11])
        lo, hi = _num(n1, german), _num(n2, german)
        if lo is not None and hi is not None:
            sc = _scale(s2 or s1)
            return {"kind": "range", "low": lo * _scale(s1 or s2), "high": hi * sc, "unit": "per_share" if unit == "per_share" else "currency",
                    "currency": _currency(c2 or c1), "scale": (s2 or s1 or None)}
    m = RANGE_MONEY_SHARED.search(window)
    if m and (m.group(1) or m.group(5) or m.group(6)):
        lo, hi = _num(m.group(2), german), _num(m.group(4), german)
        if lo is not None and hi is not None:
            sc = _scale(m.group(5))
            return {"kind": "range", "low": lo * sc, "high": hi * sc, "unit": "per_share" if unit == "per_share" else "currency",
                    "currency": _currency(m.group(1) or m.group(3) or m.group(6)), "scale": m.group(5)}
    m = POINT_MONEY.search(window)
    if m:
        g = m.groups()
        n, s, c = (g[1], g[2], g[0]) if g[1] else (g[3], g[4], g[5])
        v = _num(n, german)
        if v is not None:
            mid = v * _scale(s)
            rec = {"kind": "point", "low": mid, "high": mid, "unit": "per_share" if unit == "per_share" else "currency",
                   "currency": _currency(c), "scale": s}
            pm = PLUS_MINUS.search(window, m.end())
            if pm and pm.start() - m.end() < 40:
                d = _num(pm.group(2), german)
                if d is not None:
                    tol = mid * d / 100 if pm.group(3) == "%" else d * _scale(pm.group(3) if pm.group(3) != "%" else None)
                    rec.update({"kind": "range", "low": mid - tol, "high": mid + tol})
            return rec
    if unit == "money":  # growth stated in percent for an absolute metric ("revenue to grow by 4% to 6%")
        v = _values(window, "pct", german)
        if v and re.search(r"(?i)grow|increase|rise|steig|wachs|zunehm|declin|decreas|sink|rückgang", window):
            v["as_growth"] = True
            return v
    return None


def _direction(window: str) -> tuple[str, str | None] | None:
    m = STABLE.search(window)
    if m:
        return "stable", None
    for rx, d in ((DOWN, "down"), (UP, "up")):
        m = rx.search(window)
        if m:
            s = (m.group(1) or "").lower()
            return d, STRENGTH.get(s)
    return None


def _target_year(sentence: str, report_fy: int | None, source_kind: str = "annual_report") -> tuple[int | None, bool]:
    """Annual reports guide the next year by default; earnings releases guide the current one. "FY27" counts as 2027
    (the company's own fiscal-year label, whatever calendar months it covers)."""
    # a year in parentheses is a comparison ("(sales fiscal 2025: EUR 4,992 million)"), not the year guided
    sentence = re.sub(r"\([^()]{0,160}\)", " ", sentence)
    short = [2000 + int(x) for x in FY_SHORT.findall(sentence)]
    if short:
        return short[0], True
    years = [int(a or b) for a, b in YEAR.findall(sentence)]
    if report_fy:
        future = [y for y in years if report_fy < y <= report_fy + 5]
        if future:
            return future[0], True
        if report_fy in years:
            return report_fy, True
        return (report_fy + 1 if source_kind == "annual_report" else report_fy), False
    return (years[0], True) if years else (None, False)


def _scope(sentence: str, verb_pos: int, company: str | None) -> str | None:
    """'group', a segment name, or None when the subject is something else (currency effects, the market ...)."""
    subject = sentence[:verb_pos].strip()
    if "," in subject:
        subject = subject.rsplit(",", 1)[1]
    subject = LEAD.sub("", subject.strip()).strip(" ,")
    bare = FILLER.sub("", subject)
    if not subject or GROUP_WORDS.match(subject) or GROUP_WORDS.match(bare):
        return "group"
    if company:
        bare = re.sub(r"(?i)['’]s\b.*$", "", bare).strip()  # "Abbott's Financial Guidance" -> "Abbott"
        initials = "".join(w[0] for w in re.split(r"[\s,.&-]+", company) if w and w[0].isalpha()).lower()
        token = bare.lower().replace("&", "")
        if bare.isupper() and 2 <= len(token) <= 5 and (token in initials or initials.startswith(token)):
            return "group"  # AMD, P&G: the company's own initials
        cwords = {w.lower() for w in re.split(r"[\s,.&]+", company) if w}
        swords = [w.lower() for w in re.split(r"[\s,.&]+", bare) if w]
        if swords and all(w in cwords or w in ("group", "konzern", "ag", "se", "plc", "inc") for w in swords):
            return "group"
    if re.search(r"(?i)\b(group|konzern)\b", subject) and not re.search(r"(?i)segment|division|business|bereich|sparte", subject):
        return "group"
    if _metric_spans(subject) or re.search(r"(?i)^(it|this|that|these|es|dies)\b", bare):
        return "group"
    words = [w for w in re.split(r"\s+", bare) if w]
    if words and words[0].lower() in ("one", "another", "each", "all", "both", "such", "its", "their", "a", "an", "ein", "eine", "jede"):
        return None
    if 1 <= len(words) <= 5 and all(w[:1].isupper() or w in ("&", "and", "und", "of", "for", "der", "des") for w in words):
        return bare[:80]
    return None


def parse_sentence(sentence: str, report_fy: int | None, in_region: bool = True, company: str | None = None,
                   source_kind: str = "annual_report") -> list[dict]:
    s = sentence.strip()
    if len(s) < 25 or len(s) > 600 or not FORWARD.search(s) or RETRO.search(s) or SKIP.search(s):
        return []
    if PAST.search(s) and not VERB.search(s):
        return []  # past tense without a forward verb: results, not guidance
    if re.search(r"(?i)\brespectively\b|\bjeweils\b|approved|declared|beschlossen", s):
        return []
    if len(re.findall(r"\d+(?:[.,]\d+)?", s)) > 8 or s.count("|") >= 3:
        return []  # a table row or a list of many figures, not a sentence
    if re.search(r"\b[A-ZÄÖÜ]{3,}(?:\s+[A-ZÄÖÜ]{2,}){2,}\b", s) or UNKNOWN_SEGMENT.search(s):
        return []  # an all-caps header run glued to the text, or a segment the sentence does not name
    spans = _metric_spans(s)
    if not spans:
        return []
    german = len(GERMAN.findall(s)) >= 3
    verb = VERB.search(s) or FORWARD.search(s)
    seg = SEGMENT.search(s)
    scope = (seg.group(1) or seg.group(2)) if seg else _scope(s, verb.start(), company)
    if scope is None:
        return []
    fy, explicit_year = _target_year(s, report_fy, source_kind)
    period = "FY"
    mt = MIDTERM.search(s)
    if mt:
        period = "mid_term"
        by = mt.group(1) or mt.group(2)
        fy, explicit_year = (int(by), True) if by else (None, False)
    elif source_kind == "annual_report" and report_fy and fy is not None and fy <= report_fy:
        return []  # an annual report published after year end looks back on its own year
    q = QUARTER.search(s)
    if q and not re.search(r"(?i)full[- ]year|fiscal year|gesamtjahr|geschäftsjahr", s):
        g = next((x for x in q.groups() if x), "")
        period = {"first": "Q1", "1st": "Q1", "second": "Q2", "2nd": "Q2", "third": "Q3", "3rd": "Q3", "fourth": "Q4", "4th": "Q4"}.get(
            g.lower(), f"Q{g[-1]}" if g and g[-1].isdigit() else "Q")
        if not explicit_year:
            fy = None  # a quarter is named but not its fiscal year: do not guess (fiscal and calendar years differ)
    elif (source_kind == "earnings_release" and period == "FY" and not explicit_year
          and not re.search(r"(?i)full[- ]year|fiscal year|for the year|annual|gesamtjahr|geschäftsjahr", s)):
        period, fy = "unstated", None  # a release bullet without its heading: quarter or year is not said
    basis = next((b for rx, b in BASIS if rx.search(s)), None)
    out: list[dict] = []
    seen: set[str] = set()
    for i, (a, b, metric, li, unit) in enumerate(spans):
        nxt = spans[i + 1][0] if i + 1 < len(spans) else len(s)
        after = s[b:nxt]
        before = s[(spans[i - 1][1] if i else 0):a]
        val = _values(after, unit, german) or (_values(before[-60:], unit, german) if not after.strip(" ,.") or i == 0 else None)
        direction = None if val else _direction(after) or _direction(before[-60:])
        if metric in seen:
            continue
        rec = {"metric": metric, "line_item_code": li, "fiscal_year": fy, "fiscal_period": period, "scope": scope,
               "basis": basis if metric in ("revenue_growth", "revenue") else (basis if basis == "constant_currency" else None),
               "kind": "qualitative", "low": None, "high": None, "unit": None, "currency": None, "scale": None,
               "direction": None, "strength": None}
        if val:
            rec.update({k: v for k, v in val.items() if k in rec})
            if val["kind"] == "point":
                lead = re.split(r"\d", after, maxsplit=1)[0]  # the words right before the first figure
                lead = re.sub(r"(?i)(?:€|eur(?:o)?|us\$|usd|\$|chf|£)\s*$", "", lead)
                if unit != "pct" and CHANGE.search(lead):
                    rec["metric"] = f"{rec['metric']}_change"  # "increase by about $1 billion" is a change, not a level
                    rec["line_item_code"] = None
                if UP_TO.search(lead):
                    rec.update({"kind": "range", "low": None})
                elif AT_LEAST.search(lead):
                    rec.update({"kind": "range", "high": None})
            if val.get("as_growth"):
                rec["metric"] = "revenue_growth" if metric == "revenue" else f"{metric}_growth"
            if unit == "pct" and metric.endswith("growth") and rec["low"] is not None and re.search(r"(?i)declin|decreas|sink|rückgang|minus", after[:40]) and rec["low"] > 0:
                rec["low"], rec["high"] = -rec["high"], -rec["low"]
        elif direction:
            rec.update({"kind": "direction", "direction": direction[0], "strength": direction[1]})
        near = s[max(0, a - 30):b + 25].lower()
        if li and not metric.startswith("adjusted") and re.search(
                r"adjusted|non-gaap|non-ifrs|pre ppa|before purchase price|\bcore\b|bereinigt|before special items|vor sondereinfl|underlying", near):
            rec["metric"] = f"adjusted_{rec['metric']}"  # an adjusted measure cannot be checked against reported figures
            rec["line_item_code"] = None
        if metric in ("revenue", "revenue_growth"):
            # "cement revenue", "revenue from intra-Group services": part of revenue, not the group's top line
            prev_word = re.findall(r"([A-Za-zÄÖÜäöüß-]+)\s+$", s[:a])
            pw = prev_word[0].lower() if prev_word else ""
            part = pw in PART_WORDS
            if part or re.match(r"\s+(?:from|aus|im bereich)\b", s[b:b + 12]):
                rec["metric"] = "revenue_component"
                rec["line_item_code"] = None
        if rec["unit"] == "per_share" and (rec["scale"] or (rec["high"] or 0) > 1000):
            continue  # a per-share figure stated in millions is a misread
        if rec["kind"] == "qualitative":
            continue  # no figure and no direction: context, not a statement that can be checked
        conf = 0.45 + (0.3 if rec["kind"] in ("range", "point") else 0.15 if rec["kind"] == "direction" else 0)
        conf += 0.1 if explicit_year else 0
        conf += 0.1 if in_region else -0.1
        rec["confidence"] = round(min(conf, 0.95), 2)
        clean = re.sub(r"\*\*|__", "", s)  # Markdown emphasis from converted HTML
        rec["sentence"] = clean if len(clean) <= MAX_SENTENCE else clean[:MAX_SENTENCE - 1] + "…"
        rec["metrics_in_sentence"] = len({sp[2] for sp in spans})
        seen.add(rec["metric"])
        out.append(rec)
    return out


def normalize_release(text: str) -> str:
    """Earnings releases converted from HTML run bullets and headings together ("OutlookNVIDIA's outlook ...•Revenue")."""
    t = text.replace("\\*", "*").replace("\u2022", "\n\u2022 ").replace("\u25aa", "\n\u25aa ")
    t = re.sub(r"(?<=[a-z])(Outlook|Guidance)(?=[A-Z])", r"\1\n", t)
    return t


PLUS_MINUS = re.compile(rf"(?i)plus or minus\s+(?:{CUR}\s*)?({NUM})\s*(%|{SCALE})?")


def extract(text: str, report_fy: int | None, source_kind: str = "annual_report", company: str | None = None) -> list[dict]:
    regions = outlook_regions(text, anywhere=source_kind == "earnings_release")
    whole = not regions
    if whole:
        if source_kind in ("annual_report", "interim_report"):
            return []  # no forecast section found: do not mine the whole report
        regions = [(0, len(text))]
    marked: list[tuple[int, int]] = regions if not whole else []
    if source_kind == "earnings_release":
        # a release is short: read all of it, and mark sentences under an outlook heading as more certain
        text = normalize_release(text)
        marked = outlook_regions(text, anywhere=True)
        regions = [(0, len(text))]
    out: list[dict] = []
    seen: set[tuple] = set()
    for start, end in regions:
        for off, sent in sentences(text, start, end):
            inside = any(a <= off < b for a, b in marked)
            for rec in parse_sentence(sent, report_fy, in_region=inside, company=company, source_kind=source_kind):
                key = (rec["metric"], rec["scope"], rec["fiscal_year"], rec["fiscal_period"], rec["low"], rec["high"], rec["direction"])
                if key in seen:
                    continue
                seen.add(key)
                rec["char_offset"] = off
                rec["page"] = page_at(text, off)
                out.append(rec)
    return out
