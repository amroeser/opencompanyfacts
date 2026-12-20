"""Pure parsers for EU issuer notices: managers' transactions (MAR Art. 19) and major holdings (TD Art. 12, WpHG §§ 33 ff.).

No network, no database: text in, dicts out. Used by app.issuer_notices.ir (issuer IR websites) and
app.issuer_notices.afm (Dutch AFM registers). The notification templates are fixed by law:
- managers' transactions: Commission Implementing Regulation (EU) 2016/523, Annex (sections 1-4, a)-f)); EQS and other
  service providers publish them in English and German with the same numbering;
- voting-rights notifications: the BaFin / ESMA standard form (WpHG-Mitteilungsverordnung, sections 1-10); issuers
  publish them in the same numbered layout, as HTML (EQS) or PDF.
Both parsers work on whitespace-normalised text, so HTML (one cell per line) and PDF text (one row per line) read the same.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import date, datetime

# ── small helpers ────────────────────────────────────────────────────────────

LEI_RE = re.compile(r"\b([A-Z0-9]{18}[0-9]{2})\b")
ISIN_RE = re.compile(r"\b([A-Z]{2}[A-Z0-9]{9}[0-9])\b")
MONTHS = {
    "jan": 1, "january": 1, "januar": 1, "jänner": 1, "feb": 2, "february": 2, "februar": 2, "mar": 3, "march": 3, "märz": 3,
    "maerz": 3, "apr": 4, "april": 4, "may": 5, "mai": 5, "jun": 6, "june": 6, "juni": 6, "jul": 7, "july": 7, "juli": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "okt": 10, "oktober": 10,
    "nov": 11, "november": 11, "dec": 12, "december": 12, "dez": 12, "dezember": 12,
}
_DATE_PATTERNS = [
    (re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})\b"), "dmy"),
    (re.compile(r"\b(\d{4})/(\d{1,2})/(\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"), "dmy"),  # European notices: day first
    (re.compile(r"\b(\d{1,2})\.?\s+([A-Za-zäÄ]{3,9})\.?\s+(\d{4})\b"), "d_mon_y"),
    (re.compile(r"\b([A-Za-zäÄ]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})\b"), "mon_d_y"),
]


def norm_text(s: str) -> str:
    """Collapse all whitespace (incl. no-break spaces) to single spaces."""
    return re.sub(r"[\s ​‏]+", " ", s or "").strip()


def parse_date(s: str | None) -> date | None:
    """First date in s: 2026-09-09, 09.09.2026, 1. Juni 2026, 01 Sep 2026, June 02, 2026, 12/09/2025 (day first)."""
    if not s:
        return None
    best = None
    for rx, kind in _DATE_PATTERNS:
        m = rx.search(s)
        if not m:
            continue
        try:
            if kind == "ymd":
                d = date(int(m[1]), int(m[2]), int(m[3]))
            elif kind == "dmy":
                d = date(int(m[3]), int(m[2]), int(m[1]))
            elif kind == "d_mon_y":
                mon = MONTHS.get(m[2].lower())
                if not mon:
                    continue
                d = date(int(m[3]), mon, int(m[1]))
            else:
                mon = MONTHS.get(m[1].lower())
                if not mon:
                    continue
                d = date(int(m[3]), mon, int(m[2]))
        except ValueError:
            continue
        if best is None or m.start() < best[0]:
            best = (m.start(), d)
    return best[1] if best else None


def parse_num(s: str | None, decimal: str | None = None) -> float | None:
    """'1.774.226,04' / '1,774,226.04' / '5.16' / '2,998' (decimal=',') / '259.795.875' -> float.

    With both separators the last one is the decimal mark. With one kind only, a repeated mark is a thousands
    separator; a single mark is the decimal mark unless decimal names the other one."""
    if s is None:
        return None
    t = re.sub(r"[^\d,.\-]", "", str(s))
    if not re.search(r"\d", t):
        return None
    if "," in t and "." in t:
        if t.rfind(",") > t.rfind("."):
            t = t.replace(".", "").replace(",", ".")
        else:
            t = t.replace(",", "")
    elif "," in t:
        if t.count(",") > 1 or (decimal == "." and re.search(r",\d{3}$", t)):
            t = t.replace(",", "")
        else:
            t = t.replace(",", ".")
    elif "." in t:
        if t.count(".") > 1 or (decimal == "," and re.search(r"\.\d{3}$", t)):
            t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return None


def parse_pct(s: str | None) -> float | None:
    """Percentages are below 1000, so a single comma or dot is always the decimal mark ('2,998 %' = 2.998)."""
    if s is None or re.fullmatch(r"\s*(n/?a|-|/|–)?\s*%?\s*", s, re.I):
        return None
    t = re.sub(r"[^\d,.]", "", s)
    if not t:
        return None
    return parse_num(t, decimal="," if "," in t else ".")


def is_german(text: str) -> bool:
    return bool(re.search(r"Angaben zu|Mitteilungspflichtig|Grund der|Gesamtstimmrechtsanteile|Art des Geschäfts", text))


def name_key(s: str) -> str:
    """Normalised holder / person name for matching and dedupe."""
    s = s.lower()
    s = re.sub(r"[^\w]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _between(text: str, start: str, end: str) -> str | None:
    m = re.search(start, text, re.I)
    if not m:
        return None
    rest = text[m.end():]
    e = re.search(end, rest, re.I)
    return (rest[:e.start()] if e else rest).strip()


# ── managers' transactions (MAR Art. 19) ─────────────────────────────────────

DD_START = re.compile(r"(?:1\.?\s*)?(Details of the person discharging managerial responsibilities|"
                      r"Angaben zu den Personen,? die Führungsaufgaben wahrnehmen)", re.I)
_DD_S2 = r"(?:2\.?\s*)?(Reason for the notification|Grund der Meldung)"
_DD_S3 = r"(?:3\.?\s*)?(Details of the issuer|Angaben zum Emittenten)"
_DD_S4 = r"(?:4\.?\s*)?(Details of the transaction|Angaben zum/zu den Geschäft|Angaben zu den Geschäften|Angaben zum Geschäft)"
_DD_END = (r"(Language:|Sprache:|End of News|Ende der Mitteilung|EQS News-Service|EQS-News|DGAP News-Service|"
           r"Notification and public disclosure of transactions|Meldung und öffentliche Bekanntgabe der Geschäfte|"
           r"The issuer is solely responsible|Für den Inhalt der Mitteilung|\b5\.\s*(Date|Datum)\b)")
_BLOCK = re.compile(r"a\)\s*(Description of the financial instrument|Beschreibung des Finanzinstruments)", re.I)

# (pattern on the nature text, SEC-style code used by the API's code filter, acquired/disposed)
NATURE_CODES = [
    (r"sale|sell|verkauf|veräußerung|veraeusserung|disposal|verkoop|vervreemding", "S", "D"),
    (r"purchase|buy|kauf|erwerb|acquisition|koop|verwerving", "P", "A"),
    (r"grant|allot|award|zuteilung|gewährung|toekenning", "A", "A"),
    (r"exercise|ausübung|uitoefening", "M", None),
    (r"gift|donation|schenkung|schenking", "G", "D"),
    (r"inherit|erbschaft|erbfolge|erfenis", "W", "A"),
]
DERIVATIVE_RE = re.compile(r"option|derivat|warrant|optionsschein|swap|future|cfd|contract for difference|"
                           r"wandel|convertible|phantom|performance share unit|\bpsu\b|\brsu\b", re.I)


def nature_code(nature: str | None) -> tuple[str | None, str | None]:
    """Map a published nature of transaction to the SEC-style code (P, S, A, M, G, W, else J) and A/D."""
    if not nature:
        return None, None
    n = nature.lower()
    if re.search(r"subscri|zeichnung|inschrijving|pledge|verpfändung|lending|leihe|darlehen", n):
        return "J", ("A" if re.search(r"subscri|zeichnung|inschrijving", n) else None)
    for rx, code, ad in NATURE_CODES:
        if re.search(rx, n):
            return code, ad
    return "J", None


def _person_name(block: str) -> str | None:
    b = block.strip()
    m = re.search(r"a\)\s*Name\b\s*:?", b, re.I)
    if m:  # the heading of section 1 may run on ("/ person closely associated", "sowie zu den ... Personen")
        b = b[m.end():]
    b = re.sub(r"^\s*(Name und Rechtsform|Name and legal form|Name)\s*:\s*", "", b.strip(), flags=re.I).strip()
    if re.search(r"(First name|Vorname)", b, re.I):
        title = _between(b, r"(Title|Titel)\s*:", r"(First name|Vorname)\s*:") or ""
        first = _between(b, r"(First name|Vorname)\s*:", r"(Last name\(s\)|Nachname\(n\)|Last name|Surname|Nachname)\s*:") or ""
        m = re.search(r"(Last name\(s\)|Nachname\(n\)|Last name|Surname|Nachname)\s*:\s*(.*)$", b, re.I)
        last = m.group(2) if m else ""
        last = re.split(r"\s(?:Position|b\))\s*:?", last)[0]
        name = norm_text(f"{title} {first} {last}")
    else:
        name = re.split(r"\s(?:b\)|2\.)\s", b)[0]
    name = name.strip(" :;,-")
    return name or None


def _position(s2: str) -> tuple[str | None, str | None]:
    """(position, closely associated with) from section 2 a)."""
    a = _between(s2, r"a\)\s*(Position\s*/\s*status|Position\s*/\s*Status)", r"b\)\s*(Initial|Erstmeldung|Amendment|Korrektur)") or s2
    assoc = None
    m = re.search(r"(closely associated with|in enger Beziehung zu)\s*:?\s*(.*?)\s*Position\s*:", a, re.I)
    if m:
        assoc = _person_name(m.group(2)) if re.search(r"(First name|Vorname)", m.group(2), re.I) else norm_text(m.group(2)).strip(" :")
    m = re.search(r"Position\s*:\s*(.*)$", a, re.I)
    pos = norm_text(m.group(1)) if m else norm_text(a)
    pos = pos.strip(" :;,-") or None
    return pos, (assoc or None)


def _num_cur_tokens(s: str) -> list[tuple[str, str | None]]:
    return [(m.group(1), m.group(2)) for m in re.finditer(r"(\d[\d.,]*)\s*([A-Z]{3})?(?![\w%])", s)]


def _transaction(block: str, decimal: str) -> dict:
    t: dict = {}
    m = re.search(r"\b(Type|Art)\s*:\s*(.*?)\s*(ISIN|Identification code|Kennung|b\))", block, re.I)
    t["instrument"] = norm_text(m.group(2)).strip(" :") if m else None
    m = ISIN_RE.search(block)
    t["isin"] = m.group(1) if m else None
    t["nature"] = (norm_text(_between(block, r"b\)\s*(Nature of the transaction|Art des Geschäfts)", r"c\)\s*(Price|Preis)") or "")
                   .strip(" :") or None)
    pv = _between(block, r"c\)\s*(Price\(s\) and volume\(s\)|Preis\(e\) und Volumen)", r"d\)\s*(Aggregated|Aggregierte)") or ""
    pv = re.sub(r"(Price\(s\)|Volume\(s\)|Preis\(e\)|Volumen)", " ", pv)
    pairs = _num_cur_tokens(pv)
    agg = _between(block, r"d\)\s*(Aggregated information|Aggregierte Informationen)", r"e\)\s*(Date|Datum)") or ""
    agg_tokens = _num_cur_tokens(re.sub(r"(Aggregated volume|Aggregiertes Volumen|Price|Preis|Volume|Volumen)", " ", agg))
    price = volume = None
    cur = None
    vol_has_cur = False
    if len(agg_tokens) >= 2:
        price, cur = parse_num(agg_tokens[0][0], decimal), agg_tokens[0][1]
        volume, vol_has_cur = parse_num(agg_tokens[1][0], decimal), agg_tokens[1][1] is not None
    elif len(pairs) >= 2:
        ps = [(parse_num(pairs[i][0], decimal), parse_num(pairs[i + 1][0], decimal)) for i in range(0, len(pairs) - 1, 2)]
        cur = pairs[0][1]
        vol_has_cur = pairs[1][1] is not None
        volume = sum(v for _, v in ps if v is not None)
        if vol_has_cur:
            price = None
        else:
            amount = sum((p or 0) * (v or 0) for p, v in ps)
            price = amount / volume if volume else None
        if vol_has_cur and ps:
            shares = sum((v / p) for p, v in ps if p and v)
            price = volume / shares if shares else None
    t["currency"] = cur
    t["price"] = price
    if vol_has_cur:
        t["value"] = volume
        q = (volume / price) if (volume is not None and price) else None
        # the aggregated price is rounded, so volume / price is a whole number only within that rounding
        t["shares"] = (round(q) if abs(q - round(q)) <= max(0.02, q * 0.0005) else round(q, 4)) if q is not None else None
    else:
        t["shares"] = volume
        t["value"] = (volume * price) if (volume is not None and price is not None) else None
    t["transaction_date"] = parse_date(_between(block, r"e\)\s*(Date of the transaction|Datum des Geschäfts)", r"f\)\s*(Place|Ort)") or "")
    place = _between(block, r"f\)\s*(Place of the transaction|Ort des Geschäfts)", r"$") or ""
    place = norm_text(place)
    # the place ends with the MIC; text after it (publication footer, dates) is not part of it
    mn = re.search(r"Name\s*:\s*(.*?)\s*MIC\s*:\s*([A-Z0-9]{4})\b", place)
    if mn:
        t["venue"] = f"{mn.group(1)} ({mn.group(2)})"
    else:
        place = re.split(r"\s\d{1,2}\.\d{1,2}\.\d{4}|\s\d{4}-\d{2}-\d{2}|\sCET|\sThe EQS|\sDie EQS", place)[0]
        t["venue"] = re.sub(r"^Name\s*:\s*", "", place).strip(" :") or None
    if t["venue"]:
        t["venue"] = t["venue"][:120]
    t["code"], t["acquired_disposed"] = nature_code(t["nature"])
    t["is_derivative"] = bool(DERIVATIVE_RE.search(f"{t['instrument'] or ''} {t['nature'] or ''}"))
    return t


def parse_dd(text: str) -> list[dict]:
    """Managers' transactions in a notice text (EN or DE template). One dict per transaction; [] if not a MAR notice.

    A page may hold several notices (EQS detail page followed by teasers); each starts with section 1."""
    text = norm_text(text)
    out: list[dict] = []
    starts = [m.start() for m in DD_START.finditer(text)]
    for i, st in enumerate(starts):
        chunk = text[st: starts[i + 1] if i + 1 < len(starts) else len(text)]
        s4m = re.search(_DD_S4, chunk, re.I)
        if not s4m:
            continue
        head, s4 = chunk[:s4m.start()], chunk[s4m.end():]
        e = re.search(_DD_END, s4, re.I)
        if e:
            s4 = s4[:e.start()]
        decimal = "," if is_german(chunk) else "."
        s1 = _between(head, DD_START.pattern, _DD_S2) or ""
        s2 = _between(head, _DD_S2, _DD_S3) or ""
        s3 = _between(head, _DD_S3, r"$") or ""
        person = _person_name(s1)
        position, assoc = _position(s2)
        amendment = bool(re.search(r"b\)\s*(Amendment|Korrektur)", s2, re.I)) and not re.search(r"b\)\s*(Initial notification|Erstmeldung)\s*$", s2, re.I)
        im = re.search(r"a\)\s*Name\s*:?\s*(.*?)\s*b\)\s*LEI", s3, re.I)
        lm = LEI_RE.search(s3)
        blocks = [b for b in _BLOCK.split(s4) if b and not _BLOCK.fullmatch(b)]
        blocks = [b for b in blocks if not re.fullmatch(r"\s*(Description of the financial instrument|Beschreibung des Finanzinstruments)\s*", b, re.I)]
        for b in blocks:
            tx = _transaction(b, decimal)
            if not (tx["nature"] and (tx["transaction_date"] or tx["price"] is not None)):
                continue  # a form layout this parser does not read (e.g. the AFM PDF form): no row rather than a wrong one
            tx.update(person_name=person, position=position, closely_associated_with=assoc, amendment=amendment,
                      issuer_name=norm_text(im.group(1)) if im else None, issuer_lei=lm.group(1) if lm else None)
            out.append(tx)
    return [t for t in out if t["person_name"] and len(t["person_name"]) <= 150 and not re.search(r"\b[a-f]\)", t["person_name"])]


def relationship(tx: dict) -> str | None:
    pos = tx.get("position")
    if tx.get("closely_associated_with"):
        return f"Closely associated with {tx['closely_associated_with']}" + (f" ({pos})" if pos else "")
    return pos


def dd_key(company_id: str, tx: dict) -> str:
    """Content key: the same notice published twice (English and German page) is stored once."""
    parts = [company_id, name_key(tx.get("person_name") or ""), str(tx.get("transaction_date")), tx.get("isin") or "",
             f"{tx.get('price') or 0:.4f}", f"{tx.get('value') or 0:.2f}", f"{tx.get('shares') or 0:.4f}", tx.get("code") or ""]
    return "mar19:" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:24]


# ── major holdings (voting-rights notifications) ────────────────────────────

VR_START = re.compile(r"(Notification of Major Holdings|Stimmrechtsmitteilung|Details of issuer|Angaben zum Emittenten)", re.I)
_VR_HOLDER = r"(Details of person subject to the notification obligation|Angaben zum Mitteilungspflichtigen)"
_VR_HOLDER_END = (r"(\b4\.\s|Name\(s\) of shareholder|Names of shareholder|Namen der Aktionäre|"
                  r"Date on which threshold|Datum der Schwellenberührung)")
_LEGAL_SUFFIX = re.compile(
    r"^(.{2,120}?\b(?:Inc\.?|LLC|L\.L\.C\.|Ltd\.?|Limited|plc|PLC|AG|SE|GmbH(?: & Co\. KG(?:aA)?)?|KGaA|N\.V\.|NV|S\.A\.|SA|"
    r"S\.à r\.l\.|S\.a\.r\.l\.|SARL|Corporation|Corp\.|Company|LP|L\.P\.|LLP|AB|ASA|A/S|S\.p\.A\.|SpA|B\.V\.|BV|Trust|"
    r"Holdings?|Group|Fund|Foundation|Stiftung|e\.V\.|eG|mbH|KG|OHG))(?=[\s,.;]|$)")
THRESHOLDS = {"WpHG": [3, 5, 10, 15, 20, 25, 30, 50, 75], "Wft": [3, 5, 10, 15, 20, 25, 30, 40, 50, 60, 75, 95]}
_PCT = r"(\d[\d.,]*\s*%|n/a|-|–|/|%)"


_HOLDER_LABELS = re.compile(
    r"(?P<legal>Legal entity|Juristische Person)|(?P<natural>Natural person|Natürliche Person)(?:\s*\([^)]*\))?|"
    r"(?P<seat>City of registered office,? country|City of registered office|Registrierter Sitz(?:,| und)? Staat|Sitz(?:,| und)? Staat|"
    r"Wohnort|Registered office)|(?P<birth>Date of birth|Geburtsdatum)", re.I)


def _holder_by_labels(s: str) -> tuple[str | None, str | None] | None:
    """Labelled form ('Legal entity: X City of registered office, country: Y'); None if the text has no labels."""
    ms = list(_HOLDER_LABELS.finditer(s))
    if not ms:
        return None
    vals: dict[str, str] = {}
    for i, m in enumerate(ms):
        v = s[m.end(): ms[i + 1].start() if i + 1 < len(ms) else len(s)]
        v = re.sub(r"\s+\.$", "", norm_text(v).strip(" :,;-")).strip(" :,;-")
        if v:
            vals.setdefault(m.lastgroup, v)
    name = vals.get("legal") or vals.get("natural")
    if not name:
        return None
    name = re.sub(r",?\s*\d{1,2}\.\d{1,2}\.\d{4}$", "", name)  # a natural person's date of birth is not stored
    name = re.sub(r"^(Herr|Frau|Mr\.?|Mrs\.?|Ms\.?)\s+", "", name).strip(" ,")
    return name or None, vals.get("seat")


def _holder(s3: str) -> tuple[str | None, str | None]:
    s = norm_text(s3)
    # column headings of the PDF form, not values
    s = norm_text(re.sub(r"(Name including legal form \(entity\)|City of registered office Country|First name Surname Date of birth)",
                         " ", s, flags=re.I))
    labelled = _holder_by_labels(re.sub(r"\((?:name|Name)[^)]*\)", " ", s))
    if labelled and labelled[0] and len(labelled[0]) < 200:
        name, seat = labelled
        if seat:
            return name, norm_text(seat.replace(" . ", ", "))[:200]
        s = name  # name and seat in one cell: split below
    s = re.sub(r"\((?:name|Name)[^)]*\)", " ", s)
    s = re.sub(r"(Name including legal form \(entity\)|City of registered office Country|First name Surname Date of birth|"
               r"Legal entity|Juristische Person|Natural person|Natürliche Person|Name und Rechtsform|Vorname, Nachname|"
               r"Nachname, Vorname|Geburtsdatum|Date of birth)\s*:?", " ", s, flags=re.I)
    s = norm_text(s).strip(" :.-")
    city = None
    m = re.search(r"(City of registered office,? country|City of registered office|Registrierter Sitz,? Staat|Sitz,? Staat|"
                  r"Wohnort|Registered office)\s*:?\s*(.*)$", s, re.I)
    if m:
        s, city = s[:m.start()], m.group(2)
    elif " . " in s:
        s, city = s.split(" . ", 1)
    else:
        m2 = None
        # the longest prefix (within the first 10 words) that ends in a legal form is the name; the rest is the seat
        words = s.split(" ")
        for k in range(min(len(words), 10), 0, -1):
            cand = " ".join(words[:k])
            if _LEGAL_SUFFIX.fullmatch(cand) or re.search(r"\b(Inc\.?|LLC|Ltd\.?|Limited|plc|AG|SE|GmbH|N\.V\.|S\.A\.|Corporation|"
                                                          r"Corp\.|Company|L\.P\.|LP|LLP|B\.V\.|Trust)$", cand):
                m2 = cand
                break
        if m2 and len(m2) < len(s):
            s, city = m2, s[len(m2):]
    name = norm_text(re.sub(r"^\s*Name\s*:\s*", "", s)).strip(" :,;-")
    name = re.sub(r"\s+\.$", "", name).strip()  # a lone dot is a PDF table filler; "Inc." keeps its dot
    city = norm_text(city.replace(" . ", ", ")).strip(" :.,-") if city else None
    return (name or None), (city[:200] if city else None)


def crossed_threshold(new: float | None, prev: float | None, thresholds: list[int]) -> tuple[float | None, str | None]:
    """Threshold reached, exceeded or fallen below, derived from the previous and the new share (None if unknown)."""
    if new is None:
        return None, None
    if prev is None:
        below = [t for t in thresholds if t <= new]
        return (float(below[-1]), "up") if below else (float(thresholds[0]), "down")
    lo, hi = min(new, prev), max(new, prev)
    crossed = [t for t in thresholds if lo < t <= hi] if new >= prev else [t for t in thresholds if lo < t <= hi]
    if not crossed:
        return None, ("up" if new > prev else "down" if new < prev else None)
    return float(crossed[-1] if new >= prev else crossed[0]), ("up" if new >= prev else "down")


def parse_vr(text: str) -> list[dict]:
    """Voting-rights notifications (EN or DE standard form) in a text; [] if none."""
    text = norm_text(text)
    out = []
    starts = [m.start() for m in re.finditer(r"(Notification of Major Holdings|Stimmrechtsmitteilung\b(?! nach)|"
                                             r"\b1\.\s*Details of issuer|\b1\.\s*Angaben zum Emittenten)", text, re.I)]
    # keep the first marker of each notice: drop markers that follow another within 400 chars
    kept: list[int] = []
    for s in starts:
        if not kept or s - kept[-1] > 400:
            kept.append(s)
    if not kept and re.search(_VR_HOLDER, text, re.I):
        kept = [0]
    for i, st in enumerate(kept):
        chunk = text[st: kept[i + 1] if i + 1 < len(kept) else len(text)]
        hs = _between(chunk, _VR_HOLDER, _VR_HOLDER_END)
        tp = re.search(r"(Total positions|Gesamtstimmrechtsanteile)", chunk, re.I)
        if hs is None or not tp:
            continue
        tot = chunk[tp.end(): tp.end() + 900]
        cut = re.search(r"(\b7\.\s*(Details|Einzelheiten)|Details on total positions|Einzelheiten zu den Stimmrechtsbeständen)", tot, re.I)
        if cut:
            tot = tot[:cut.start()]
        nm = re.search(r"\b(New|Neu|neu)\s+" + r"\s+".join([_PCT] * 3) + r"(?:\s+(\d[\d.,']*))?", tot)
        if not nm:
            continue
        pm = re.search(r"\b(Previous notification|Previous|letzte Mitteilung|Letzte Mitteilung)\b(?:\s*\(if applicable\))?\s+"
                       + r"\s+".join([_PCT] * 3), tot)
        holder, seat = _holder(hs)
        if not holder:
            continue
        lm = LEI_RE.search(chunk[: (re.search(_VR_HOLDER, chunk, re.I).start())])
        d = re.search(r"(Date on which threshold was crossed or reached|Datum der Schwellenberührung)\s*:?\s*(.{0,40})", chunk, re.I)
        im = re.search(r"(?:1\.\s*)?(Details of issuer|Angaben zum Emittenten)(?:\s*\(name, address\))?\s*:?\s*Name\s*:?\s*(.*?)\s*"
                       r"(Street|Straße|Legal Entity|LEI|PLZ|Postal|Address|Anschrift)", chunk, re.I)
        rec = {
            "holder_name": holder[:300], "holder_seat": seat,
            "issuer_name": norm_text(im.group(2))[:200] if im else None,
            "issuer_lei": lm.group(1) if lm else None,
            "threshold_date": parse_date(d.group(2)) if d else None,
            "voting_rights_pct": parse_pct(nm.group(2)), "instruments_pct": parse_pct(nm.group(3)), "total_pct": parse_pct(nm.group(4)),
            "total_voting_rights": int(parse_num(nm.group(5).replace("'", ""), decimal=",") or 0) or None if nm.group(5) else None,
            "previous_voting_rights_pct": parse_pct(pm.group(2)) if pm else None,
            "previous_instruments_pct": parse_pct(pm.group(3)) if pm else None,
            "previous_total_pct": parse_pct(pm.group(4)) if pm else None,
            "correction": bool(re.search(r"X\s*Correction of a notification|Korrektur einer Veröffentlichung", chunk)),
        }
        if rec["total_pct"] is None and rec["voting_rights_pct"] is None:
            continue
        out.append(rec)
    return out


def with_threshold(rec: dict, regulator: str = "WpHG") -> dict:
    """Add threshold_crossed / direction: on the shares (voting rights attached to shares), else on the total."""
    th = THRESHOLDS[regulator]
    t, d = crossed_threshold(rec.get("voting_rights_pct"), rec.get("previous_voting_rights_pct"), th)
    if t is None and rec.get("total_pct") is not None:
        t, d = crossed_threshold(rec.get("total_pct"), rec.get("previous_total_pct"), [x for x in th if x >= 5] if regulator == "WpHG" else th)
    rec["threshold_crossed"], rec["direction"] = t, d
    return rec


def vr_key(company_id: str, rec: dict) -> str:
    parts = [company_id, name_key(rec["holder_name"]), str(rec.get("threshold_date")), f"{rec.get('total_pct') or 0:.4f}",
             f"{rec.get('voting_rights_pct') or 0:.4f}"]
    return "vr:" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:24]


# ── managers' transactions listed as a table ─────────────────────────────────
# Many issuers list their managers' transactions as one table row per transaction (date, name, position, nature,
# quantity, price, volume) instead of linking one notice per transaction; some fill the table by script (read from
# the rendered page, app.jsrender). A table is read only when its header names a date, a person, the nature and a
# quantity or volume; a row whose quantity x price does not match its volume (within 2 %) is dropped as misread.

TABLE_COLS = [  # (field, header pattern): each column takes the first field it matches that is still free
    ("date", re.compile(r"datum|\bdate\b|handelstag|trading day", re.I)),
    ("value", re.compile(r"gesamt|\btotal\b|aggregated|aggregiert|volumen|volume\b(?!.*(item|stück))|betrag|amount", re.I)),
    ("price", re.compile(r"kurs|preis|price", re.I)),
    ("shares", re.compile(r"stückzahl|stück|anzahl|quantity|no\.? of (items|shares)|number of shares|nominal", re.I)),
    ("person_name", re.compile(r"^name\b|vor-? ?und zuname|zuname|firma|meldepflichtig|^person", re.I)),
    ("position", re.compile(r"funktion|function|position|status|stellung|\brole\b", re.I)),
    ("nature", re.compile(r"transaktionsart|geschäftsart|art des geschäfts|type of transaction|transaction type|nature|^type$|^art$", re.I)),
    ("instrument", re.compile(r"wertpapier|finanzinstrument|instrument|isin", re.I)),
]
MAR_START = date(2016, 7, 3)  # MAR Art. 19 applies from this day
_SLASH = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")


def _table_dates_month_first(cells: list[str]) -> bool | None:
    """Order of slash dates in one table: True (US, month first) / False (day first) / None (no slash dates, or none
    with a day above 12: the order cannot be told and such dates are not read)."""
    slash = [tuple(int(x) for x in m.groups()) for c in cells for m in _SLASH.finditer(c)]
    if any(b > 12 for _, b, _ in slash):
        return True
    if any(a > 12 for a, _, _ in slash):
        return False
    return None


def _table_date(cell: str, month_first: bool | None):
    m = _SLASH.search(cell)
    if m and not re.search(r"\d{1,2}\.\s?\d{1,2}\.\s?\d{4}|\d{4}-\d{2}-\d{2}", cell):
        if month_first is None:
            return None
        a, b, y = (int(x) for x in m.groups())
        try:
            return date(y, a, b) if month_first else date(y, b, a)
        except ValueError:
            return None
    return parse_date(cell)


def _table_decimal(cells: list[str]) -> str:
    ger = sum(bool(re.search(r"\d,\d{1,2}(?!\d)", c)) and not bool(re.search(r"\d\.\d{1,2}(?!\d)", c)) for c in cells)
    eng = sum(bool(re.search(r"\d\.\d{1,2}(?!\d)", c)) and not bool(re.search(r"\d,\d{1,2}(?!\d)", c)) for c in cells)
    return "," if ger > eng else "."


def table_columns(headers: list[str]) -> dict[str, int]:
    cols: dict[str, int] = {}
    for i, h in enumerate(headers):
        h = norm_text(h)
        for field, rx in TABLE_COLS:
            if field not in cols and rx.search(h):
                cols[field] = i
                break
    return cols


def parse_dd_table(html: str) -> list[dict]:
    """Managers' transactions from tables with one transaction per row (see above). Pure."""
    from bs4 import BeautifulSoup

    try:
        soup = BeautifulSoup(html or "", "lxml")
    except Exception:  # noqa: BLE001 - malformed HTML has no table
        return []
    out: list[dict] = []
    for table in soup.find_all("table"):
        rows = [[norm_text(c.get_text(" ")) for c in tr.find_all(["td", "th"])] for tr in table.find_all("tr")]
        loose = [norm_text(th.get_text(" ")) for th in table.find_all("th") if th.find_parent("tr") is None]
        if loose:  # header cells without a row (<thead><th>..</th></thead>): browsers add the row, lxml does not
            rows.insert(0, loose)
        rows = [r for r in rows if any(r)]
        head_i = next((i for i, r in enumerate(rows[:3]) if len(table_columns(r)) >= 4), None)
        if head_i is None:
            continue
        cols = table_columns(rows[head_i])
        if not ({"date", "person_name", "nature"} <= cols.keys() and ("shares" in cols or "value" in cols)):
            continue
        body = [r for r in rows[head_i + 1:] if len(r) >= len(rows[head_i]) - 1 and len(table_columns(r)) < 4]
        month_first = _table_dates_month_first([r[cols["date"]] for r in body if cols["date"] < len(r)])
        num_cells = [r[cols[f]] for r in body for f in ("price", "shares", "value") if f in cols and cols[f] < len(r)]
        decimal = _table_decimal(num_cells)
        cur_default = "EUR" if re.search(r"€|\beur\b|euro", " ".join(rows[head_i]), re.I) else None

        def cell(r, f, cols=cols):
            return r[cols[f]] if f in cols and cols[f] < len(r) else ""

        for r in body:
            d = _table_date(cell(r, "date"), month_first)
            person = norm_text(re.sub(r"^(?:[^:]{2,60}:\s+)?", "", cell(r, "person_name")) if ":" in cell(r, "person_name") else cell(r, "person_name"))
            nature = cell(r, "nature") or None
            if not (d and person and nature) or len(person) > 150 or not re.search(r"[A-Za-zÄÖÜäöüß]{2}", person):
                continue
            if d < MAR_START:
                continue  # older rows were notified under § 15a WpHG, not MAR Art. 19 (as which they would be stored)
            shares = parse_num(re.sub(r"[A-Za-z€$£]", "", cell(r, "shares")), decimal) if cell(r, "shares") else None
            price = parse_num(re.sub(r"[A-Za-z€$£]", "", cell(r, "price")), decimal) if cell(r, "price") else None
            value = parse_num(re.sub(r"[A-Za-z€$£]", "", cell(r, "value")), decimal) if cell(r, "value") else None
            if shares is not None and price is not None and value is not None:
                if abs(shares * price - value) > max(1.0, 0.02 * abs(value)):
                    continue  # columns misread: no row rather than a wrong one
            elif shares is not None and price is not None:
                value = shares * price
            elif value is not None and price:
                shares = round(value / price, 4)
            if shares is None:
                continue  # a volume without a quantity (and price) is a summary, not a transaction; the notices are read instead
            m = re.search(r"\b([A-Z]{3})\b", f"{cell(r, 'price')} {cell(r, 'value')}")
            rest = norm_text(re.sub(r"\d{1,2}[./]\d{1,2}[./]\d{4}|\d{4}-\d{2}-\d{2}", "", cell(r, "date")))
            venue = rest if rest and not re.search(r"\d", rest) else None  # "Xetra", not the rest of a written-out date
            code, ad = nature_code(nature)
            instrument = cell(r, "instrument") or None
            isin = ISIN_RE.search(instrument or "")
            out.append({"instrument": instrument, "isin": isin.group(1) if isin else None, "nature": nature[:200],
                        "currency": m.group(1) if m and m.group(1) in ("EUR", "USD", "CHF", "GBP") else cur_default,
                        "price": price, "value": value, "shares": shares, "transaction_date": d,
                        "venue": venue[:120] if venue else None, "code": code, "acquired_disposed": ad,
                        "is_derivative": bool(DERIVATIVE_RE.search(f"{instrument or ''} {nature}")),
                        "person_name": person, "position": cell(r, "position") or None, "closely_associated_with": None,
                        "amendment": False, "issuer_name": None, "issuer_lei": None, "from_table": True})
    return out


