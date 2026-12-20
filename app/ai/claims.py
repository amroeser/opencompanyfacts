"""Citation gate for AI answers: a sentence that states a number or quotes a source must be backed by a block it cites.

The AI features get numbered context blocks ([F1] figures and facts, [P1] filing passages; app.ai.grounding). This
module checks the answer sentence by sentence, deterministically and without another AI call:

- a *claim* is a sentence with a number that matters (amounts, decimals, percentages, anything with a scale word;
  years and small counts without a unit are not claims) or with a quotation of at least three words;
- a number is *supported* when a cited block holds the same value at the precision it was written with (rounding as
  analysts do is accepted, a changed digit is not), at any usual scale ("4.8 billion" = 4,812,000,000) and in German
  or English notation ("1.234,5" = "1,234.5"; "1.234" and "1,234" are read both ways). A percentage is supported as
  well by a share or change computed from two cited values ("derived");
- a quotation is *supported* when its words appear in a cited block in that order (case, quotation marks, dashes,
  hyphenation at line ends and whitespace normalised; an ellipsis may skip text).

Per claim sentence the result is one status:
  ok          every number and quotation found in a cited block
  derived     found only as a share or change of two cited values
  miscited    found, but only in blocks the sentence does not cite           -> marked
  uncited     found in a block, but the sentence cites none                  -> marked
  unsupported in no block at all (or citing ids that do not exist)           -> removed (or marked)

The check is about presence, not meaning: a number that is in the cited block but describes something else passes.
"""
from __future__ import annotations

import re
import unicodedata

from app.ai.grounding import SCALES
from app.i18n import tl

CITE_RE = re.compile(r"\[((?:F|P)\d+(?:\s*[,;]\s*(?:F|P)\d+)*)\]")
# digits with group separators (comma, dot, apostrophe, no-break and thin spaces) and decimals; not inside words or ids
NUM_RE = re.compile(r"(?<![\w.,−-])([-+−]?)(\d{1,3}(?:[.,'   ]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?!\d|[.,]\d)")
SCALE_AFTER = re.compile(r"[\s  ]*(?:(?:EUR|USD|GBP|CHF|JPY|€|\$|£)[\s ]*)?"
                         r"(thousand|million|millions|mn|mio\.?|m|billion|billions|bn|b|trillion|tn|tsd\.?|tausend|millionen|milliarden|mrd\.?|billionen|bio\.?)(?![\w])",
                         re.I)
PCT_AFTER = re.compile(r"[\s  ]*(%|prozentpunkte|prozent|percentage points?|per ?cent|percent|pp\b|pkt\b)", re.I)
QUOTE_RE = re.compile(r"[“„\"«»]([^“”„\"«»\n]{8,600})[”“\"»«]")
ELLIPSIS_RE = re.compile(r"\s*(?:…|\.\.\.|\[…\]|\[\.\.\.\]|\(…\)|\(\.\.\.\))\s*")
# words before a full stop that do not end a sentence (German and English)
ABBR = {"mio", "mrd", "tsd", "bio", "ca", "bzw", "vgl", "z.b", "u.a", "d.h", "inkl", "exkl", "zzgl", "abzgl", "nr", "s", "p", "pp",
        "no", "fig", "abb", "approx", "e.g", "i.e", "vs", "etc", "inc", "corp", "co", "ltd", "st", "dr", "mr", "mrs", "ms", "prof",
        "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct", "okt", "nov", "dec", "dez", "usw", "bspw", "ggf",
        "evtl", "rd", "mill", "gj", "ff", "f", "art", "abs", "u.s", "resp", "max", "min", "durchschn", "geschäftsj"}
LIST_PREFIX = re.compile(r"^(\s*(?:[-*•]|\d{1,2}[.)]|#{1,6})\s+)")
MAX_DERIVED_VALUES = 80


# ───────────── numbers ─────────────

def candidates(token: str) -> list[tuple[float, int]]:
    """Every reading of a written number as (value, decimals): German and English notation.

    "1.234,5" -> 1234.5; "1,234.5" -> 1234.5; "12,5" -> 12.5; "1.234" and "1,234" -> 1234 or 1.234 (both kept: the
    notation alone does not tell); "1.234.567" -> 1234567; "1 234" with a no-break or thin space -> 1234."""
    s = token.strip().lstrip("+-−")
    for ch in ("'", " ", " ", " "):
        s = s.replace(ch, "")
    if not s:
        return []
    dot, comma = "." in s, "," in s
    try:
        if dot and comma:
            dec = "." if s.rfind(".") > s.rfind(",") else ","
            whole, frac = s.replace("," if dec == "." else ".", "").split(dec)
            return [(float(f"{whole}.{frac}"), len(frac))]
        sep = "." if dot else "," if comma else None
        if sep is None:
            return [(float(s), 0)]
        parts = s.split(sep)
        if len(parts) > 2:
            return [(float("".join(parts)), 0)] if all(len(p) == 3 for p in parts[1:]) else []
        head, tail = parts
        if len(tail) == 3 and head not in ("0", "") and len(head) <= 3:
            return [(float(head + tail), 0), (float(f"{head}.{tail}"), 3)]
        return [(float(f"{head}.{tail}"), len(tail))]
    except ValueError:
        return []


