"""Normalisation for sanctions screening: names, legal forms, identifiers (LEI, ISIN, IMO, register and tax numbers) and
countries. Pure functions (tested); the word lists are our own, written for this module.
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

# ───────────────────────── names ─────────────────────────

# legal-form phrases removed before the words are compared (longest first, folded spelling)
LEGAL_PHRASES = sorted([
    "public joint stock company", "open joint stock company", "closed joint stock company", "joint stock company",
    "limited liability company", "limited liability partnership", "limited partnership", "public limited company",
    "private limited company", "company limited", "aktiengesellschaft", "gesellschaft mit beschrankter haftung",
    "kommanditgesellschaft auf aktien", "societe anonyme", "societe par actions simplifiee", "sociedad anonima",
    "societa per azioni", "naamloze vennootschap", "besloten vennootschap", "obshchestvo s ogranichennoy otvetstvennostyu",
    "obshchestvo s ogranichennoi otvetstvennostyu", "aktsionernoe obshchestvo", "publichnoe aktsionernoe obshchestvo",
    "otkrytoe aktsionernoe obshchestvo", "zakrytoe aktsionernoe obshchestvo", "free zone establishment", "free zone company",
], key=len, reverse=True)
LEGAL_TOKENS = frozenset("""
ag gmbh mbh kg kgaa se sa sas sarl spa srl bv nv ab asa oy oyj plc ltd limited llc llp lp inc incorporated corp
corporation co company cie pte pty bhd sdn tbk jsc ojsc cjsc pjsc pao oao zao ooo ao tov fzco fze fzc fzllc dmcc kft zrt nyrt
doo dd ad eood ood sro uab sia ou aps sl slu sae saog saoc wll lda ltda cv sab sapi ulc gbr ug ek ev pllc
""".split())
STOP_TOKENS = frozenset("the and und of de der die das du la le et des del y".split())
# words that identify nothing on their own: a name made only of these (after legal forms) is never a hint
GENERIC_TOKENS = frozenset("""
group holding holdings international national global general trading trade industries industrial industry services service
company bank capital investment investments finance financial energy technologies technology systems solutions management
partners enterprise enterprises corporation commercial import export development resources united first new world
consulting logistics shipping marine oil gas petroleum steel mining construction engineering products asset assets
securities one fund funds advisors advisers equity insurance credit trust tech associates ventures bancorp bancshares
""".split())
_NON_WORD = re.compile("[^0-9a-z" + chr(0x80) + "-" + chr(0x10FFFF) + "]+")


def fold(s: str | None) -> str:
    """Lower case without accents; '&' as 'and'; every other non-alphanumeric character becomes a space."""
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).casefold().replace("ß", "ss").replace("&", " and ")
    s = re.sub(r"(?<=\b[a-z])\.(?=[a-z]\b)", "", s)            # s.a. -> sa, l.l.c. -> llc
    s = _NON_WORD.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def is_latin(s: str | None) -> bool:
    """True when at least 80 % of the letters are Latin (lists also carry Cyrillic, Arabic and Chinese spellings)."""
    letters = [c for c in unicodedata.normalize("NFKD", s or "") if c.isalpha()]
    return bool(letters) and sum(1 for c in letters if c.isascii()) >= 0.8 * len(letters)


def name_tokens(s: str | None) -> list[str]:
    """The words that carry a name: folded, without legal forms and stop words. A name made only of such words keeps them."""
    f = fold(s)
    raw = f.split()
    for p in LEGAL_PHRASES:
        f = re.sub(rf"(?:^|\s){re.escape(p)}(?=\s|$)", " ", f)
    toks = [t for t in f.split() if t not in LEGAL_TOKENS and t not in STOP_TOKENS]
    return toks or [t for t in raw if t not in STOP_TOKENS] or raw


def core(s: str | None) -> str:
    return " ".join(name_tokens(s))


def similarity(a: str, b: str) -> float:
    """Similarity of two cores (0..1): the better of the plain and the word-order-free comparison."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    plain = SequenceMatcher(None, a, b, autojunk=False).ratio()
    sa, sb = " ".join(sorted(a.split())), " ".join(sorted(b.split()))
    return max(plain, 1.0 if sa == sb else SequenceMatcher(None, sa, sb, autojunk=False).ratio())


def generic(tokens: list[str]) -> bool:
    """A name that identifies nothing: no word left, every word generic, or one short word."""
    if not tokens or all(t in GENERIC_TOKENS for t in tokens):
        return True
    return len(tokens) == 1 and len(tokens[0]) < 5