# ── finding notice pages on an issuer website ───────────────────────────────

HREF_RE = re.compile(r"<a\b[^>]*?href\s*=\s*[\"']([^\"'#]+)[\"'][^>]*>(.*?)</a>", re.I | re.S)
DD_WORDS = re.compile(r"managers?\W{0,8}s?\W{0,3}transactions?|directors?\W{0,8}s?\W{0,3}dealings?|eigengesch(ae|ä)fte|"
                      r"managers-transactions|directors-dealings|director-dealings|mar[\s_-]?19\b|art(ikel|icle)?\.?\s*19\s*MAR", re.I)
VR_WORDS = re.compile(r"voting[\s_-]?rights?[\s_-]*(announcement|notification|notice|release)s?|stimmrechts?mitteilungen?|"
                      r"stimmrechtsmeldungen|major[\s_-]?holdings|notifications?[\s_-]of[\s_-]voting[\s_-]rights|"
                      r"voting-rights|reporting-of-voting-rights|§\s*40\s*(abs\.?|para\.?)?\s*1?\s*WpHG|"
                      r"sec\.\s*40\s*para\.\s*1\s*WpHG|^voting rights$", re.I)
IR_WORDS = re.compile(r"investor|/ir[/.]|^ir$|investoren|/ir$", re.I)
SOCIAL = re.compile(r"facebook\.|twitter\.|x\.com|linkedin\.|xing\.|whatsapp|instagram\.|youtube\.|mailto:|javascript:|tel:", re.I)
DOC_TEXT = re.compile(r"to the report|read the announcement|zur vollständigen nachricht|zur meldung|mehr erfahren|read more|"
                      r"weiterlesen|more|details?|ansehen|view|download|pdf|meldung|mitteilung|notification|announcement|"
                      r"release|veröffentlichung|kauf|verkauf|purchase|sale|wphg|\d{1,2}[./]\d{1,2}[./]\d{2,4}", re.I)