def _scale_after(text: str, end: int) -> float | None:
    m = SCALE_AFTER.match(text, end)
    if not m:
        return None
    word = m.group(1).lower()
    if word == "m" and text[m.end(1):m.end(1) + 1] in ("²", "³", "2", "3"):
        return None  # m², m³: units, not millions
    return SCALES.get(word) or {"tausend": 1e3}.get(word)


def values_in(text: str) -> list[float]:
    """Every value a block can stand for: each reading of each number, and the number times its scale word."""
    out: list[float] = []
    for m in NUM_RE.finditer(text):
        sc = _scale_after(text, m.end())
        for v, _ in candidates(m.group(2)):
            out.append(v)
            if sc:
                out.append(v * sc)
    return out


def _claim_numbers(sentence: str) -> list[dict]:
    """The numbers of a sentence that make it a claim, with their readings, scale and percent sign."""
    body = CITE_RE.sub(" ", sentence)
    out = []
    for m in NUM_RE.finditer(body):
        reads = candidates(m.group(2))
        if not reads:
            continue
        scale = _scale_after(body, m.end())
        pct = bool(PCT_AFTER.match(body, m.end()))
        v0, d0 = reads[0]
        is_year = d0 == 0 and 1900 <= v0 <= 2100 and len(reads) == 1 and not scale and not pct
        small = d0 == 0 and abs(v0) < 13 and len(reads) == 1 and not scale and not pct
        if is_year or small:
            continue
        out.append({"text": m.group(0).strip(), "reads": reads, "scale": scale, "pct": pct})
    return out


def _hit(num: dict, vals: list[float]) -> bool:
    """A written number equals a value within half a unit of its last digit, at its scale (or any usual scale)."""
    scales = (num["scale"],) if num["scale"] else (1.0, 1e3, 1e6, 1e9, 1e12)
    for x, dec in num["reads"]:
        tol = 0.5 * 10 ** -dec + 1e-9
        for c in vals:
            cands = (abs(c), abs(c) * 100) if num["pct"] else (abs(c),)
            for cv in cands:
                if any(abs(abs(x) - cv / s) <= tol for s in scales):
                    return True
    return False


def _derived(num: dict, vals: list[float]) -> bool:
    """A percentage that is a share (a / b) or a change (a / b - 1) of two cited values."""
    if not num["pct"]:
        return False
    vs = [v for v in dict.fromkeys(abs(v) for v in vals) if v][:MAX_DERIVED_VALUES]
    ds = []
    for i, a in enumerate(vs):
        for j, b in enumerate(vs):
            if i != j:
                ds.append(a / b * 100)
                ds.append((a / b - 1) * 100)
    return _hit({**num, "pct": False, "scale": 1.0}, ds)


# ───────────── quotations ─────────────

def normalise(text: str) -> str:
    """Text for comparing words: NFKC, case folded, one kind of quotation mark and dash, hyphenation at line ends and soft
    hyphens removed, whitespace collapsed."""
    s = unicodedata.normalize("NFKC", text).replace("­", "")
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)
    s = s.translate(str.maketrans({"‘": "'", "’": "'", "‚": "'", "′": "'", "–": "-", "—": "-",
                                   "−": "-", "“": '"', "”": '"', "„": '"', "«": '"', "»": '"'}))
    return re.sub(r"\s+", " ", s).strip().casefold()


def _quotes(sentence: str) -> list[str]:
    return [q.strip() for q in QUOTE_RE.findall(sentence) if len(q.split()) >= 3]


def _quote_in(quote: str, text: str) -> bool:
    parts = [normalise(p).strip(" .,;:") for p in ELLIPSIS_RE.split(quote)]
    parts = [p for p in parts if p]
    hay, at = normalise(text), 0
    for p in parts:
        i = hay.find(p, at)
        if i < 0:
            return False
        at = i + len(p)
    return bool(parts)


# ───────────── sentences ─────────────

