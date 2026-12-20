"""Match table rows to the KPI catalog (app/kpis/catalog.yaml) under strict rules.

A value is produced only if:
- the row label matches a KPI pattern and none of its exclusions;
- the table has a header column for exactly the filing's fiscal year ("2025", "FY 2025"; split years
  like "2024/25" count for 2025 with lower confidence);
- the row's numeric cells line up with the year columns (same count; or one extra leading small integer
  = a notes reference, lower confidence);
- the cell parses as a number (locale-aware) and the unit is known for the KPI's family
  (row label > header > caption); money needs a currency, physical KPIs a unit;
- the scaled value lies in the KPI's plausible range.
Confidence: 0.9 base; −0.1 split year, −0.1 notes-column alignment, −0.15 unit only from caption/header.
Values below 0.6 are not stored; 0.6–0.79 are shown with "check source".
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import yaml

from app.tables.parse import clean, decimal_hint_of, detect_unit, parse_number, year_of

CATALOG = Path(__file__).resolve().parent / "catalog.yaml"
UNIT_FAMILIES = {"ghg", "energy", "water", "mass"}


@lru_cache(maxsize=1)
def catalog() -> tuple[str, list[dict]]:
    d = yaml.safe_load(CATALOG.read_text())
    kpis = []
    for k in d["kpis"]:
        if k.get("cat") == "segment":
            continue  # needs the segment name as a dimension; not matched in this version
        k = dict(k)
        if "range" in k:  # PyYAML (YAML 1.1) reads "2.0e12" as a string
            k["range"] = [float(x) if x is not None else None for x in k["range"]]
        k["_inc"] = [re.compile(p, re.I) for p in k.get("en", []) + k.get("de", [])]
        k["_exc"] = [re.compile(p, re.I) for p in k.get("exclude", [])]
        k["_ctx"] = [re.compile(p, re.I) for p in k.get("context", [])]
        kpis.append(k)
    return d["version"], kpis


def normalise_label(label: str) -> str:
    s = clean(label)
    s = re.sub(r"\s*(\(\d\)|\d\)|[¹²³⁴⁵*]+)\s*$", "", s)  # footnote markers
    s = re.sub(r"^[\-–•·]\s*", "", s)
    s = re.sub(r"\s*\((in |en )?[^)]*(€|eur|usd|\$|million|mio|thousand|tsd|%|t ?co2|mwh|gwh|m3|m³|fte)[^)]*\)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*(in )?(€|eur|usd|\$) ?(million|mio\.?|m|bn|thousand)\.?$", "", s, flags=re.I)
    return s.strip(" :")


def match_kpi(label: str, context: str = "") -> dict | None:
    lab = normalise_label(label)
    if not lab or len(lab) > 120:
        return None
    for k in catalog()[1]:
        if any(p.search(lab) for p in k["_inc"]) and not any(p.search(lab) for p in k["_exc"]):
            if k["_ctx"] and not any(p.search(context) for p in k["_ctx"]):
                continue
            return k
    return None


def _unit_for(k: dict, label: str, header_text: str, caption: str) -> tuple[dict | None, float]:
    """(unit facts, confidence penalty). None if the unit is not known for the KPI family."""
    fam = k["family"]
    for src, pen in ((label, 0.0), (header_text, 0.15), (caption, 0.15)):
        u = detect_unit(src)
        if not u:
            continue
        if fam == "money" and u.get("family") == "money":
            return {"unit": u["currency"], "scale": u.get("scale", 1.0), "text": u.get("unit_text") or u["currency"]}, pen
        if fam in UNIT_FAMILIES and u.get("family") == fam:
            return {"unit": u["unit"], "scale": u.get("factor", 1.0), "text": u.get("unit_text")}, pen
        if fam == "percent" and (u.get("family") == "percent" or "%" in src):
            return {"unit": "%", "scale": 1.0, "text": "%"}, pen
    # families that need no stated unit
    if fam in ("headcount", "count"):
        unit_name = "count" if fam == "count" else ("FTE" if re.search(r"\bfte\b|vollzeit", label, re.I) else "persons")
        for src, pen in ((label, 0.0), (header_text, 0.1), (caption, 0.1)):  # "(in thousands)", "in Tsd.", "in millions"
            m = re.search(r"\b(?:shares?|employees|persons|units|vehicles|customers|aktien|mitarbeiter)\s+in\s+(thousands?|millions?|tsd\.?|mio\.?)", src, re.I)
            if m:
                return {"unit": unit_name, "scale": 1e6 if m.group(1).lower().startswith("mi") else 1e3, "text": m.group(0)}, pen
            m = re.search(r"\bin (thousands?|tsd\.?|tausend|millions?|mio\.?)\b|\((thousands?|millions?|in tsd\.?|in mio\.?)\)", src, re.I)
            if m and not detect_unit(src).get("currency"):
                return {"unit": unit_name, "scale": 1e6 if "mi" in m.group(0).lower() else 1e3, "text": m.group(0)}, pen
        return {"unit": unit_name, "scale": 1.0, "text": None}, 0.0
    if fam == "ratio":
        return {"unit": "ratio", "scale": 1.0, "text": None}, 0.0
    if fam == "days":
        return {"unit": "days", "scale": 1.0, "text": None}, 0.0
    if fam == "per_share":
        u = detect_unit(label) or detect_unit(header_text) or detect_unit(caption)
        return ({"unit": f"{u['currency']}/share", "scale": 1.0, "text": u.get("unit_text")}, 0.0) if u.get("currency") else (None, 0.0)
    if fam == "percent" and "%" in label:
        return {"unit": "%", "scale": 1.0, "text": "%"}, 0.0
    return None, 0.0


def year_positions(header: list[list[str]]) -> list[tuple[int, bool]]:
    """Years of the header in column order (the row with the most years wins)."""
    best: list[tuple[int, bool]] = []
    for row in header:
        ys = [year_of(c) for c in row]
        ys = [(y, ex) for y, ex in ys if y]
        if len(ys) > len(best):
            best = ys
    return best


# Tables that are not the group's full-year figures: segments, quarters, half-years, discontinued operations
NOT_GROUP_RE = re.compile(
    r"segment|division|sparte|geschäftsbereich|unternehmensbereich|quarter|quartal|\bq[1-4]\b|half[- ]year|halbjahr|\bh[12]\b|"
    r"\b9m\b|nine months|neun monate|discontinued|aufgegebene", re.I)
# A change / delta column next to the years: on PDF text lines a missing cell then shifts every value
CHANGE_COL_RE = re.compile(r"change|veränd|differen|abweichung|delta|\+\s*/\s*[-\u2013\u2212]|\bδ|\byoy\b|in %|^%$", re.I)
GERMAN_RE = re.compile(r"\b(mio|mrd|tsd|millionen|milliarden|veränd\w*|vorjahr|geschäftsjahr)\b|€ ?mio|mio\. ?€", re.I)
# Base-year / target columns sit between the years and break positional alignment
BASE_TARGET_RE = re.compile(r"base year|basisjahr|target|zielwert|\bziel", re.I)
# Parent-company-only statements ("Results of operations of Brenntag SE", "Indicators of Volkswagen AG")
PARENT_RE = re.compile(r"\b(?i:of|der|des)\s+(?:[A-Z][\w.&+-]*\s+){1,3}(?:AG|SE|S\.A\.|N\.V\.|KGaA)\b(?!.*(?:group|konzern))")
NON_TOTAL_RE = re.compile(r"\bper\b|\bje\b|intensity|intensität|%", re.I)
COUNT_CTX_RE = re.compile(r"employees|effectifs|mitarbeit|beschäftigt|headcount|fte", re.I)


def match_table(table: dict, fiscal_year: int, context: str = "") -> list[dict]:
    """KPI values found in one extracted table for the filing's fiscal year.

    Strict: only group-level full-year tables, the exact fiscal-year column, and rows whose numeric cells line
    up one-to-one with the year columns."""
    years = year_positions(table["header"]) or year_positions(table["rows"][:1])
    target = [i for i, (y, _) in enumerate(years) if y == fiscal_year]
    if not years or len(target) != 1:
        return []  # no column, or the year repeats (quarters, segment blocks): ambiguous
    col = target[0]
    split_year = not years[col][1]
    if split_year and any(y == fiscal_year + 1 for y, _ in years):
        return []  # 2024/25 next to 2025/26: unclear which one the filing's fiscal year means
    header_text = " ".join(" ".join(h) for h in table["header"])
    caption = " ".join(x for x in [table.get("caption") or "", " ".join(table.get("heading_path") or [])] if x)
    if NOT_GROUP_RE.search(header_text) or NOT_GROUP_RE.search(caption[-200:]) or BASE_TARGET_RE.search(header_text) \
            or PARENT_RE.search(caption[-200:]) or PARENT_RE.search(header_text):
        return []
    year_row = max(table["header"], key=lambda r: sum(1 for c in r if year_of(c)[0]), default=[])
    has_change_col = any(CHANGE_COL_RE.search(clean(c)) for c in year_row if not year_of(c)[0])
    decimal = table.get("decimal") or ("," if GERMAN_RE.search(f"{header_text} {caption[-200:]}") else None)
    ctx = f"{caption} {context}"
    out = []
    for row in table["rows"]:
        if not row:
            continue
        label = next((c for c in row if clean(c) and parse_number(c) is None), None)
        if not label:
            continue
        k = match_kpi(label, ctx)
        if not k:
            continue
        if k["family"] != "percent" and NON_TOTAL_RE.search(label) and k["family"] not in {"per_share", "ratio"}:
            continue  # "… per employee", "… in %", intensities: not the total the KPI means
        if k["family"] in {"count", "headcount"} and k["code"] not in {"employees_headcount", "employees_fte", "apprentices"} \
                and COUNT_CTX_RE.search(f"{header_text} {caption[-200:]}"):
            continue  # "Production" in an employees-by-function table is people, not units
        if k["family"] == "count" and "shares" not in k["code"] and detect_unit(header_text).get("currency"):
            continue  # a count KPI in a money table ("customers" = revenue from customers)
        rowdec = decimal or decimal_hint_of(row[1:])
        nums = [c for c in row[row.index(label) + 1:] if parse_number(c, rowdec) is not None or clean(c) in {"–", "—", "-", "n/a"}]
        if k["family"] != "percent" and any("%" in c for c in nums):
            continue  # a %-change cell among the values: alignment cannot be trusted
        if has_change_col and len(nums) == len(years) and table.get("method") == "text_lines":
            continue  # a change column exists but the row has only as many values as years: one is missing
        conf = 0.9
        if len(nums) == len(years) + 1:
            first = parse_number(nums[0], rowdec)
            if first is not None and float(first).is_integer() and 0 < first < 60:
                nums = nums[1:]  # notes column
                conf -= 0.1
            else:
                continue
        if len(nums) != len(years):
            continue
        raw = nums[col]
        v = parse_number(raw, rowdec)
        if v is None:
            continue
        unit, pen = _unit_for(k, label, header_text, caption)
        if unit is None:
            continue
        conf -= pen + (0.1 if split_year else 0.0)
        value = v * unit["scale"]
        if value == 0 and k["family"] in UNIT_FAMILIES | {"money", "headcount", "per_share"}:
            continue  # zero totals are almost always sub-rows / not-applicable cells
        lo, hi = k.get("range", [None, None])
        if (lo is not None and value < lo) or (hi is not None and value > hi):
            continue
        if round(conf, 2) < 0.6:
            continue
        out.append({"kpi_code": k["code"], "value": value, "unit": unit["unit"], "scale": unit["scale"], "reported_value": clean(raw),
                    "reported_unit": unit["text"], "row_label": clean(label)[:300], "confidence": round(conf, 2), "esg": k.get("esg")})
    # one value per KPI per table: the first (top-most) occurrence wins
    seen, uniq = set(), []
    for o in out:
        if o["kpi_code"] not in seen:
            seen.add(o["kpi_code"])
            uniq.append(o)
    return uniq