LANGUAGE = re.compile(r"\s*(de|en|deutsch|english|englisch|german|ger|eng|sprache wechseln|\"sprache wechseln\")\s*", re.I)
NOTICE_WORDS = re.compile(r"wphg|stimmrecht|voting|dealing|managers?\W?\s?transaction|eigengesch|mar[\s_-]?19|art\.?\s?19|"
                          r"notification|mitteilung|meldung|announcement", re.I)
NOT_NOTICE = re.compile(r"closed[\s_-]?periods?|notification[\s_-]form|formular|template|muster|policy|guideline|richtlinie|"
                        r"datenschutz|privacy|insider[\s_-]?list|blank", re.I)


def links(html: str, base: str) -> list[tuple[str, str]]:
    out = []
    for href, label in HREF_RE.findall(html or ""):
        href = href.strip().replace("&amp;", "&")
        if SOCIAL.search(href):
            continue
        t = norm_text(re.sub(r"<[^>]+>", " ", label)).replace("&amp;", "&").replace("&#39;", "'").replace("&#039;", "'")
        try:
            out.append((urllib.parse.urljoin(base, href), t))
        except ValueError:
            continue
    return out


def site(url: str) -> str:
    """Registrable part of the host (last two labels; three for co.uk-style hosts)."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    parts = host.split(".")
    n = 3 if len(parts) >= 3 and parts[-2] in ("co", "com", "ac", "or", "ne") and len(parts[-1]) == 2 else 2
    return ".".join(parts[-n:])


def same_site(a: str, b: str) -> bool:
    return site(a) == site(b)


def is_pdf(url: str) -> bool:
    return urllib.parse.urlsplit(url).path.lower().endswith(".pdf")


def listing_candidates(html: str, base: str, home: str) -> dict[str, list[str]]:
    """Links to managers'-transactions (dd) and voting-rights (vr) pages on the issuer's own site."""
    found: dict[str, list[str]] = {"dd": [], "vr": []}
    for u, t in links(html, base):
        if not same_site(u, home) or is_pdf(u) or NOT_NOTICE.search(u):
            continue
        key = u.split("#")[0]
        for kind, rx in (("dd", DD_WORDS), ("vr", VR_WORDS)):
            if (rx.search(t) or rx.search(urllib.parse.unquote(urllib.parse.urlsplit(u).path))) and key not in found[kind]:
                found[kind].append(key)
    return found


def ir_pages(html: str, base: str, home: str, limit: int = 3) -> list[str]:
    out: list[str] = []
    for u, t in links(html, base):
        if same_site(u, home) and not is_pdf(u) and (IR_WORDS.search(t) or IR_WORDS.search(urllib.parse.urlsplit(u).path)):
            u = u.split("#")[0]
            if u not in out:
                out.append(u)
    # shortest paths first: the IR landing page rather than a deep page that mentions investors
    out.sort(key=lambda x: (len(urllib.parse.urlsplit(x).path.strip("/").split("/")), len(x)))
    return out[:limit]


def doc_links(html: str, base: str, kind: str, nav: set[str], listings: set[str]) -> list[str]:
    """Links on a listing page that lead to single notices: PDFs or detail pages, newest (= first) first."""
    rx = DD_WORDS if kind == "dd" else VR_WORDS
    base_path = urllib.parse.urlsplit(base).path.rstrip("/")
    out: list[str] = []
    for u, t in links(html, base):
        u = u.split("#")[0]
        if u in nav or u in listings or u.rstrip("/") == base.rstrip("/") or NOT_NOTICE.search(u + " " + t):
            continue
        path = urllib.parse.unquote(urllib.parse.urlsplit(u).path)
        if LANGUAGE.fullmatch(t or ""):
            continue  # the same list in the other language
        if is_pdf(u):
            ok = bool(rx.search(t) or rx.search(path) or NOTICE_WORDS.search(t) or NOTICE_WORDS.search(path))
        else:
            if not same_site(u, base):
                continue
            under = path.startswith(base_path + "/") and len(path) > len(base_path) + 1
            ok = bool(under or re.search(r"/detail|/node/\d+|/news/|/meldung|/mitteilung|/announcement", path, re.I) and DOC_TEXT.search(t)
                      or (rx.search(path) and path.rstrip("/") != base_path))
            if ok and re.search(r"[?&](year|page|jahr|p)=|/page/\d+|/(en|de)/?$", u, re.I):
                ok = False
        if ok and u not in out:
            out.append(u)
    return out


# ── AFM (Netherlands) registers ──────────────────────────────────────────────

def afm_mar19_xml(raw: bytes) -> list[dict]:
    """AFM register 'Transacties leidinggevenden (MAR 19)' XML export: one dict per notification."""
    out = []
    root = ET.fromstring(raw)
    for v in root.iter("vermelding"):
        if v.find("meldingid") is None:
            continue
        g = lambda tag, v=v: (v.findtext(tag) or "").strip() or None  # noqa: E731
        d = None
        if g("transactiedatum"):
            try:
                d = datetime.strptime(g("transactiedatum").split(" ")[0], "%m/%d/%Y").date()
            except ValueError:
                d = parse_date(g("transactiedatum"))
        out.append({"id": g("meldingid"), "transaction_date": d, "issuer_name": g("uitgevendeinstelling"),
                    "person_name": g("meldingsplichtige"), "closely_associated_with": g("nauwgelieerdaan"),
                    "position": g("functie"), "issuer_lei": g("lei")})
    return out


_F = r"((?:(?!Instrument type).)*?)"  # a field value never runs into the next row
_AFM_ROW = re.compile(
    r"Instrument type\s*(?P<instrument>" + _F[1:-1] + r")\s*ISIN\s*(?P<isin>[A-Z]{2}[A-Z0-9]{9}[0-9])?\s*Transaction category\s*"
    r"(?P<category>" + _F[1:-1] + r")\s*Transaction type\s*(?P<type>" + _F[1:-1] + r")\s*(?:Stock option program\s*(?P<option>"
    + _F[1:-1] + r")\s*)?Trading place\s*(?P<venue>" + _F[1:-1] + r")\s*Price\s*(?P<price>\d[\d.,]*)\s*Quantity\s*"
    r"(?P<qty>\d[\d.,]*)\s*Unit\s*(?P<unit>[A-Z]{3}|%)?")
_AFM_HEADER = re.compile(r"Instrument type\s+ISIN\s+Transaction category\s+Transaction type\s+(?:Stock option program\s+)?"
                         r"Trading place\s+Price\s+Quantity\s+Unit\s*")


def afm_mar19_detail(html: str) -> list[dict]:
    """Transactions on an AFM MAR 19 detail page (values in Dutch, decimal comma)."""
    t = norm_text(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html or "")))
    i = t.find("Transactions Instrument type")
    j = t.find("Aggregated information", i)
    sec = t[i: j if j > 0 else len(t)] if i >= 0 else ""
    sec = _AFM_HEADER.sub(" ", sec)
    out = []
    for m in _AFM_ROW.finditer(sec):
        nature = f"{m['type']} ({m['category']})" if m["category"] else m["type"]
        code, _ = nature_code(m["type"])
        ad = "A" if re.search(r"verwerving|acqui", m["category"] or "", re.I) else "D" if re.search(r"vervreemding|dispos", m["category"] or "", re.I) else None
        price, qty = parse_num(m["price"], ","), parse_num(m["qty"], ",")
        out.append({"instrument": m["instrument"] or None, "isin": m["isin"], "nature": nature, "code": code, "acquired_disposed": ad,
                    "price": price, "shares": qty, "value": price * qty if price is not None and qty is not None else None,
                    "currency": m["unit"] if m["unit"] and m["unit"] != "%" else None, "venue": (m["venue"] or None),
                    "is_derivative": bool(DERIVATIVE_RE.search(m["instrument"] or "")) or (m["option"] or "").lower().startswith(("ja", "yes"))})
    return out


def afm_substantial_csv(text: str) -> list[dict]:
    """AFM register 'Substantiële deelnemingen' CSV export: one dict per notification (issuer, holder, date).

    The export repeats each notification once per holding line and per percentage kind (Kapitaalbelang = capital,
    Stemrecht = voting rights); the percentage columns are the notification totals."""
    rows = csv.reader(io.StringIO(text), delimiter=";", quotechar='"')
    header = next(rows, None)
    if not header:
        return []
    ix = {h.strip(): i for i, h in enumerate(header)}

    def col(r, name):
        i = ix.get(name)
        return r[i].strip() if i is not None and i < len(r) else ""

    real_d = next((h for h in ix if h.startswith("Rechtstreeks re")), None)
    real_i = next((h for h in ix if h.startswith("Middellijk re")), None)
    out: dict[tuple, dict] = {}
    for r in rows:
        kind = col(r, "Soort aandeel procentuele verdeling")
        if kind not in ("Stemrecht", "Kapitaalbelang"):
            continue
        d = parse_date(col(r, "Datum meldingsplicht"))
        issuer, holder = col(r, "Uitgevende instelling"), col(r, "Meldingsplichtige")
        if not (d and issuer and holder):
            continue
        k = (d, issuer, holder)
        rec = out.setdefault(k, {"threshold_date": d, "issuer_name": issuer, "holder_name": holder, "holder_seat": col(r, "Plaats") or None,
                                 "voting_rights_pct": None, "instruments_pct": None, "total_pct": None, "capital_pct": None})
        total = parse_pct(col(r, "Totale deelneming"))
        if kind == "Kapitaalbelang":
            rec["capital_pct"] = total
        else:
            rec["total_pct"] = total
            rd, ri = parse_pct(col(r, real_d)) if real_d else None, parse_pct(col(r, real_i)) if real_i else None
            pd_, pi = parse_pct(col(r, "Rechtstreeks potentieel")), parse_pct(col(r, "Middellijk potentieel"))
            if rd is not None or ri is not None:
                rec["voting_rights_pct"] = round((rd or 0) + (ri or 0), 5)
            if pd_ is not None or pi is not None:
                rec["instruments_pct"] = round((pd_ or 0) + (pi or 0), 5)
    return [r for r in out.values() if r["total_pct"] is not None or r["capital_pct"] is not None]


def with_previous(recs: list[dict]) -> list[dict]:
    """Previous total per (issuer, holder) from the holder's earlier notification in the same register."""
    last: dict[tuple, dict] = {}
    for r in sorted(recs, key=lambda x: x["threshold_date"]):
        k = (name_key(r["issuer_name"]), name_key(r["holder_name"]))
        p = last.get(k)
        r["previous_total_pct"] = p["total_pct"] if p else None
        r["previous_voting_rights_pct"] = p["voting_rights_pct"] if p else None
        last[k] = r
    return recs
