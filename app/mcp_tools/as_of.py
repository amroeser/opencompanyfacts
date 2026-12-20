"""As-of fields of point-in-time MCP tools: as_of, data_as_of, formula_version.

    as_of            the point in time the caller asked for (ISO date); null = the latest data
    data_as_of       the newest date of the data the answer is built from (a publication, price or snapshot date)
    formula_version  the version of the computation behind the figures, "<name>-<hash>": the hash is taken over the
                     source of the code that computes them, so it changes by itself whenever that code changes
                     (no version number to forget to bump); null for tools that only pass data through

A tool may fill the three fields itself (get_financials, compare_companies, get_xbrl_facts know them exactly). For the
other point-in-time tools ErgonomicsMiddleware fills what is missing from POINT_IN_TIME: data_as_of is the newest ISO
date found under the listed keys of the result. Pure, apart from reading the formula sources once per process.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

from app.mcp_tools.errors import v1_error

APP = Path(__file__).resolve().parent.parent
_DATE = re.compile(r"^(\d{4}-\d{2}-\d{2})")
MAX_NODES = 20_000

# keys whose values say how current a piece of data is, newest wins
DATE_KEYS = ("data_as_of", "as_of", "known_from", "released_at", "released", "filed_on", "filing_date", "price_date",
             "last_close_date", "position_date", "snapshot_date", "published_at", "date", "period_end", "computed_at",
             "retrieved_at", "valuation_date")


@dataclass(frozen=True)
class PointInTime:
    formula: str | None = None              # formula name; its sources are FORMULAS[formula]
    keys: tuple[str, ...] = DATE_KEYS       # where data_as_of is looked for


# the code each computed figure comes from (paths below app/); a change in any of these files gives a new formula_version
FORMULAS: dict[str, tuple[str, ...]] = {
    "financials": ("financials", "routers/financials.py"),
    "scores": ("scores",),
    "analysis": ("analysis",),
    "valuation": ("valuation",),
    "dss": ("dss",),
    "red_flags": ("red_flags.py",),
    "market": ("prices/market_job.py", "routers/market.py"),
    "banks": ("banks",),
}

POINT_IN_TIME: dict[str, PointInTime] = {
    "get_financials": PointInTime("financials"),
    "compare_companies": PointInTime("financials"),
    "get_xbrl_facts": PointInTime(None),
    "get_company_scores": PointInTime("scores"),
    "get_market_data": PointInTime("market"),
    "get_ownership": PointInTime(None),
    "get_esg": PointInTime(None),
    "get_reported_kpis": PointInTime(None),
    "get_macro_series": PointInTime(None),
    "get_fair_value_history": PointInTime("analysis"),
    "reverse_dcf": PointInTime("analysis"),
    "analyse_cash_flows": PointInTime("analysis"),
    "value_company_dcf": PointInTime("analysis"),
    "valuation_workbench": PointInTime("valuation"),
    "idw_base_rate": PointInTime("valuation"),
    "sector_monitor": PointInTime("valuation"),
    "decision_support": PointInTime("dss"),
    "get_red_flags": PointInTime("red_flags"),
    "get_company_consensus": PointInTime(None),
    "get_short_positions": PointInTime(None),
    "get_company_estimates": PointInTime(None),
    "get_company_guidance": PointInTime(None),
    "get_qualitative_analysis": PointInTime(None),
    "compare_bank_capital": PointInTime("banks"),
    "get_company_supply_chain": PointInTime(None),
}


def _files(rel: str) -> list[Path]:
    p = APP / rel
    if p.is_dir():
        return sorted(x for x in p.rglob("*.py") if "__pycache__" not in x.parts)
    return [p] if p.is_file() else []


@cache
def formula_version(name: str | None) -> str | None:
    """"<name>-<10 hex>" over the formula's source files; None when the formula has no code here (e.g. a slim image)."""
    if not name:
        return None
    h = hashlib.sha256()
    found = False
    for rel in FORMULAS[name]:
        for f in _files(rel):
            found = True
            h.update(f.relative_to(APP).as_posix().encode())
            h.update(f.read_bytes())
    return f"{name}-{h.hexdigest()[:10]}" if found else None


def newest_date(value: Any, keys: tuple[str, ...] = DATE_KEYS, today: date | None = None) -> str | None:
    """The newest ISO date (YYYY-MM-DD) under any of keys, anywhere in value; dates after today are ignored (an
    announced report date is not data). Bounded walk."""
    limit = (today or datetime.now(UTC).date()).isoformat()
    wanted, best, stack, seen = set(keys), None, [value], 0
    while stack and seen < MAX_NODES:
        v = stack.pop()
        seen += 1
        if isinstance(v, dict):
            for k, x in v.items():
                if k in wanted and isinstance(x, str):
                    m = _DATE.match(x)
                    if m and m.group(1) <= limit and (best is None or m.group(1) > best):
                        best = m.group(1)
                elif isinstance(x, dict | list):
                    stack.append(x)
        elif isinstance(v, list):
            stack.extend(x for x in v if isinstance(x, dict | list))
    return best


def parse_as_of(value: str | None, today: date | None = None) -> tuple[str | None, dict | None]:
    """(ISO date or None, None) for a valid as_of, else (None, v1 error dict). Date-times are cut to their UTC date."""
    if value is None or not str(value).strip():
        return None, None
    s = str(value).strip()
    try:
        if "T" in s or " " in s:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            d = (dt.astimezone(UTC) if dt.tzinfo else dt).date()
        else:
            d = date.fromisoformat(s)
    except ValueError:
        return None, v1_error("invalid_as_of", f"as_of must be an ISO date such as 2024-03-31, not {s[:40]!r}.")
    if d > (today or datetime.now(UTC).date()):
        return None, v1_error("as_of_in_future", f"as_of {d.isoformat()} is in the future; omit it for the latest data.")
    return d.isoformat(), None


def fill(tool: str, result: dict, arguments: dict) -> dict:
    """The as-of fields of a point-in-time tool's result, filled where the tool left them empty. Other tools and
    error results are returned unchanged."""
    spec = POINT_IN_TIME.get(tool)
    if spec is None or not isinstance(result, dict) or result.get("error"):
        return result
    out = dict(result)
    if out.get("as_of") is None:
        out["as_of"] = arguments.get("as_of") if isinstance(arguments.get("as_of"), str) else None
    if out.get("data_as_of") is None:
        out["data_as_of"] = newest_date({k: v for k, v in out.items() if k not in ("as_of", "data_as_of")}, spec.keys)
    if out.get("formula_version") is None:
        out["formula_version"] = formula_version(spec.formula)
    return out
