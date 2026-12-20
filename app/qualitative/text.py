"""From stored chunks to clean sentences with page and section. Pure functions except load()."""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

PAGE_RX = re.compile(r"<!--\s*page\s+(\d+)\s*-->")
DE_WORDS = frozenset("der die das und ist sind wir unser unsere im den des von mit für auf eine einer werden wird nicht sich auch bei zum zur durch als aus".split())
EN_WORDS = frozenset("the and of to in our we is are that for with on as by be this from or have has which their its was were an at".split())
ABBR = re.compile(r"(?:\b(?:z\.\s?B|u\.\s?a|d\.\s?h|i\.\s?d\.\s?R|i\.\s?e|e\.\s?g|U\.\s?S|U\.\s?K|U\.\s?N|ca|bzw|inkl|exkl|ggf|sog|vgl|Nr|No|Nos|Mio|Mrd|Tsd|Dr|Prof|Dipl|Ing|Mr|Ms|Mrs|St|Inc|Corp|Co|Ltd|Abs|Art|Ziff|approx|vs|etc|usw|rd|max|min|Jan|Feb|Aug|Sept|Sep|Oct|Okt|Nov|Dec|Dez|Vol|Sec|Fig|al|[A-Z])|\b\d{1,2})\.$")
MONTH = re.compile(r"^(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember|Quartal|Halbjahr|Jahr|Lebensjahr|Vorstand|Aufl)")
SPLIT = re.compile(r"(?<=[.!?])[\"”“»']?\s+(?=[\"„“«(]?[A-ZÄÖÜ0-9])")
NUMTOK = re.compile(r"[-–−+]?[\d.,]*\d[\d.,]*%?$")
# a sentence that points elsewhere, explains the report itself or is legal standard text
BOILER = re.compile(r"""forward[- ]looking|zukunftsgerichtet|read\s+more|^see\b|for\s+further|given\s+in\s+the\s+table|(?:see|in)\s+(?:the\s+)?table|the\s+table\s|refer\s+to|\(continued\)|for\s+(?:more|further)\s+information|weitere\s+informationen|mehr\s+dazu|(?:on|auf)\s+(?:page|seite|pages|seiten)\s+\d|vorausschauende\s+Aussagen|incorporated\s+(?:herein\s+)?by\s+reference|table\s+of\s+contents|Inhaltsverzeichnis
 |(?:following|below|above|folgende[nr]?|nachstehende[nr]?|nachfolgende[nr]?|obige[nr]?)\s+(?:table|chart|graph|figure|Tabelle|Grafik|Abbildung|Übersicht|discussion)|see\s+['‘“]|(?:see|siehe|refer(?:ence)?\s+to|vgl\.?)\s+(?:also\s+|auch\s+)?(?:the\s+|the\s+section\s+|section|chapter|note|item|part|page|“|"|„|abschnitt|kapitel|seite|anhang|textziffer|risk\s+factors)
 |(?:discussed|described|included|contained|set\s+forth|disclosed)\s+(?:\w+\s+){0,4}(?:in|under)\s+(?:the\s+)?(?:“|"|item|part|section|note|chapter|risk\s+factors|this\s+(?:annual\s+)?report)|\bItem\s+\d{1,2}[A-C]?\b|\bNote\s+\d|Textziffer|\bTz\.|\bsection\s+\d|\b(?:chapter|Kapitel)\s+[A-Z]?\d|this\s+(?:annual\s+)?report|diese[msr]?\s+(?:Geschäfts|Jahres|Lage|Finanz)bericht|Form\s+(?:10-K|20-F|8-K|40-F)|Private\s+Securities\s+Litigation|ESRS|GRI\s*\d|§+\s*\d+|\bHGB\b|\bAktG\b|\bWpHG\b
 |Wirtschaftsprüfer|Bestätigungsvermerk|auditor(?:['’]s)?\s+(?:report|opinion)|in\s+our\s+opinion|audit\s+(?:evidence|procedures)|key\s+audit\s+matter|internal\s+control\s+over\s+financial|disclosure\s+controls
 |trademark|www\.|https?:|@|©|\|""", re.I | re.X)