def acronym_only(tokens: list[str]) -> bool:
    """One distinctive word of at most three letters next to generic ones ('VTB Bank', 'MSD Capital'): many firms share
    such names, so only the same words without a country conflict make a hint."""
    own = [t for t in tokens if t not in GENERIC_TOKENS]
    return len(own) == 1 and len(own[0]) <= 3


# ───────────────────────── identifiers ─────────────────────────

def _alnum(s: str | None) -> str:
    return re.sub(r"[^0-9A-Z]", "", (s or "").upper())


def _digits_of(s: str) -> str:
    return "".join(str(int(c, 36)) for c in s)


def lei_valid(s: str | None) -> bool:
    """ISO 17442: 20 characters, the last two are ISO 7064 MOD 97-10 check digits."""
    v = _alnum(s)
    return bool(re.fullmatch(r"[0-9A-Z]{18}[0-9]{2}", v)) and int(_digits_of(v)) % 97 == 1


def isin_valid(s: str | None) -> bool:
    """ISO 6166: country prefix, nine characters, Luhn check digit over the letters as numbers."""
    v = _alnum(s)
    if not re.fullmatch(r"[A-Z]{2}[0-9A-Z]{9}[0-9]", v):
        return False
    digits = _digits_of(v[:-1])
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 == 0 else 1)
        total += n - 9 if n > 9 else n
    return (10 - total % 10) % 10 == int(v[-1])


def imo_valid(s: str | None) -> bool:
    """IMO ship number: seven digits, the last is the check digit (weights 7..2)."""
    v = re.sub(r"\D", "", s or "")
    return len(v) == 7 and sum(int(v[i]) * (7 - i) for i in range(6)) % 10 == int(v[6])


def find_leis(text: str | None) -> list[str]:
    """Every valid LEI written in a free text (remarks, other information)."""
    return sorted({m for m in re.findall(r"\b[0-9A-Z]{18}[0-9]{2}\b", (text or "").upper()) if lei_valid(m)})


# label of an identifier in a list -> scheme; the first rule that fits wins (checked in this order)
SCHEME_RULES = [
    ("lei", re.compile(r"legal entity (?:number|identifier)|\blei\b", re.I)),
    ("isin", re.compile(r"\bisin\b", re.I)),
    ("imo", re.compile(r"\bimo\b|vessel registration identification", re.I)),
    ("swift", re.compile(r"swift|\bbic\b", re.I)),
    ("passport", re.compile(r"passport", re.I)),
    ("national_id", re.compile(r"national id|identification number|cedula|c\.u\.r\.p|d\.n\.i|birth cert|^id$|national identifier", re.I)),
    ("taxid", re.compile(r"\btax\b|taxid|fiscal|\bvat\b|v\.a\.t|euvat|\binn\b|r\.f\.c|\bnit\b|\bruc\b", re.I)),
    ("regnum", re.compile(r"regist|regnumber|company (?:number|no)|commercial|chamber of commerce|business number|"
                          r"unified social credit|uscc|ogrn|c\.r\. no|trade licen|folio mercantil|matricula|economic register|"
                          r"central registration|public registration|business registration", re.I)),
]


def scheme_of(label: str | None) -> str | None:
    for scheme, rx in SCHEME_RULES:
        if rx.search(label or ""):
            return scheme
    return None


def id_value(scheme: str, value: str | None) -> str | None:
    """The comparable form of an identifier value, or None when it is not one (a LEI with a wrong check digit)."""
    v = _alnum(value)
    if not v:
        return None
    if scheme == "lei":
        return v if lei_valid(v) else None
    if scheme == "isin":
        return v if isin_valid(v) else None
    if scheme == "imo":
        d = re.sub(r"\D", "", value or "")
        return d if imo_valid(d) else None
    if scheme == "swift":
        return v if re.fullmatch(r"[A-Z]{6}[0-9A-Z]{2}(?:[0-9A-Z]{3})?", v) else None
    return v if len(v) >= 4 else None


def uk_company_number(value: str | None) -> str | None:
    """Companies House number in its stored form (eight characters: '06527449', 'SC123456')."""
    v = _alnum(value)
    if re.fullmatch(r"[0-9]{5,8}", v):
        return v.zfill(8)
    return v if re.fullmatch(r"[A-Z]{2}[0-9]{6}", v) else None


