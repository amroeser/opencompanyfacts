"""Language of the PDF report: German (default) or English. Set once per report by app.report_pdf.worker.make (contextvar, so a
report made in one thread never changes another). Every user-visible sentence of the report is written as L("deutsch", "english")
and is chosen when it is rendered; tables made at import time hold both texts as pairs and are resolved with T(pair).
Numbers follow the language: 1.234,5 and 12,3 % in German, 1,234.5 and 12.3% in English."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

LANG: ContextVar[str] = ContextVar("report_language", default="de")


def lang() -> str:
    return LANG.get()


def is_en() -> bool:
    return LANG.get() == "en"


def L(de: str, en: str) -> str:  # noqa: N802 - short on purpose, used in every sentence
    return en if LANG.get() == "en" else de


def T(pair: tuple[str, str] | str) -> str:  # noqa: N802
    """A (German, English) pair of a table made at import time; a plain string (a name) is returned as it is."""
    return pair if isinstance(pair, str) else pair[1] if LANG.get() == "en" else pair[0]


@contextmanager
def language(code: str | None):
    from app.i18n import API_LANG  # texts the shared modules write (app.i18n.tl) follow the report's language too
    code = "en" if code == "en" else "de"
    tok, api_tok = LANG.set(code), API_LANG.set(code)
    try:
        yield
    finally:
        LANG.reset(tok)
        API_LANG.reset(api_tok)


MONTHS = {"de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November", "Dezember"],
          "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]}


def na() -> str:
    return L("n. v.", "n/a")


def num(x: float, digits: int = 1) -> str:
    """1234.5 -> 1.234,5 (German) or 1,234.5 (English); a minus sign, never -0."""
    s = f"{x:,.{digits}f}"
    if not is_en():
        s = s.replace(",", "_").replace(".", ",").replace("_", ".")
    return s.replace("-", "−") if float(f"{x:.{digits}f}") != 0 else s.replace("-", "")


def million(cur: str) -> str:
    """The unit after an amount in millions: '1.466 Mio. EUR' / '1,466 m EUR'."""
    return L(f"Mio. {cur}", f"m {cur}").strip()


_EN = {"the", "and", "of", "is", "are", "with", "which", "this", "that", "for", "from", "has", "its", "their", "on", "to", "in", "by", "will", "our", "we"}
_DE = {"und", "der", "die", "das", "ist", "sind", "nicht", "mit", "für", "wird", "werden", "eine", "einen", "des", "dem", "zur", "zum", "auf", "von", "bei"}


def foreign(text: str) -> bool:
    """True when a title or a sentence from a source is in the other language than the report (function words decide)."""
    import re
    w = re.findall(r"[a-zäöüß]+", (text or "").lower())
    en, de = sum(x in _EN for x in w), sum(x in _DE for x in w)
    return en > de and en >= 1 if LANG.get() == "de" else de > en and de >= 1


def cite(text: str) -> str:
    """A text in the other language is shown as what it is: a quoted original, not a sentence of the report."""
    return (f"„{text}“" if LANG.get() == "de" else f"“{text}”") if foreign(text) and not text.startswith(("„", "“", '"')) else text


def cut(text: str, n: int) -> str:
    """At most n characters, ended at a word with an ellipsis instead of in the middle of one."""
    text = " ".join((text or "").split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(",;:-–") + " …"