ACCOUNTING = re.compile(r"""\b(?:IFRS|IAS|GAAP|ASC|ASU|IFRIC|SFAS)\b|accounting\s+(?:standard|polic|estimate)|\b(?:is|are|was|were|be|been)\s+(?:initially\s+|subsequently\s+)?(?:recogni[sz]ed|measured|amorti[sz]ed|depreciated|capitali[sz]ed|classified|translated|accounted\s+for|carried|recorded)
 |fair\s+values?|carrying\s+amount|goodwill\s+(?:is|impairment)|cash[- ]generating|beizulegende[nrsm]?\s+Zeitwert|Buchwert|bilanziert|Anschaffungskosten|aktiviert|abgeschrieben|Wertminderungstest|erfolgswirksam|Bilanzierung|deferred\s+tax|latente|lease\s+liabilit|Leasingverbindlich|stock[- ]based\s+compensation|share[- ]based\s+payment|useful\s+li[fv]e|Nutzungsdauer|performance\s+obligation|Leistungsverpflichtung|allowance\s+for|retained\s+earnings|Gewinnrücklage""", re.I | re.X)
HEDGE = re.compile(r"\b(?:could|may|might|would|if|there\s+can\s+be\s+no|no\s+assurance|cannot\s+(?:assure|guarantee)|könnten?|würden?|falls|sofern|möglicherweise|kann|können)\b", re.I)
DANGLING = re.compile(r"^(?:Even if|The foregoing|Concurrent|While we|Potential areas|Under Article|Any of (?:the|these)|Events such|This|These|Those|It|They|He|She|Such|Both|Here|There(?:fore|by|in)?|That|As\s+(?:a\s+result|such)|For\s+(?:example|instance|this)|In\s+(?:this|these|such)|Accordingly|Consequently|Thus|Hence|Moreover|Furthermore|However|In\s+addition|Additionally|Also|Further|Finally|Similarly|Likewise|Conversely|Instead|Otherwise|Nevertheless|Nonetheless|Of\s+(?:this|these|which)|Among\s+(?:others|these)|The\s+(?:latter|former|same|above)|Dies(?:e[rsmn]?)?|Daher|Dadurch|Damit|Dabei|Hier(?:zu|bei|für|durch|mit)?|Darüber|Darin|Daneben|Dazu|Davon|Daraus|Deshalb|Somit|Er|Sie|Es|Zudem|Außerdem|Ferner|Weiterhin|Weitere|Auch|So|Ebenso|Ebenfalls|Jedoch|Allerdings|Beide|Letztere|Solche|Insofern|Dennoch|Gleichzeitig|Andererseits|Einerseits|Zum\s+(?:einen|anderen)|Diesbezüglich|Infolge|Demnach|Demgegenüber|Vor\s+diesem|Aufgrund\s+dessen|Entsprechend)\b", re.I)
VOICE = re.compile(r"\b(?:we|our|us|the\s+(?:company|group|bank|partnership|corporation|firm|trust)|wir|uns(?:er\w*)?|(?:der|die|das|des|dem)\s+(?:konzern\w*|gesellschaft|gruppe|unternehmen\w*|bank))\b", re.I)


@dataclass(frozen=True)
class Sentence:
    text: str
    page: int | None
    section: frozenset[str]
    zone: str           # what the page is about by its words: sustain, notes, audit, pay, gov or ""
    heading: str
    offset: int
    order: int
    chunk: int          # index of the chunk in the document, for its embedding
    lang: str


def language(s: str) -> str:
    w = re.findall(r"[a-zäöüß]+", s.lower())
    de, en = sum(x in DE_WORDS for x in w), sum(x in EN_WORDS for x in w)
    if max(de, en) < max(2, 0.07 * len(w)):
        return "other"
    return "de" if de > en else "en"


def table_like(line: str) -> bool:
    toks = line.split()
    nums = sum(bool(NUMTOK.match(t.strip("()€$"))) for t in toks)
    return bool(toks) and (nums >= 3 and nums / len(toks) > 0.3 or line.count("|") >= 2 or bool(re.search(r"\.{4,}|(?:\. ){4,}", line)))


def join_chunks(chunks: list[dict]) -> tuple[str, list[int], list[int]]:
    """(text, start in text, start in the filing) of every chunk. Overlaps are cut; words cut at a border are closed up."""
    parts, at, real, end, pos = [], [], [], None, 0
    for c in chunks:
        t, start = c["content"], c["char_start"]
        if end is not None and start < end:
            t, start = t[end - start:], end
        if end is not None and start > end:
            t = ("\n" if start - end > 1 else " ") + t
            start -= 1
        at.append(pos)
        real.append(start)
        parts.append(t)
        pos += len(t)
        end = max(end or 0, c["char_end"])
    return "".join(parts), at, real


