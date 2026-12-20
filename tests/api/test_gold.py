"""Gold sets of the extractors (tests/gold, tools/gold_eval.py): pinned, documented, and no extractor worse than its frozen baseline."""
import hashlib
import json
import re
from pathlib import Path

import pytest

from tools import gold_eval
from tools.gold_build import is_printed

GOLD = Path(__file__).resolve().parents[1] / "gold"
MANUAL = ("guidance", "esg", "supply_chain")


def _cases(name):
    return json.loads((GOLD / name / "cases.json").read_text(encoding="utf-8"))


def test_gold_sets_have_the_agreed_size():
    assert len(_cases("financials_pdf")) >= 40
    countries = {c["country"] for c in _cases("financials_pdf")}
    assert {"DE", "US"} <= countries
    assert len({c["layout"] for c in _cases("financials_pdf")}) >= 3
    for name in MANUAL:
        assert len(_cases(name)) >= 15, name


def test_financial_expectations_are_independent_and_printed():
    docs = gold_eval.fin_docs()
    for c in _cases("financials_pdf"):
        doc = docs[c["doc"]]
        text = "\n".join(doc["pages"][str(n)] for n in doc["source"]["pages"][c["statement"]])
        for code, want in c["expected"].items():
            assert want["provenance"]["kind"] in ("xbrl-esef", "xbrl-sec", "manual"), (c["id"], code)
            assert want["provenance"].get("url") or want["provenance"]["kind"] == "manual", (c["id"], code)
            assert is_printed(text, want["value"]), (c["id"], code)  # the excerpt proves the expected value


def test_manual_sets_are_documented_and_unchanged():
    for name in MANUAL:
        for c in _cases(name):
            assert c["labelled"] and c["licence"], c["id"]
            assert hashlib.sha256(c["text"].encode()).hexdigest() == c["source"]["excerpt_sha256"], c["id"]
            assert len(c["text"]) <= 3000, c["id"]  # short excerpts only


def test_guidance_labels_use_the_vocabulary():
    from app.guidance.extract import METRICS
    known = {m for _p, m, _l, _u in METRICS} | {f"adjusted_{m}" for _p, m, _l, _u in METRICS}
    for c in _cases("guidance"):
        for g in c["expected"]:
            assert g["metric"] in known, (c["id"], g["metric"])
            assert g["kind"] in ("range", "point", "direction")


def test_esg_labels_use_the_kpi_codes():
    from app.esg.mapping import BY_CODE
    for c in _cases("esg"):
        for g in c["expected"]:
            assert g["code"] in BY_CODE, (c["id"], g["code"])
            assert re.fullmatch(r"tCO2e|MWh|%|m3|t|count", g["unit"]), g["unit"]


@pytest.fixture(scope="module")
def results():
    return gold_eval.evaluate()


def test_no_extractor_fell_below_its_baseline(results):
    base = json.loads(gold_eval.BASELINE.read_text(encoding="utf-8"))
    assert gold_eval.compare(results, base, base.get("tolerance", gold_eval.TOLERANCE)) == []


def test_compare_reports_a_drop_and_a_changed_gold_set(results):
    base = {"extractors": json.loads(json.dumps(results))}
    name = next(iter(results))
    base["extractors"][name]["recall"] = results[name]["recall"] + 0.1
    assert any("recall" in p for p in gold_eval.compare(results, base))
    base["extractors"][name]["corpus_sha256"] = "0" * 64
    assert any("gold set changed" in p for p in gold_eval.compare(results, base))


def test_scores():
    assert gold_eval.prf(8, 2, 2) == {"tp": 8, "fp": 2, "fn": 2, "precision": 0.8, "recall": 0.8, "f1": 0.8}
    assert gold_eval.close(1_000_000.0, 1_000_400.0) and not gold_eval.close(1_000_000.0, 1_002_000.0)
