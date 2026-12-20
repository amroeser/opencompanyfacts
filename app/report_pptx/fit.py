"""Text size without installed fonts: advance widths (per 1000) of the two theme fonts, measured once and stored in widths.json."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

SLACK = {"Calibri": 1.015, "Cambria": 1.06, "Arial": 1.025, "Georgia": 1.02}      # PowerPoint sets Cambria figures up to five percent wider than the plain advance widths
LINE = {"Calibri": 1.22, "Cambria": 1.172, "Arial": 1.15, "Georgia": 1.175}


@lru_cache
def widths() -> dict:
    return json.loads((Path(__file__).parent / "widths.json").read_text("utf-8"))


@lru_cache(maxsize=60000)
def width(text: str, font: str, size: float, bold: bool = False) -> float:
    """Points."""
    w = widths()[font + ("-Bold" if bold else "")]
    return sum(w.get(c, 900) for c in text) * size / 1000 * SLACK[font]


@lru_cache(maxsize=60000)
def lines(text: str, font: str, size: float, box: float, bold: bool = False) -> int:
    n = 0
    for para in text.split("\n"):
        n, cur = n + 1, ""
        for word in para.split(" "):
            t = f"{cur} {word}" if cur else word
            if cur and width(t, font, size, bold) > box:
                n, cur = n + 1, word
            else:
                cur = t
            while width(cur, font, size, bold) > box and len(cur) > 1:      # a word longer than the line is broken
                n, cur = n + 1, cur[int(len(cur) * box / width(cur, font, size, bold)):]
    return n


def height(paras: list[tuple[str, float, bool]], font: str, box: float, after: float = 0.0, spacing: float = 1.0) -> float:
    """Points for paragraphs of (text, size, bold)."""
    return sum(lines(t, font, s, box, b) * s * LINE[font] * spacing for t, s, b in paras) + after * max(0, len(paras) - 1)


def wide_word(text: str, font: str, size: float, box: float, bold: bool = False) -> bool:
    return any(width(w, font, size, bold) > box for w in text.split())