ZONES = [("audit", re.compile(r"Bestätigungsvermerk|Abschlussprüfer\w*|audit(?:or|ors|ing)?\b|Prüfung des|Prüfungshandlung\w*|key audit", re.I), 7),
         ("pay", re.compile(r"Vergütung\w*|remuneration|compensation of|\bLTI\b|\bSTI\b|Zielerreichung\w*|target achievement|Tantieme\w*|bonus", re.I), 8),
         ("sustain", re.compile(r"\bESRS\b|\bIROs?\b|Nachhaltigkeit\w*|sustainab\w*|\b(?:E|S|G)\d-\d|Taxonom\w*|GHG|Treibhausgas\w*|CO2|CO₂|Emission\w*|Stakeholder\w*|human rights|Menschenrecht\w*|value chain|Wertschöpfungskette|double materiality|biodivers\w*", re.I), 7),
         ("notes", re.compile(r"\bIFRS\b|\bIAS\b|fair value|Zeitwert\w*|Buchwert\w*|carrying amount|recogni[sz]ed|Anschaffungskosten|bilanziert|Bilanzierung\w*|impairment|Wertminderung\w*|erfolgswirksam|deferred tax|latente|right-of-use|Nutzungsrecht\w*", re.I), 6),
         ("gov", re.compile(r"Aufsichtsrat\w*|supervisory board|audit committee|Ausschuss\w*|committee\w*|Hauptversammlung|annual general meeting|Kodex|governance code|GCGC|DCGK|independent director\w*", re.I), 8)]


def zone(page: str) -> str:
    """The subject a whole page is about, from the number of its own words. A page about the business has none."""
    n = max(1, len(page) / 3500)
    best = [(len(r.findall(page)) / n / k, z) for z, r, k in ZONES if len(page) > 300]
    best = [x for x in best if x[0] >= 1]
    return max(best)[1] if best else ""


# paragraphs of converted HTML that lost their line break: "...income.CompetitionThe markets..."
LOST_BREAK = re.compile(r"(?<=[a-zäöü\d)%][.!?])(?=[A-ZÄÖÜ][a-zäöü])|(?<=[a-z])(?=(?:The|We|Our|In|As|During|If|For|This|There|These|A|An|On|At|To|From|Since|Although|While|Each|All|Any|Certain|Approximately|Securities|With)[ ][A-Za-z])|(?<=[a-z]{3})(?=[A-Z][a-z]+ (?:is|are|has|have|was|were) )|(?<=[A-Z]{4})(?=[A-Z][a-z]{2,} )")


def smooth(z: list[str]) -> list[str]:
    """A page without a subject of its own inside a long part takes the part's subject."""
    out = list(z)
    for i, x in enumerate(z):
        near = z[max(0, i - 4):i] + z[i + 1:i + 5]
        for k in ("sustain", "notes", "audit", "pay"):
            if not x and near.count(k) >= 5:
                out[i] = k
    return out


GLUED = re.compile(r"^(?:[^.,;:]{6,120}?[\w)]) (?=(?:The|We|Our|Since|As|In|At|For|Due|Based|Die|Der|Das|Im|Am|Wir|Zur|Zum|Mit|Auf|Bei|Für|Seit|Gemäß|Nach) [a-zäöü0-9A-Z])")


def unglue(s: str) -> str:
    """A heading that runs into its sentence is cut off; the sentence stays word for word."""
    k = re.match(r"^((?:[A-Z][\w&,/-]*|and|of|the|to|for|in|on|–|-|und|der|für)(?:\s(?:[A-Z][\w&,/-]*?|and|of|the|to|for|in|on|–|-|und|der|für))*?[a-z]{2})(?=[A-Z][a-z]+ [a-z])", s)
    if k and 5 < k.end() < 90 and len(s) - k.end() > 60:
        s = s[k.end():]
    m = GLUED.match(s)
    return s[m.end():] if m and len(s) - m.end() > 60 and not re.search(r"\b(?:and|of|the|und|der|die|des)$", m.group(0).strip()) else s


