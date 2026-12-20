"""Company-compiled consensus against the figures the company reported later (point in time).

For every consensus value that names a reported metric (consensus_values.metric: revenue, EBIT, EBITDA, net income,
EPS, DPS, capex, free cash flow, net debt) and is dated before the report that first published the figure:

    surprise    = (actual - consensus mean) / |consensus mean|            in %
    abs error   = |actual - consensus mean|                               in currency units (per share for EPS, DPS)
    abs % error = |actual - consensus mean| / |actual|                    in %
    direction   = in line within ±1 % of the consensus, else beat / miss (more is better: revenue, profit, EPS, DPS,
                  free cash flow) or above / below (capex, net debt)

"Actual" is the first published value of the period (all versions in financial_values, the earliest filing), not a
later restatement: the consensus forecast what the company was about to report. A consensus value dated on or after
that report is no forecast and is left out. Of several snapshots before one report, the latest counts in the
aggregates (last_before_report); the others stay visible per company.

Void (not checkable, with the reason): adjusted or underlying measures (they cannot be recomputed from reported
statements), units that are not money (unit cases, %), a currency other than the reported one, no unit and no earlier
figure to read the scale from, and a consensus that differs from the reported figure by more than a factor of
MAX_RATIO (another definition or a unit the page did not state). Pending: the period is not reported yet.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime

from app.accuracy import RULE_VERSION

METRIC_CODES: dict[str, tuple[str, ...]] = {
    "revenue": ("revenue",),
    "ebit": ("ebit", "operating_income"),
    "ebitda": ("ebitda",),
    "net_income": ("net_income_parent", "net_income"),
    "eps": ("eps_diluted", "eps_basic"),
    "dps": ("dividends_per_share",),
    "capex": ("capex_total", "capex"),
    "fcf": ("free_cash_flow",),
    "net_debt": ("net_debt",),
}
PER_SHARE = {"eps", "dps"}
HIGHER_IS_BETTER = {"revenue", "ebit", "ebitda", "net_income", "eps", "dps", "fcf"}
INLINE_BAND = 0.01      # |surprise| up to 1 % of the consensus: in line
MAX_RATIO = 5.0         # consensus and actual further apart than this factor: another definition or unit
PERIOD_SHARE = {"FY": 1.0, "Q1": 0.25, "Q2": 0.25, "Q3": 0.25, "Q4": 0.25, "H1": 0.5, "H2": 0.5, "9M": 0.75}

_L, _R = r"(?<![A-Za-zÄÖÜäöü])", r"(?![A-Za-zÄÖÜäöü])"
ADJUSTED = re.compile(_L + r"(adj\.?|adjusted|bereinigt\w*|underlying|core|recurring|organic|organisch\w*|pro[ -]?forma|"
                      r"normali[sz]ed|comparable|vergleichbar\w*|clean|operativ\w*|pre[ -]ppa|before special items|"
                      r"vor sondereinfl\w*|excl\.?|excluding|ohne|non[- ]?gaap|ifrs ?16 adj\w*)" + _R, re.I)
NOT_A_VALUE = re.compile(r"no\.? ?of (est|analyst)|number of (analysts|estimates)|anzahl|# ?est", re.I)
NON_MONEY = re.compile(r"unit cases|tonn|barrel|" + _L + r"(boe|employees|mitarbeiter|stores|shops)" + _R + r"|%", re.I)
SCALES = ((re.compile(_L + r"(bn|bln|billions?|mrd\.?|milliarden?)" + _R, re.I), 1e9),
          (re.compile(_L + r"(m|mn|mio\.?|mill\.?|millions?|millionen)" + _R, re.I), 1e6),
          (re.compile(_L + r"(k|thousands?|tsd\.?|teur|t€)" + _R, re.I), 1e3))
MINOR = re.compile(_L + r"(p|pence|cents?|ct)" + _R, re.I)
CURRENCY_WORDS = ((re.compile(r"€|" + _L + r"(eur|euro)" + _R, re.I), {"EUR"}),
                  (re.compile(r"£|" + _L + r"gbp" + _R, re.I), {"GBP"}),
                  (re.compile(r"\$|" + _L + r"usd" + _R, re.I), {"USD", "CAD", "AUD", "NZD", "HKD", "SGD"}),
                  (re.compile(_L + r"chf" + _R, re.I), {"CHF"}),
                  (re.compile(_L + r"(sek|dkk|nok)" + _R, re.I), {"SEK", "DKK", "NOK"}),
                  (re.compile(r"¥|" + _L + r"jpy" + _R, re.I), {"JPY"}))
MINOR_CURRENCIES = {"GBP", "ZAR", "ILS"}   # quoted in pence / cents / agorot on their home market


def _text(unit: str | None, label: str | None) -> str:
    """The unit and the parenthesised parts of the label ("Revenue (£m)"): where a page states the unit."""
    return " ".join([unit or "", *re.findall(r"\(([^)]*)\)", label or "")])


def currencies_named(unit: str | None, label: str | None) -> set[str] | None:
    """Currencies the unit text names (None: none named)."""
    t = _text(unit, label)
    out: set[str] = set()
    for rx, cur in CURRENCY_WORDS:
        if rx.search(t):
            out |= cur
    return out or None


def scale_from_text(unit: str | None, label: str | None, per_share: bool) -> tuple[float | None, str | None]:
    """(factor, basis) from the stated unit: 1e9 / 1e6 / 1e3 for amounts, 0.01 for pence or cents per share."""
    t = _text(unit, label)
    if per_share:
        if "GBp" in t or "GBX" in t.upper() or MINOR.search(t):
            return 0.01, "unit"
        return 1.0, "per_share"
    for rx, s in SCALES:
        if rx.search(t):
            return s, "unit"
    return None, None


def scale_from_prior(mean: float, prior: float | None) -> float | None:
    """The power of 1000 that brings the consensus within a factor of 10 of the latest figure published before the
    consensus date (no look-ahead: only figures known on that day)."""
    if not prior or not mean:
        return None
    best = min((1.0, 1e3, 1e6, 1e9), key=lambda s: abs(math.log10(abs(mean * s) / abs(prior))))
    r = abs(mean * best) / abs(prior)
    return best if 0.1 <= r <= 10 else None


def direction(metric: str, surprise: float) -> str:
    if abs(surprise) <= INLINE_BAND:
        return "inline"
    if metric in HIGHER_IS_BETTER:
        return "beat" if surprise > 0 else "miss"
    return "above" if surprise > 0 else "below"


def overdue(fiscal_year: int, today: date) -> bool:
    """A fiscal year without a reported figure after the end of the following calendar year: a gap, not pending."""
    return today > date(fiscal_year + 1, 12, 31)


def resolve(v: dict, first: dict | None, prior: float | None, today: date) -> dict | None:
    """One consensus value against the first published figure. Pure.

    v: metric, label, unit, mean, fiscal_year, period, as_of (date). first: value, currency, reported_on (date),
    filing_id, code, or None when the period has no figure yet. prior: the latest full-year figure of the same metric
    published on or before as_of (for the scale), already scaled to the period. None: no forecast (dated on or after
    the report)."""
    if first and v["as_of"] and v["as_of"] >= first["reported_on"]:
        return None
    out = {"status": "pending", "void_reason": None, "scale": None, "scale_basis": None, "consensus_mean": None,
           "actual": None, "currency": None, "reported_on": None, "report_filing_id": None, "line_item_code": None,
           "surprise_pct": None, "abs_error": None, "abs_pct_error": None, "direction": None}
    m, label, unit = v["metric"], v["label"] or "", v["unit"]

    def void(why: str) -> dict:
        return {**out, "status": "void", "void_reason": why}

    if NOT_A_VALUE.search(label):
        return void("not an estimate (count of analysts)")
    if v["mean"] is None:
        return void("no consensus mean")
    if ADJUSTED.search(label):
        return void("adjusted measure: cannot be recomputed from reported figures")
    if unit and NON_MONEY.search(unit):
        return void(f"unit '{unit}' is not an amount of money")
    per_share = m in PER_SHARE
    scale, basis = scale_from_text(unit, label, per_share)
    if scale is None:
        scale = scale_from_prior(float(v["mean"]), prior)
        basis = "prior_year" if scale else None
    if first is None:
        if overdue(v["fiscal_year"], today):
            return void("no reported figure for this period in the database")
        return {**out, "scale": scale, "scale_basis": basis,
                "consensus_mean": float(v["mean"]) * scale if scale else None}
    out.update(actual=first["value"], currency=first["currency"], reported_on=first["reported_on"],
               report_filing_id=first.get("filing_id"), line_item_code=first.get("code"))
    named = currencies_named(unit, label)
    if named and first["currency"] and first["currency"] not in named:
        return void(f"consensus in another currency than the reported figures ({first['currency']})")
    if scale is None:
        return void("unit not stated and no earlier figure to read the scale from")
    mean = float(v["mean"]) * scale
    a = first["value"]
    if mean == 0:
        return void("consensus is zero")
    ratio = abs(mean) / abs(a) if a else math.inf
    if (per_share and basis == "per_share" and (first["currency"] or "") in MINOR_CURRENCIES and 50 <= ratio <= 200):
        mean, scale, basis = mean / 100, scale / 100, "minor_unit"       # pence quoted without saying so
        ratio = abs(mean) / abs(a)
    out.update(scale=scale, scale_basis=basis, consensus_mean=mean)
    if not (1 / MAX_RATIO <= ratio <= MAX_RATIO):
        return void(f"consensus and reported figure differ by more than a factor of {MAX_RATIO:g}: another definition or unit")
    s = (a - mean) / abs(mean)
    out.update(status="resolved", surprise_pct=s * 100, abs_error=abs(a - mean),
               abs_pct_error=abs(a - mean) / abs(a) * 100 if a else None, direction=direction(m, s))
    return out


# ───────────────────────── database ─────────────────────────

def codes_for(metric: str, label: str | None) -> tuple[str, ...]:
    codes = METRIC_CODES[metric]
    if metric == "eps" and "basic" in (label or "").lower():
        return ("eps_basic", "eps_diluted")
    return codes


def _day(ts) -> date | None:
    return ts.date() if isinstance(ts, datetime) else ts


def first_published(conn, cid: str, codes: tuple[str, ...], fy: int, period: str) -> dict | None:
    """The first published value of the period: the earliest filing among all versions (current and superseded) of the
    first code in preference order that has one."""
    rows = conn.execute(
        """select fv.line_item_code as code, fv.value::float8 as value, fv.currency, f.released_at, f.id::text as filing_id
           from financial_values fv join filings f on f.id = fv.source_filing_id
           where fv.company_id = %s and fv.line_item_code = any(%s) and fv.fiscal_year = %s and fv.fiscal_period = %s
             and fv.consolidation = 'consolidated' and not (fv.qc_flags && array['other_basis', 'implausible']::text[])
           order by f.released_at, fv.known_from""", (cid, list(codes), fy, period)).fetchall()
    for c in codes:
        r = next((r for r in rows if r["code"] == c), None)
        if r:
            return {"value": r["value"], "currency": (r["currency"] or "").strip() or None, "reported_on": _day(r["released_at"]),
                    "filing_id": r["filing_id"], "code": c}
    return None


def prior_value(conn, cid: str, codes: tuple[str, ...], before: date | None, period: str) -> float | None:
    """The latest full-year figure published on or before `before`, scaled to the period (a quarter is a quarter of it)."""
    if before is None:
        return None
    r = conn.execute(
        """select fv.value::float8 as value from financial_values fv join filings f on f.id = fv.source_filing_id
           where fv.company_id = %s and fv.line_item_code = any(%s) and fv.fiscal_period = 'FY'
             and fv.consolidation = 'consolidated' and f.released_at::date <= %s and fv.value <> 0
           order by f.released_at desc limit 1""", (cid, list(codes), before)).fetchone()
    return r["value"] * PERIOD_SHARE.get(period, 1.0) if r else None


COLS = ("snapshot_id", "label", "fiscal_year", "period", "company_id", "metric", "as_of", "consensus_mean", "n_analysts",
        "scale", "scale_basis", "line_item_code", "actual", "currency", "reported_on", "report_filing_id", "surprise_pct",
        "abs_error", "abs_pct_error", "direction", "status", "void_reason", "last_before_report", "recorded_before_report",
        "rule_version")


def mark_last(rows: list[dict]) -> None:
    """Per (metric, fiscal year, period): the latest snapshot before the report counts (resolved before void before
    pending, then more analysts); the others are kept with last_before_report false."""
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        r["last_before_report"] = False
        groups.setdefault((r["metric"], r["fiscal_year"], r["period"]), []).append(r)
    rank = {"resolved": 2, "void": 1, "pending": 0}
    for g in groups.values():
        best = max(g, key=lambda r: (r["as_of"] or date.min, rank[r["status"]], r["n_analysts"] or 0, r["label"]))
        best["last_before_report"] = True


def run_company(conn, cid: str, snaps: list[dict], today: date) -> dict:
    """Recompute every consensus value of one company (delete and insert in one transaction)."""
    cache: dict[tuple, dict | None] = {}
    rows: list[dict] = []
    for s in snaps:
        as_of = s["as_of"] or _day(s["retrieved_at"])
        vals = conn.execute(
            """select metric, label, fiscal_year, period, unit, mean, n from consensus_values
               where snapshot_id = %s and metric = any(%s)""", (s["id"], list(METRIC_CODES))).fetchall()
        for v in vals:
            codes = codes_for(v["metric"], v["label"])
            key = (codes, v["fiscal_year"], v["period"])
            if key not in cache:
                cache[key] = first_published(conn, cid, codes, v["fiscal_year"], v["period"])
            res = resolve({**v, "as_of": as_of}, cache[key], prior_value(conn, cid, codes, as_of, v["period"]), today)
            if res is None:
                continue
            rec = _day(s["retrieved_at"])
            rows.append({**res, "snapshot_id": s["id"], "label": v["label"], "fiscal_year": v["fiscal_year"], "period": v["period"],
                         "company_id": cid, "metric": v["metric"], "as_of": as_of, "n_analysts": v["n"] or s["n_analysts"],
                         "recorded_before_report": (rec < res["reported_on"]) if rec and res["reported_on"] else None,
                         "rule_version": RULE_VERSION})
    mark_last(rows)
    conn.execute("delete from accuracy_consensus where company_id = %s", (cid,))
    if rows:
        with conn.cursor() as cur:
            cur.executemany(f"insert into accuracy_consensus ({', '.join(COLS)}) values ({', '.join(['%s'] * len(COLS))}) "
                            "on conflict do nothing", [tuple(r[c] for c in COLS) for r in rows])
    st = {"rows": len(rows)}
    for r in rows:
        st[r["status"]] = st.get(r["status"], 0) + 1
    return st


def run(conn, today: date | None = None, slug: str | None = None) -> dict:
    today = today or date.today()
    snaps = conn.execute(
        """select s.id::text as id, s.company_id::text as company_id, s.as_of, s.retrieved_at, s.n_analysts
           from consensus_snapshots s join companies c on c.id = s.company_id
           where (%s::text is null or c.slug = %s) order by s.company_id, s.as_of""", (slug, slug)).fetchall()
    by_company: dict[str, list[dict]] = {}
    for s in snaps:
        by_company.setdefault(s["company_id"], []).append(s)
    total: dict[str, int] = {"companies": len(by_company)}
    for cid, ss in by_company.items():
        for k, n in run_company(conn, cid, ss, today).items():
            total[k] = total.get(k, 0) + n
        conn.commit()
    return total
