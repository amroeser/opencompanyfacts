"""AI report text as it goes into a report: without the model's notes to the reviewer, with the gap phrase in the report's language.

A revising model sometimes answers with its working notes around the text ("**Hinweis zur Überarbeitung** … ---", "--- Änderungen: …",
"--- *Hinweis:* Die Block-IDs …"). Those notes sit before or after a Markdown rule (---) and start with a note word; such a part is cut.
A part between rules that does not start with a note word stays (only the rule goes). Used when a text is written and again when a
stored text is read, so reports made before this cleaning come out clean too.
"""
from __future__ import annotations

import re

GAP = {"de": "nicht in den Quellen", "en": "not in the sources"}
_RULE = re.compile(r"^\s*(?:-{3,}\s*(.*)|\*{3,}\s*|_{3,}\s*)$")     # "--- Hinweis: …" is a rule and a note in one line
_NOTE = re.compile(r"^[\s*_#>-]*(?:Hinweise?|Anmerkung(?:en)?|Änderungen|Änderung|Überarbeitung|Revision|Reviewer|Notes?|Changes|"
                   r"Remarks?|Kommentar)\b", re.I)


def strip_notes(text: str) -> str:
    parts: list[list[str]] = [[]]
    for line in (text or "").replace("\r", "").split("\n"):
        m = _RULE.match(line)
        if m:
            parts.append([m.group(1)] if m.group(1) else [])
        else:
            parts[-1].append(line)
    if len(parts) == 1:
        return (text or "").strip()        # no rule: nothing marks a note, the text stays as it is
    keep = []
    for p in parts:
        first = next((x for x in p if x.strip()), "")
        if first and not _NOTE.match(first):
            keep.append("\n".join(p).strip("\n"))
    return "\n\n".join(x for x in keep if x.strip()).strip()


def localise_gaps(text: str, lang: str | None) -> str:
    """The model writes the English gap phrase into German text as it was told to: here it becomes German."""
    if lang != "de":
        return text
    return re.sub(r"(?i)\bnot (?:found )?in the sources\b", GAP["de"], text or "")


def clean_section(text: str | None, lang: str | None) -> str:
    return localise_gaps(strip_notes(text or ""), lang)


def language_of(text: str | None) -> str:
    """'de', 'en' or 'other' (too little text to tell)."""
    from app.qualitative.text import language
    return language(text or "")


# labels of the facts the valuation workbench gave AI texts before they took the report model's numbers (report_pipeline._facts_from_workbench)
WORKBENCH_LABELS = ("WACC", "DCF entity", "DCF flow to equity", "IDW S 1 Ertragswert", "Economic profit", "Peer group", "Forecast (model)")
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ„\"(\[*])")
_ROW = re.compile(r"^\s*(?:\||[-*•]\s|\d+[.)]\s)")


def workbench_ids(citations: list[dict] | None) -> set[str]:
    """Ids of the citations that point at a workbench figure: its labels and its peer multiples ("Peer EV/EBIT", not the plain "Peer")."""
    return {c["id"] for c in citations or [] if c.get("id") and (c.get("label") in WORKBENCH_LABELS or str(c.get("label") or "").startswith("Peer "))}


_BACKREF = re.compile(r"^[*_„\"(]*(?:Diese[mnrs]?|Dies|Damit|Daher|Deshalb|Dadurch|Das|Sie|Er|Es|These|This|That|Those|They|It|Hence|Therefore)\b")
_MARK = re.compile(r"\[[FP]\d+\]")


def drop_cited(text: str, ids: set[str]) -> str:
    """The text without the sentences, list items and table rows that cite one of ids ([F3]). A mark covers the unmarked sentences
    right before it (the model often marks a statement only at its end), and a sentence that opens by pointing back ("Diesen Werten",
    "This") goes with a dropped sentence right before it."""
    if not ids or not text:
        return text
    hit = re.compile(r"\[(?:" + "|".join(re.escape(i) for i in sorted(ids)) + r")\]")
    out = []
    for line in text.split("\n"):
        if not hit.search(line):
            out.append(line)
            continue
        if _ROW.match(line):
            continue
        kept, pending, dropped = [], [], False
        for x in _SENT.split(line):
            if dropped and _BACKREF.match(x):
                pending = []
                continue
            pending.append(x)
            if _MARK.search(x):
                dropped = bool(hit.search(x))
                if not dropped:
                    kept += pending
                pending = []
        kept += pending
        line = " ".join(kept).strip()
        if line:
            out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