def running_lines(pages: list[list[str]]) -> set[str]:
    """Lines repeated on many pages (headers, footers), digits ignored."""
    n: Counter = Counter()
    for ls in pages:
        n.update({re.sub(r"\d+", "#", x.strip()) for x in ls if 3 < len(x.strip()) < 140})
    return {k for k, v in n.items() if v >= max(4, len(pages) * 0.04)}


def _split(par: str) -> list[str]:
    out, cur = [], ""
    for piece in SPLIT.split(par):
        if cur and (ABBR.search(cur) and (MONTH.match(piece) or not re.search(r"\b\d{1,2}\.$", cur) or re.search(r"\b(?:am|zum|vom|der|des|dem|den|und|im|bis|ab|seit)\s+\d{1,2}\.$", cur))):
            cur += " " + piece
        else:
            if cur:
                out.append(cur)
            cur = piece
    return out + ([cur] if cur else [])


BULLET = re.compile(r"^\s*(?:[•·▪■●◦–—*‒►→✓\U0000f000-\U0000f0ff]\s*|o\s+|[-]\s+|\(?[a-z0-9]{1,2}[.)]\s+)")


def sentences(chunks: list[dict], sections: list[dict] | None = None) -> list[Sentence]:
    """Every clean sentence of one document. Tables, headers, headings and fragments are left out."""
    text, at, real = join_chunks(chunks)
    marks = [(m.start(), m.end(), int(m.group(1))) for m in PAGE_RX.finditer(text)]
    blocks: list[tuple[int, int, int | None]] = []
    prev, page = 0, None
    for s, e, n in marks:
        blocks.append((prev, s, page))
        prev, page = e, n
    blocks.append((prev, len(text), page))
    zones = smooth([zone(text[a:b]) for a, b, _ in blocks]) if len(blocks) > 5 else [""] * len(blocks)
    run = running_lines([text[a:b].split("\n") for a, b, _ in blocks]) if len(blocks) > 5 else set()
    secs = sorted((s for s in sections or [] if s.get("std_key")), key=lambda s: s["char_start"])
    out: list[Sentence] = []
    heading, par, par_at, par_page, zn = "", "", 0, None, ""

    def chunk_at(pos: int) -> int:
        return max(0, bisect_right(at, pos) - 1)

    def flush() -> None:
        nonlocal par
        p = " ".join(par.split())
        par = ""
        if len(p) < 45:
            return
        c = chunk_at(par_at)
        off = real[c] + par_at - at[c]
        used = 0
        for s in _split(p):
            s, o = s.strip(), par_at + used
            used += len(s) + 1
            s = unglue(s)
            if good(s):
                cc = chunk_at(min(o, len(text) - 1))
                # the section of the sentence itself: a paragraph may begin a few characters before its section's heading ("PART I" +
                # "ITEM 1. BUSINESS" glued in a 10-K), and its first position would put all of it outside
                at_s = off + o - par_at
                keys = frozenset(x["std_key"] for x in secs if x["char_start"] <= at_s < x["char_end"])
                out.append(Sentence(s, par_page or chunks[cc].get("page_from"), keys, zn, heading, at_s, len(out), cc, language(s)))

    # zn is read by flush() above (closure over this scope), so the loop variable is used
    for (a, b, page), zn in zip(blocks, zones):  # noqa: B007
        pos = a
        for raw in LOST_BREAK.sub("\n", text[a:b]).split("\n"):
            line, here = raw.strip().strip("#").replace("**", "").replace("­", "").strip(), pos
            pos += len(raw) + 1
            if not line:
                if not par or par.rstrip()[-1:] in ".!?:":
                    flush()
                continue
            key = re.sub(r"\d+", "#", line)
            if key in run or re.fullmatch(r"[\d\s.,%–-]+", line):
                continue
            if table_like(line) and len(line) < 220:
                flush()
                continue
            if BULLET.match(line):
                flush()
                line = BULLET.sub("", line)
                if not line:
                    continue
            headlike = len(line) < 85 and line[-1] not in ".,;:!?-–" and (line[0].isupper() or line[0].isdigit()) and (not par or par.rstrip()[-1:] in ".!?:")
            if (headlike or par.endswith("\n") and len(line) < 85 and line[0].isupper() and line[-1] not in ".,;:!?-–") and len(line.split()) <= 9:
                # a heading, unless the paragraph goes on in the next line (decided there: lower-case start joins it)
                if not par.endswith("\n"):
                    flush()
                heading, par, par_at, par_page = line, line + "\n", here, page
                continue
            if par.endswith("\n"):      # the line before may be a heading
                if line[0].islower():
                    par = par.rstrip("\n")
                else:
                    par = ""
            if not par:
                par_at, par_page = here, page
            if par.endswith("-") and line[:1].islower() and not re.match(r"(?:und|oder|bzw|and|or)\b", line):
                par = par[:-1] + line
            else:
                par = f"{par} {line}" if par else line
        if par and par.rstrip()[-1:] in ".!?":
            flush()
    flush()
    return out


