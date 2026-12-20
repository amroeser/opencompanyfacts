"""Method notes for every metric Open Company Facts publishes: definition and formula, sources, what point in time a
value stands for, and its known limitations (English and German). One registry for the API (/v1/methods,
/v1/methods/{code}, /v1/known-limitations), the web pages /methods and /methods/<code>, and the explain popovers.

Where the notes live:
- app/kpis/catalog.yaml, section "methods": the KPIs as companies report them (kind "reported"), one note per KPI,
  plus notes per category ("method_categories") and for all of them ("method_defaults");
- app/methodology.yaml: the computed metrics (standardised line items, ratios, scores, market metrics) and the global
  known limitations, each of which names the metrics it affects ("affects": kind:..., cat:..., code:..., family:..., *).
The formulas of ratios, derived line items and line-item mappings are read from the code that computes them
(app.financials.ratios, app.financials.template, app.financials_us.mapping), so the note cannot drift from the number.
Codes can exist in two kinds (e.g. "gearing" as a computed ratio and as a reported KPI); the computed one is the
default, the other is reached with ?kind=reported.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
NOTES = HERE / "methodology.yaml"
CATALOG = HERE / "kpis" / "catalog.yaml"
KINDS = ("line_item", "ratio", "score", "market", "reported")
STATEMENTS = {"IS": "income", "CI": "comprehensive_income", "BS": "balance_sheet", "CF": "cash_flow", "SUP": "supplementary"}


@lru_cache(maxsize=1)
def _raw() -> tuple[dict, dict]:
    return (yaml.safe_load(CATALOG.read_text(encoding="utf-8")), yaml.safe_load(NOTES.read_text(encoding="utf-8")))


def _t(x, lang: str):
    """A text in the language: {"en": .., "de": ..} -> one of them (English when German is missing); lists item by item."""
    if isinstance(x, dict) and ("en" in x or "de" in x):
        return x.get(lang) or x.get("en")
    if isinstance(x, list):
        return [_t(i, lang) for i in x]
    return x


def _list(x, lang: str) -> list[str]:
    v = _t(x, lang)
    if v is None:
        return []
    return [v] if isinstance(v, str) else [i for i in v if i]


# ───────────── global known limitations ─────────────

def _selectors(entry: dict) -> set[str]:
    return {"*", f"kind:{entry['kind']}", f"code:{entry['code']}", f"cat:{entry.get('category')}", f"family:{entry.get('unit')}"}


def known_limitations(lang: str = "en") -> list[dict]:
    """The global known limitations: what, why, how to notice it, how it is handled; with the metrics it affects."""
    out = []
    for lim in _raw()[1]["limitations"]:
        out.append({"id": lim["id"], "title": _t(lim["title"], lang), "affects": lim["affects"], "cause": _t(lim["cause"], lang),
                    "signature": _t(lim.get("signature"), lang), "handling": _t(lim.get("handling"), lang),
                    "status": lim.get("status", "documented"), "since": str(lim["since"]) if lim.get("since") else None,
                    "docs": lim.get("docs") or []})
    return out


def _global_for(entry: dict, lang: str) -> list[dict]:
    sel = _selectors(entry)
    return [{"id": lim["id"], "title": lim["title"]} for lim in known_limitations(lang) if sel & set(lim["affects"])]


# ───────────── the registry ─────────────

def _reported(lang: str) -> list[dict]:
    cat, _ = _raw()
    notes = cat.get("methods") or {}
    cats = cat.get("method_categories") or {}
    dflt = cat.get("method_defaults") or {}
    out = []
    for k in cat["kpis"]:
        n = notes.get(k["code"]) or {}
        c = cats.get(k["cat"]) or {}
        rng = [float(x) if x is not None else None for x in k.get("range", [])] or None
        out.append({
            "code": k["code"], "kind": "reported", "label": k["label_de"] if lang == "de" else k["label"], "category": k["cat"],
            "unit": k["family"], "definition": _t(n.get("definition"), lang), "formula": _t(n.get("formula"), lang),
            "inputs": [], "sources": _list(n.get("sources") or c.get("sources") or dflt.get("sources"), lang),
            "point_in_time": _t(n.get("pit") or c.get("pit") or dflt.get("pit"), lang),
            "limitations": _list(n.get("limits"), lang) + _list(c.get("limits"), lang) + _list(dflt.get("limits"), lang),
            "matching": {"patterns_en": k.get("en", []), "patterns_de": k.get("de", []), "exclude": k.get("exclude", []),
                         "context": k.get("context", []), "plausible_range": rng, "esg_datapoint": k.get("esg"),
                         "matched": k["cat"] != "segment"},
            "version": cat["version"], "docs": ["app/kpis/catalog.yaml", "app/kpis/match.py"],
            "api": ["/v1/companies/{key}/kpis-reported"], "related": n.get("related", []),
        })
    return out


def _line_items(lang: str) -> list[dict]:
    from app.financials.template import CORE, DERIVED, LABEL_DE, MAPPING_VERSION
    from app.financials_us.mapping import CONCEPTS as US, US_MAPPING_VERSION
    _, notes = _raw()
    li = notes["line_items"]
    out = []
    for code, label, st, _depth, parent, unit_kind, concepts in CORE:
        n = (li.get("items") or {}).get(code) or {}
        stn = (li.get("statements") or {}).get(st) or {}
        formula = _t(li["mapped_formula"], lang).format(ifrs=", ".join(f"ifrs-full:{c}" for c in concepts) or "-",
                                                         us=", ".join(f"us-gaap:{c}" for c in US.get(code, [])) or "-")
        out.append({
            "code": code, "kind": "line_item", "label": LABEL_DE.get(code, label) if lang == "de" else label,
            "category": STATEMENTS.get(st, st), "unit": {"monetary": "money"}.get(unit_kind, unit_kind),
            "definition": _t(n.get("definition"), lang) or _t(stn.get("definition"), lang), "formula": formula,
            "inputs": [], "parent": parent, "sources": _list(li["sources"], lang), "point_in_time": _t(li["pit"], lang),
            "limitations": _list(n.get("limits"), lang) + _list(stn.get("limits"), lang) + _list(li.get("limits"), lang),
            "version": f"{MAPPING_VERSION} / {US_MAPPING_VERSION}", "docs": ["app/financials/template.py", "app/financials_us/mapping.py"],
            "api": ["/v1/companies/{key}/financials", "/v1/companies/{key}/kpis/{code}"], "related": n.get("related", []),
        })
    for code, label, st, expr in DERIVED:
        n = (li.get("items") or {}).get(code) or {}
        out.append({
            "code": code, "kind": "line_item", "label": _t(n.get("label"), lang) or label, "category": STATEMENTS.get(st, st), "unit": "money",
            "definition": _t(n.get("definition"), lang), "formula": expr.replace("coalesce(", "first_available("),
            "inputs": sorted({w for w in expr.replace("(", " ").replace(")", " ").replace(",", " ").split() if w.isidentifier() and w != "coalesce"}),
            "derived": True, "sources": _list(li["sources"], lang) + _list(li["derived_sources"], lang), "point_in_time": _t(li["pit"], lang),
            "limitations": _list(n.get("limits"), lang) + _list(li.get("derived_limits"), lang) + _list(li.get("limits"), lang),
            "version": MAPPING_VERSION, "docs": ["app/financials/template.py"],
            "api": ["/v1/companies/{key}/financials", "/v1/companies/{key}/kpis/{code}"], "related": n.get("related", []),
        })
    return out


def _ratios(lang: str) -> list[dict]:
    from app.financials.ratios import LABEL_DE, RATIOS
    _, notes = _raw()
    r = notes["ratios"]
    out = []
    for code, label, unit, formula, inputs, _fn in RATIOS:
        n = (r.get("items") or {}).get(code) or {}
        out.append({
            "code": code, "kind": "ratio", "label": LABEL_DE.get(code, label) if lang == "de" else label, "category": n.get("group", "ratio"),
            "unit": unit, "definition": _t(n.get("definition"), lang), "formula": formula, "inputs": inputs,
            "sources": _list(r["sources"], lang), "point_in_time": _t(r["pit"], lang),
            "limitations": _list(n.get("limits"), lang) + ((_list(r.get("average_limits"), lang)) if "average" in formula else [])
            + _list(r.get("limits"), lang),
            "version": None, "docs": ["app/financials/ratios.py", "docs/methods/scores.md"],
            "api": ["/v1/companies/{key}/ratios", "/v1/companies/{key}/kpis/{code}", "/v1/screener"], "related": n.get("related", []),
        })
    return out


def _scores_market(lang: str) -> list[dict]:
    from app.routers.screener import MARKET, SCORES
    _, notes = _raw()
    out = []
    for code, (label, unit, desc) in SCORES.items():
        n = notes["scores"]["items"].get(code) or {}
        out.append({
            "code": code, "kind": "score", "label": label[1] if lang == "de" else label[0], "category": "score", "unit": unit,
            "definition": _t(n.get("definition"), lang) or (desc[1] if lang == "de" else desc[0]), "formula": _t(n.get("formula"), lang),
            "inputs": n.get("inputs", []), "sources": _list(notes["scores"]["sources"], lang), "point_in_time": _t(notes["scores"]["pit"], lang),
            "limitations": _list(n.get("limits"), lang) + _list(notes["scores"].get("limits"), lang),
            "version": n.get("version"), "docs": ["docs/methods/scores.md", "app/scores/models.py"],
            "api": ["/v1/companies/{key}/scores", "/v1/screener"], "related": n.get("related", []),
        })
    for code, (label, unit, desc) in MARKET.items():
        n = notes["market"]["items"].get(code) or {}
        out.append({
            "code": f"mkt_{code}", "kind": "market", "label": label[1] if lang == "de" else label[0], "category": "market", "unit": unit,
            "definition": _t(n.get("definition"), lang), "formula": desc[1] if lang == "de" else desc[0], "inputs": n.get("inputs", []),
            "sources": _list(notes["market"]["sources"], lang), "point_in_time": _t(notes["market"]["pit"], lang),
            "limitations": _list(n.get("limits"), lang) + _list(notes["market"].get("limits"), lang),
            "version": None, "docs": ["app/prices/metrics.py", "docs/methods/analysis.md"],
            "api": ["/v1/companies/{key}/market", "/v1/screener"], "related": n.get("related", []),
        })
    return out


def _analytics(lang: str) -> list[dict]:
    """Market-wide indices and analyses (sentiment, breadth, sector returns, price moves, track record, crypto mNAV,
    procurement share): each note in app/methodology.yaml under analytics carries its own kind and category."""
    _, notes = _raw()
    out = []
    for code, n in ((notes.get("analytics") or {}).get("items") or {}).items():
        out.append({
            "code": code, "kind": n["kind"], "label": _t(n["label"], lang), "category": n["category"], "unit": n.get("unit"),
            "definition": _t(n["definition"], lang), "formula": _t(n.get("formula"), lang), "inputs": n.get("inputs", []),
            "sources": _list(n.get("sources"), lang), "point_in_time": _t(n.get("pit"), lang),
            "limitations": _list(n.get("limits"), lang), "version": None, "docs": n.get("docs", []), "api": n.get("api", []),
            "related": n.get("related", []),
        })
    return out


@lru_cache(maxsize=2)
def _all(lang: str) -> tuple[dict, ...]:
    entries = _line_items(lang) + _ratios(lang) + _scores_market(lang) + _analytics(lang) + _reported(lang)
    for e in entries:
        e["known_limitations"] = _global_for(e, lang)
        e["page"] = f"/methods/{e['code']}" + ("?kind=reported" if e["kind"] == "reported" else "")
    by_code: dict[str, list[str]] = {}
    for e in entries:
        by_code.setdefault(e["code"], []).append(e["kind"])
    for e in entries:
        e["also"] = [k for k in by_code[e["code"]] if k != e["kind"]]
    return tuple(entries)


def methods(lang: str = "en") -> list[dict]:
    return list(_all("de" if lang == "de" else "en"))


def method(code: str, lang: str = "en", kind: str | None = None) -> dict | None:
    """The note of one metric; with two kinds of the same code the computed one, unless kind says otherwise."""
    hits = [e for e in methods(lang) if e["code"] == code and (kind is None or e["kind"] == kind)]
    if not hits and code.startswith("x_") and kind in (None, "line_item"):
        return _auto_item(code, lang)
    hits.sort(key=lambda e: KINDS.index(e["kind"]))
    return hits[0] if hits else None


def _auto_item(code: str, lang: str) -> dict:
    """Line items taken over 1:1 from the IFRS taxonomy (code x_<concept>): one generic note."""
    _, notes = _raw()
    li = notes["line_items"]
    e = {"code": code, "kind": "line_item", "label": code[2:].replace("_", " "), "category": "ifrs_auto", "unit": "money",
         "definition": _t(li["auto_definition"], lang), "formula": _t(li["auto_formula"], lang), "inputs": [],
         "sources": _list(li["sources"], lang), "point_in_time": _t(li["pit"], lang),
         "limitations": _list(li.get("auto_limits"), lang) + _list(li.get("limits"), lang), "version": None,
         "docs": ["app/financials/template.py"], "api": ["/v1/companies/{key}/financials"], "related": [], "also": [],
         "page": f"/methods/{code}"}
    e["known_limitations"] = _global_for(e, lang)
    return e


def completeness() -> dict[str, list[str]]:
    """Metrics whose note lacks a definition or formula, a source, the point-in-time note or a limitation (tests: none)."""
    missing: dict[str, list[str]] = {}
    for lang in ("en", "de"):
        for e in methods(lang):
            gaps = [f for f in ("formula", "point_in_time") if not e.get(f)]
            gaps += [f for f in ("sources", "limitations") if not e.get(f)]
            if e["kind"] in ("reported", "ratio", "score", "market") and not (e.get("definition") or e.get("formula")):
                gaps.append("definition")
            if e["kind"] == "reported" and not any(True for _ in (_raw()[0].get("methods") or {}).get(e["code"], {}).get("limits", {}).get(lang, [])):
                gaps.append("specific limitation")
            if gaps:
                missing[f"{lang}:{e['kind']}:{e['code']}"] = gaps
    return missing
