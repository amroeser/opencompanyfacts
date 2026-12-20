"""Latin letters to ASCII without a new dependency: German umlauts as ae/oe/ue and ß as ss, letters that Unicode does
not decompose (Ł, Ø, Æ, Œ, Đ, Þ, ı ...) by a small table, every other accent by NFKD decomposition (é -> e)."""
from __future__ import annotations

import unicodedata

GERMAN = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss", "ẞ": "SS"}
# letters without a canonical decomposition into base letter + accent
EXTRA = {"Ł": "L", "ł": "l", "Ø": "O", "ø": "o", "Đ": "D", "đ": "d", "Ð": "D", "ð": "d", "Þ": "Th", "þ": "th",
         "Æ": "AE", "æ": "ae", "Œ": "OE", "œ": "oe", "ı": "i", "Ħ": "H", "ħ": "h", "Ŧ": "T", "ŧ": "t", "ŋ": "ng", "Ŋ": "NG",
         "ĸ": "k", "ſ": "s", "Ŀ": "L", "ŀ": "l", "“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "–": "-", "—": "-"}


def ascii_fold(s: str, german: bool = True) -> str:
    """s in ASCII: 'Deutsche Börse' -> 'Deutsche Boerse' (german=False: 'Deutsche Borse'), 'Łódź' -> 'Lodz'."""
    table = {**EXTRA, **GERMAN} if german else EXTRA
    out = "".join(table.get(ch, ch) for ch in s)
    out = unicodedata.normalize("NFKD", out)
    return "".join(ch for ch in out if ord(ch) < 128 and not unicodedata.combining(ch))