def good(s: str) -> bool:
    """A whole, readable sentence of running text."""
    if not 45 <= len(s) <= 520 or s[-1] not in ".!?" and s[-2:] not in (".“", ".”", '."', ".)") or not (s[0].isupper() or s[0] in "„“\"" or s[0].isdigit()):
        return False
    w = s.split()
    if len(w) < 7 or ABBR.search(s) and s[-3:-1].isdigit():
        return False
    if sum(c.isdigit() for c in s) / len(s) > 0.13 or sum(bool(NUMTOK.match(x)) for x in w) / len(w) > 0.22:
        return False
    if sum(len(x) == 1 and x.isalpha() for x in w) / len(w) > 0.15 or sum(c.isupper() for c in s) / len(s) > 0.25:
        return False
    if re.search(r"[\U0000f000-\U0000f0ff]|\b(?:[A-Z]\.)?\d+\.\d+(?:\.\d+)+\.?\s+[A-ZÄÖÜ]|^(?:[A-Z]\.\d|\d+\.\d+\s+[A-Z])|\b[A-Z]\.\d+\.\d", s):
        return False
    if re.search(r"^\d{1,2}[A-Z_ ]+(?:The|In|On|For|Excluding)?\b(?<!\d)|\b\d_[A-Z]|\d\s\d\s[A-Z]|[›»]|>>|\d{1,2}[A-Z][a-z]+ \d|^[A-ZÄÖÜ .&-]{12,} ", s) and not re.match(r"\d{1,2}\. ", s):
        return False
    if s.count("(") != s.count(")") or s.count("•") or re.search(r"[A-Za-zäöü]{3,}\d{1,2}\s[A-Z]|\.{3}|\S{38,}|\b(\w{4,}) \1\b", s):
        return False
    # text of two columns read across, or a heading glued to the sentence
    if re.match(r"^(?:[A-ZÄÖÜ][\w&-]*\s+){4,}(?:The|We|Our|In|Our|Die|Der|Das|Wir|Im)\s", s):
        return False
    return language(s) != "other"


@lru_cache(maxsize=20000)
def traits(s: str) -> tuple[bool, bool, bool, bool, bool]:
    """(boilerplate, accounting, hedged, dangling start, speaks as the company)"""
    return bool(BOILER.search(s)), bool(ACCOUNTING.search(s)), bool(HEDGE.search(s)), bool(DANGLING.search(s)), bool(VOICE.search(s))


def digits_lost(chunks: list[dict]) -> bool:
    text = "".join(c["content"] for c in chunks[:200])
    # "Umsatz von  Mio.", "Mio. ," : the words around figures stand there without the figures
    holes = len(re.findall(r"(?:von|auf|um|rund|of|to|by|im Jahr|Geschäftsjahr)\s{0,3}(?:[,.]?\s)?(?:Mio|Mrd|Tsd|million|billion|%|TEUR)", text))
    marks = len(re.findall(r"\b(?:Mio|Mrd|Tsd|million|billion|TEUR)", text))
    return len(text) > 20_000 and (sum(c.isdigit() for c in PAGE_RX.sub("", text)) / len(text) < 0.003 or marks > 15 and holes / marks > 0.12)


def load(conn, filing_id: str) -> tuple[list[dict], list[dict]]:
    chunks = conn.execute("""select ch.char_start, ch.char_end, ch.page_from, ch.content, ch.embedding::text as emb from filing_chunks ch
                             join filing_texts t on t.id = ch.filing_text_id and t.is_current
                             where ch.filing_id = %s order by ch.ordinal""", (filing_id,)).fetchall()
    secs = conn.execute("""select std_key, title, char_start, char_end from filing_sections where filing_id = %s and std_key is not null order by char_start""", (filing_id,)).fetchall()
    return chunks, secs
