"""Public track record: how often the consensus, the companies' own guidance and Open Company Facts' signals were right.

Three kinds of check, each fixed before the outcome is known and redone by a rule a reader can repeat
(docs/methods/accuracy.md):

- consensus (app.accuracy.consensus): every company-compiled consensus value dated before the report that first
  published the figure, against that first-published figure: surprise in %, absolute error, beat / miss / in line;
- guidance (app.accuracy.guidance): the outcome of app.guidance.evaluate for every outlook statement published before
  the figures it describes (met, beat, missed);
- signals (app.accuracy.signals): own signals with a rule fixed when the signal is recorded ("a share whose
  point-in-time fair value is at least 25 % above its price beats its benchmark index over the next 12 months"),
  resolved after the horizon as yes / no / void.

Aggregates show a share only from MIN_N resolved cases on, with a Wilson score interval; below that only the counts.
A void case (the outcome could not be measured fairly: no price at the end, no benchmark level) is neither a hit nor a
miss, and the share of voids is published next to the hits.
"""
from __future__ import annotations

import calendar
import math
from datetime import date

RULE_VERSION = "v1"
MIN_N = 30            # below this many resolved cases no percentage is shown, only the counts
Z95 = 1.959964        # two-sided 95 % normal quantile for the Wilson interval


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """Wilson score interval for k successes in n trials (None for n = 0). Stays inside [0, 1] and is sensible near
    0 and 1, unlike the normal approximation."""
    if n <= 0:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def share(k: int, n: int, min_n: int = MIN_N) -> dict:
    """{k, n, rate, ci_low, ci_high, enough}: the rate and its interval only from min_n cases on."""
    out = {"k": k, "n": n, "rate": None, "ci_low": None, "ci_high": None, "enough": n >= min_n}
    if n >= min_n:
        lo, hi = wilson(k, n)
        out.update(rate=k / n, ci_low=lo, ci_high=hi)
    return out


def median(xs: list[float]) -> float | None:
    s = sorted(x for x in xs if x is not None)
    if not s:
        return None
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def add_months(d: date, months: int) -> date:
    """The same day n months later (the month's last day where that month is shorter: 31 Aug + 6 -> 28/29 Feb)."""
    y, m = divmod(d.month - 1 + months, 12)
    year, month = d.year + y, m + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))
