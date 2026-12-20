"""Dated capital market recommendations (IDW FAUB market risk premium, version of IDW S 1), selected by the valuation date.

The numbers live in capital_market.json with the date, the official page and what was checked there. Nothing is a constant in
the code: a report for an earlier date uses the recommendation of that date."""
from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path

FILE = Path(__file__).with_name("capital_market.json")


@lru_cache(maxsize=1)
def _data() -> dict:
    return json.loads(FILE.read_text(encoding="utf-8"))


def _pick(rows: list[dict], on: date | None) -> dict:
    d = (on or date.today()).isoformat()
    known = [r for r in sorted(rows, key=lambda r: r["from"]) if r["from"] <= d]
    if not known:
        raise LookupError(f"no recommendation stored for {d}")
    return dict(known[-1])


def faub_mrp(on: date | None = None) -> dict:
    return _pick(_data()["faub_mrp"], on)


def mrp(on: date | None = None, after_tax: bool = True) -> float:
    """Middle of the range that applied on the date."""
    lo, hi = faub_mrp(on)["after_personal_tax" if after_tax else "before_personal_tax"]
    return (lo + hi) / 2


def idw_s1(on: date | None = None) -> dict:
    return _pick(_data()["idw_s1"], on)


def minimum_tax(on: date | None = None) -> dict | None:
    m = _data()["minimum_tax"]
    return m if (on or date.today()).isoformat() >= m["from"] else None