def id_key(scheme: str, value: str | None, country: str | None = None) -> str | None:
    """The key two records must share for a hard match: 'lei:…', 'isin:…', 'imo:…', 'swift:…', 'regnum:GB:…',
    'taxid:RU:…'. Register and tax numbers only count together with their country."""
    v = id_value(scheme, value)
    if not v:
        return None
    if scheme in ("lei", "isin", "imo"):
        return f"{scheme}:{v}"
    if scheme == "swift":
        return f"swift:{v[:8]}"
    if scheme in ("regnum", "taxid") and country:
        if scheme == "regnum" and country == "GB":
            v = uk_company_number(v) or v
        return f"{scheme}:{country}:{v}"
    return None


# ───────────────────────── countries ─────────────────────────

# spellings in the lists that differ from the names in our countries table (folded), written for this module
COUNTRY_ALIASES = {
    "russia": "RU", "russian federation": "RU", "iran": "IR", "iran islamic republic of": "IR", "north korea": "KP",
    "korea north": "KP", "dprk": "KP", "democratic people s republic of korea": "KP", "korea democratic people s republic of": "KP",
    "south korea": "KR", "korea south": "KR", "republic of korea": "KR", "korea republic of": "KR", "syria": "SY",
    "syrian arab republic": "SY", "burma": "MM", "myanmar": "MM", "united kingdom": "GB", "uk": "GB", "great britain": "GB",
    "england": "GB", "scotland": "GB", "united states": "US", "usa": "US", "united states of america": "US",
    "uae": "AE", "united arab emirates": "AE", "turkey": "TR", "turkiye": "TR", "czech republic": "CZ", "crimea": "UA",
    "hong kong": "HK", "macau": "MO", "macao": "MO", "taiwan": "TW",
    "palestinian territories": "PS", "palestine": "PS", "west bank": "PS", "gaza strip": "PS", "gaza": "PS", "kosovo": "XK",
    "democratic republic of the congo": "CD", "congo democratic republic of the": "CD", "congo democratic republic": "CD",
    "republic of the congo": "CG", "congo": "CG", "ivory coast": "CI", "cote d ivoire": "CI", "laos": "LA",
    "moldova": "MD", "vietnam": "VN", "viet nam": "VN", "bolivia": "BO", "tanzania": "TZ", "china": "CN", "prc": "CN",
    "people s republic of china": "CN", "china people s republic of": "CN", "belarus": "BY", "netherlands": "NL",
    "venezuela": "VE", "venezuela bolivarian republic of": "VE", "libya": "LY", "lebanon": "LB",
    "cuba": "CU", "germany": "DE", "switzerland": "CH", "india": "IN", "pakistan": "PK", "afghanistan": "AF", "iraq": "IQ",
    "yemen": "YE", "sudan": "SD", "south sudan": "SS", "somalia": "SO", "mali": "ML", "nicaragua": "NI", "eritrea": "ER",
    "brunei": "BN", "cape verde": "CV", "swaziland": "SZ", "eswatini": "SZ", "micronesia": "FM", "vatican": "VA",
    "russian": "RU", "iranian": "IR", "syrian": "SY", "belarusian": "BY", "chinese": "CN", "north korean": "KP",
    "british": "GB", "american": "US", "german": "DE", "ukrainian": "UA", "turkish": "TR", "emirati": "AE",
}


# two-letter codes that are not ISO 3166 alpha-2 but common in lists and registers: UK (ISO: GB), EL (EU code for Greece)
CODE_ALIASES = {"UK": "GB", "EL": "GR"}


def iso2(code: str | None) -> str | None:
    """A two-letter country code in ISO 3166 alpha-2 form, upper case: 'uk' -> 'GB', 'de' -> 'DE'. Pure."""
    c = (code or "").strip().upper()
    return CODE_ALIASES.get(c, c) or None


class Countries:
    """Country name -> ISO 3166 alpha-2 code, from the countries table plus COUNTRY_ALIASES."""

    def __init__(self, rows: list[tuple[str, str]] | None = None):
        self.by_name: dict[str, str] = {}
        self.codes: set[str] = set()
        for code, name in rows or []:
            self.codes.add(code.strip().upper())
            self.by_name[fold(name)] = code.strip().upper()
        self.by_name.update(COUNTRY_ALIASES)
        self.codes.update(COUNTRY_ALIASES.values())

    def code(self, value: str | None) -> str | None:
        v = (value or "").strip()
        if not v:
            return None
        if re.fullmatch(r"[A-Za-z]{2}", v):
            return iso2(v)
        f = fold(v)
        if f in self.by_name:
            return self.by_name[f]
        g = re.sub(r"^the ", "", re.sub(r"\b(?:occupied|region of)\b", " ", f)).strip()
        return self.by_name.get(re.sub(r"\s+", " ", g))

    def codes_of(self, values) -> list[str]:
        return sorted({c for c in (self.code(v) for v in values or []) if c})