def _split_line(line: str) -> list[str]:
    """Sentences of one line; the separating spaces stay at the end of each piece, so "".join() gives the line back."""
    pieces, start = [], 0
    for m in re.finditer(r"[.!?]+[\"”“»')\]]*(\s+)", line):
        before = line[start:m.start()]
        word = re.search(r"([\w.]+)$", before)
        nxt = line[m.end():m.end() + 1]
        w = (word.group(1) if word else "").lower().rstrip(".")
        if w in ABBR or (len(w) == 1 and w.isalpha()) or (nxt and (nxt.islower() or nxt.isdigit())):
            continue
        pieces.append(line[start:m.end()])
        start = m.end()
    if start < len(line):
        pieces.append(line[start:])
    return pieces


def cited_ids(sentence: str) -> list[str]:
    return list(dict.fromkeys(i for g in CITE_RE.findall(sentence) for i in re.split(r"\s*[,;]\s*", g)))


def assess(sentence: str, blocks: dict[str, str], block_vals: dict[str, list[float]] | None = None) -> dict | None:
    """Status of one sentence against the blocks (id -> text), or None when it states no number and no quotation."""
    nums, quotes = _claim_numbers(sentence), _quotes(sentence)
    if not nums and not quotes:
        return None
    vals = block_vals if block_vals is not None else {k: values_in(t) for k, t in blocks.items()}
    cited = cited_ids(sentence)
    known = [c for c in cited if c in blocks]
    cited_vals = [v for c in known for v in vals[c]]
    items, worst = [], "ok"
    rank = {"ok": 0, "derived": 1, "uncited": 2, "miscited": 2, "unsupported": 3}
    for n in nums:
        if known and _hit(n, cited_vals):
            st, by = "ok", known
        elif known and _derived(n, cited_vals):
            st, by = "derived", known
        else:
            by = [k for k in blocks if _hit(n, vals[k])]
            st = ("miscited" if known else "uncited") if by else "unsupported"
        items.append({"kind": "number", "text": n["text"], "status": st, "supported_by": by})
        worst = st if rank[st] > rank[worst] else worst
    for q in quotes:
        if known and any(_quote_in(q, blocks[c]) for c in known):
            st, by = "ok", [c for c in known if _quote_in(q, blocks[c])]
        else:
            by = [k for k, t in blocks.items() if _quote_in(q, t)]
            st = ("miscited" if known else "uncited") if by else "unsupported"
        items.append({"kind": "quote", "text": q[:200], "status": st, "supported_by": by})
        worst = st if rank[st] > rank[worst] else worst
    return {"sentence": sentence.strip(), "status": worst, "cited": cited, "unknown_citations": [c for c in cited if c not in blocks],
            "items": items}


def marker() -> str:
    return tl("[⚠ not backed by the cited source]", "[⚠ nicht durch die zitierte Quelle belegt]")


def gate(answer: str, blocks: dict[str, str], unsupported: str = "remove", weak: str = "mark") -> dict:
    """Checks every sentence of an answer; returns the gated text and the verdict per claim sentence.

    unsupported: "remove" (default) or "mark" for sentences whose claim is in no block; weak: "mark" (default) or
    "keep" for miscited and uncited ones. Lines, paragraphs and list markers are kept; a line left empty is dropped."""
    vals = {k: values_in(t) for k, t in blocks.items()}
    out_lines, claims, removed, marked = [], [], [], []
    for line in answer.split("\n"):
        pm = LIST_PREFIX.match(line)
        prefix, rest = (pm.group(1), line[pm.end():]) if pm else ("", line)
        kept, had = [], bool(rest.strip())
        for piece in _split_line(rest):
            a = assess(piece, blocks, vals)
            if a is None or a["status"] in ("ok", "derived"):
                if a:
                    claims.append(a)
                kept.append(piece)
                continue
            claims.append(a)
            if a["status"] == "unsupported" and unsupported == "remove":
                removed.append(a["sentence"])
                continue
            if a["status"] == "unsupported" or weak == "mark":
                body, ws = piece.rstrip(), piece[len(piece.rstrip()):]
                kept.append(f"{body} {marker()}{ws}")
                marked.append(a["sentence"])
            else:
                kept.append(piece)
        text = "".join(kept).rstrip()
        if had and not text.strip():
            continue  # every sentence of the line was removed
        out_lines.append(prefix + text if text or not had else text)
    gated = re.sub(r"\n{3,}", "\n\n", "\n".join(out_lines)).strip()
    count = {s: sum(1 for c in claims if c["status"] == s) for s in ("ok", "derived", "miscited", "uncited", "unsupported")}
    return {"text": gated, "claims": claims, "removed_sentences": removed, "marked_sentences": marked,
            "summary": {"claims": len(claims), **count, "removed": len(removed), "marked": len(marked)}}
