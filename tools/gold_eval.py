"""Precision, recall and F1 of the extractors on the pinned gold sets (tests/gold), against a frozen baseline.

  python tools/gold_eval.py                  # table of all extractors
  python tools/gold_eval.py --json           # the same as JSON
  python tools/gold_eval.py --check          # exit 1 when an extractor fell more than the tolerance below the baseline
  python tools/gold_eval.py --write-baseline # freeze the current numbers (after a deliberate change, reviewed in the diff)
  python tools/gold_eval.py --only guidance --cases   # per-case outcome of one extractor (what was missed, what was wrong)

Every gold set is pinned: the digest of its files is part of the baseline, so a changed gold set without a new baseline fails the
check. The expected values never come from the extractors themselves (docs/methods/gold-sets.md). Pure: no database, no network.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
GOLD = ROOT / "tests" / "gold"
BASELINE = GOLD / "baseline.json"
TOLERANCE = 0.02  # an extractor may lose at most two points of precision, recall or F1 against the baseline
REL = 1e-3        # amounts agree within 0.1 % (printed rounding of XBRL facts)


@dataclass
class Score:
    tp: int = 0
    fp: int = 0
    fn: int = 0
    strata: dict = field(default_factory=dict)
    cases: list = field(default_factory=list)

    def add(self, tp: int, fp: int, fn: int, stratum: str | None = None, case: dict | None = None) -> None:
        self.tp, self.fp, self.fn = self.tp + tp, self.fp + fp, self.fn + fn
        if stratum:
            s = self.strata.setdefault(stratum, [0, 0, 0])
            s[0], s[1], s[2] = s[0] + tp, s[1] + fp, s[2] + fn
        if case is not None:
            self.cases.append(case)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def close(a: float | None, b: float | None, rel: float = REL, absolute: float = 0.0) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= max(rel * max(abs(a), abs(b)), absolute)


def digest(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(paths):
        h.update(p.relative_to(GOLD).as_posix().encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def load(name: str):
    return json.loads((GOLD / name / "cases.json").read_text(encoding="utf-8"))


# ── financial figures from report text (app.financials_pdf.textread) ─────────────────────────────────────────────────────
STATEMENT_CODES = {"IS": ("revenue", "net_income"), "BS": ("total_assets", "total_equity")}


def fin_docs() -> dict[str, dict]:
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (GOLD / "financials_pdf" / "docs").glob("*.json")}


def doc_markdown(doc: dict) -> str:
    return "".join(f"<!-- page {n} -->\n{t}\n" for n, t in sorted(doc["pages"].items(), key=lambda x: int(x[0])))


def financials_pdf() -> tuple[dict, Score]:
    from app.financials_pdf import locate, textread
    docs, cases, score = fin_docs(), load("financials_pdf"), Score()
    reads: dict[tuple[str, bool], dict] = {}
    for c in cases:
        key = (c["doc"], c["prior"])
        if key not in reads:
            doc = docs[c["doc"]]
            md = doc_markdown(doc)
            cfg = locate.locate_markdown(md) or None
            reads[key] = textread.read_report(md, doc["report_fy"], cfg, set(textread.KEY), None, c["prior"])
        got = reads[key]
        tp = fp = fn = 0
        detail = {}
        for code in STATEMENT_CODES[c["statement"]]:
            want = c["expected"].get(code)
            have = got.get(code)
            if want is None:
                continue  # no independent value for this figure: a reading of it is not scored
            if have is None:
                fn += 1
                detail[code] = "missed"
            elif close(have[0], want["value"]):
                tp += 1
            else:
                fp += 1
                fn += 1
                detail[code] = f"read {have[0]:.0f}, expected {want['value']:.0f}"
        score.add(tp, fp, fn, c["layout"], {"id": c["id"], "tp": tp, "fp": fp, "fn": fn, "detail": detail})
    return {"name": "financials_pdf", "method": f"{textread.MAPPING_VERSION} / locator {locate.LOCATOR_VERSION}",
            "files": [GOLD / "financials_pdf" / "cases.json", *(GOLD / "financials_pdf" / "docs").glob("*.json")]}, score


# ── verification of stored figures against the report text (app.verify_figures) ──────────────────────────────────────────
def verify_figures() -> tuple[dict, Score]:
    """A true figure must be confirmed; the prior year's figure and a figure 7 % off must not be (the second kind is built
    from the gold value, not read from any extractor)."""
    from app import verify_figures as vf
    docs, cases, score = fin_docs(), load("financials_pdf"), Score()
    prior = {(c["doc"], code): v["value"] for c in cases if c["prior"] for code, v in c["expected"].items()}
    for c in cases:
        if c["prior"]:
            continue
        doc = docs[c["doc"]]
        md = doc_markdown(doc)
        for code, want in c["expected"].items():
            fy = doc["report_fy"]
            ok = vf.check(md, code, want["value"], fy)["result"] == "confirmed"
            score.add(int(ok), 0, int(not ok), c["layout"], {"id": f"{c['id']}:{code}:true", "confirmed": ok})
            negatives = [("off by 7 %", want["value"] * 1.07)]
            if (c["doc"], code) in prior and not close(prior[(c["doc"], code)], want["value"]):
                negatives.append(("prior year", prior[(c["doc"], code)]))
            for why, value in negatives:
                bad = vf.check(md, code, value, fy)["result"] == "confirmed"
                score.add(0, int(bad), 0, c["layout"], {"id": f"{c['id']}:{code}:{why}", "confirmed": bad})
    return {"name": "verify_figures", "method": hashlib.sha256(Path(vf.__file__).read_bytes()).hexdigest()[:12],
            "files": [GOLD / "financials_pdf" / "cases.json", *(GOLD / "financials_pdf" / "docs").glob("*.json")]}, score


# ── guidance (app.guidance.extract) ──────────────────────────────────────────────────────────────────────────────────────
def _guidance_match(want: dict, have: dict) -> bool:
    if want["metric"] != have.get("metric") or want["fiscal_year"] != have.get("fiscal_year") or want["kind"] != have.get("kind"):
        return False
    if want["kind"] == "direction":
        return want.get("direction") == have.get("direction")
    return close(want.get("low"), have.get("low"), 5e-3) and close(want.get("high"), have.get("high"), 5e-3)


def read_outlook(gx, text: str, report_fy: int, source_kind: str) -> list[dict]:
    """The sentences of an excerpt that lies inside the outlook section, read as app.guidance.extract reads the sentences of a
    section it found (finding the section in a whole report is not part of this gold set: the excerpts start inside it)."""
    out, seen = [], set()
    for _off, sent in gx.sentences(text, 0, len(text)):
        for rec in gx.parse_sentence(sent, report_fy, in_region=True, source_kind=source_kind):
            key = (rec["metric"], rec["scope"], rec["fiscal_year"], rec["fiscal_period"], rec["low"], rec["high"], rec["direction"])
            if key not in seen:
                seen.add(key)
                out.append(rec)
    return out


def guidance() -> tuple[dict, Score]:
    from app.guidance import extract as gx
    score = Score()
    for c in load("guidance"):
        got = [g for g in read_outlook(gx, c["text"], c["report_fy"], c["source_kind"])
               if g.get("fiscal_period") == "FY" and (g.get("scope") in (None, "group"))]
        left = list(got)
        tp = 0
        missed = []
        for w in c["expected"]:
            hit = next((g for g in left if _guidance_match(w, g)), None)
            if hit is not None:
                left.remove(hit)
                tp += 1
            else:
                missed.append(f"{w['metric']} {w['fiscal_year']} {w['kind']}")
        wrong = [f"{g['metric']} {g['fiscal_year']} {g['kind']} {g.get('low')}..{g.get('high')} {g.get('direction') or ''}".strip() for g in left]
        score.add(tp, len(left), len(c["expected"]) - tp, None, {"id": c["id"], "tp": tp, "missed": missed, "wrong": wrong})
    return {"name": "guidance", "method": gx.EXTRACTOR_VERSION, "files": [GOLD / "guidance" / "cases.json"]}, score


# ── ESG key figures (app.esg.extract) ────────────────────────────────────────────────────────────────────────────────────
def esg() -> tuple[dict, Score]:
    from app.esg import extract as ex
    score = Score()
    for c in load("esg"):
        found: dict[str, list[float]] = {}
        for f in ex.from_text(c["text"], c["fiscal_year"]):
            found.setdefault(f.code, []).append(f.value)
        want = {w["code"]: w["value"] for w in c["expected"]}
        tp = fp = fn = 0
        detail = {}
        for code in set(want) | set(found):
            if code in c["ignore"] and code not in want:
                continue
            values = found.get(code, [])
            if code not in want:
                fp += 1
                detail[code] = f"read {values[0]:g}, not in the excerpt as this figure"
            elif not values:
                fn += 1
                detail[code] = "missed"
            elif any(close(v, want[code], 5e-3) for v in values):
                tp += 1
            else:
                fp += 1
                fn += 1
                detail[code] = f"read {values[0]:g}, expected {want[code]:g}"
        score.add(tp, fp, fn, None, {"id": c["id"], "tp": tp, "fp": fp, "fn": fn, "detail": detail})
    return {"name": "esg", "method": hashlib.sha256(Path(ex.__file__).read_bytes() + Path(ex.__file__).with_name("mapping.py").read_bytes()).hexdigest()[:12],
            "files": [GOLD / "esg" / "cases.json"]}, score


# ── customers and suppliers (app.supply_chain) ───────────────────────────────────────────────────────────────────────────
_SUFFIX = re.compile(r"[,.]?\s+(?:inc|incorporated|corp|corporation|co|company|ltd|limited|llc|plc|ag|se|group|holdings?)\.?$", re.I)


def _name(n: str | None) -> str:
    n = (n or "").strip().strip(".,").lower()
    while True:
        m = _SUFFIX.sub("", n)
        if m == n:
            return n
        n = m


def _edge_match(want: dict, rel: str, name: str | None, share: float | None) -> bool:
    if want["relation"] != rel:
        return False
    a, b = _name(want["name"]), _name(name)
    if bool(a) != bool(b) or (a and not (a == b or a in b or b in a)):
        return False
    if want["share"] is None:
        return True
    return share is not None and abs(share - want["share"]) <= 0.005


def supply_chain() -> tuple[dict, Score]:
    import app.supply_chain as scm
    score = Score()
    for c in load("supply_chain"):
        got = [(e.relation, e.name, e.share) for e in scm.extract(c["text"], c["fiscal_year"])]
        left = list(got)
        tp = 0
        missed = []
        for w in c["expected"]:
            hit = next((g for g in left if _edge_match(w, *g)), None)
            if hit is not None:
                left.remove(hit)
                tp += 1
            else:
                missed.append(f"{w['relation']} {w['name']} {w['share']}")
        wrong = [g for g in left if not any(_edge_match(a, *g) for a in c["also_ok"] + c["expected"])]
        score.add(tp, len(wrong), len(c["expected"]) - tp, None, {"id": c["id"], "tp": tp, "missed": missed, "wrong": [list(g) for g in wrong]})
    return {"name": "supply_chain", "method": scm.METHOD, "files": [GOLD / "supply_chain" / "cases.json"]}, score


EXTRACTORS = {"financials_pdf": financials_pdf, "verify_figures": verify_figures, "guidance": guidance, "esg": esg, "supply_chain": supply_chain}


def evaluate(only: list[str] | None = None, with_cases: bool = False) -> dict:
    out = {}
    for name, fn in EXTRACTORS.items():
        if only and name not in only:
            continue
        meta, s = fn()
        row = {"method": meta["method"], "corpus_sha256": digest(meta["files"]), "cases": len(s.cases), **prf(s.tp, s.fp, s.fn)}
        if s.strata:
            row["strata"] = {k: prf(*v) for k, v in sorted(s.strata.items())}
        if with_cases:
            row["per_case"] = s.cases
        out[name] = row
    return out


def compare(now: dict, base: dict, tolerance: float = TOLERANCE) -> list[str]:
    """What fell below the baseline (or changed without a new baseline); empty when all is well."""
    problems = []
    for name, b in base.get("extractors", {}).items():
        n = now.get(name)
        if n is None:
            problems.append(f"{name}: no longer evaluated")
            continue
        if n["corpus_sha256"] != b["corpus_sha256"]:
            problems.append(f"{name}: the gold set changed (digest {n['corpus_sha256'][:12]} vs {b['corpus_sha256'][:12]}): "
                            "review the change and run python tools/gold_eval.py --write-baseline")
            continue
        for k in ("precision", "recall", "f1"):
            if n[k] < b[k] - tolerance:
                problems.append(f"{name}: {k} {n[k]:.3f} below the baseline {b[k]:.3f} (method {b['method']} -> {n['method']})")
    for name in now:
        if name not in base.get("extractors", {}):
            problems.append(f"{name}: not in the baseline: run python tools/gold_eval.py --write-baseline")
    return problems


def table(res: dict) -> str:
    lines = [f"{'extractor':16} {'method':38} {'cases':>5} {'tp':>4} {'fp':>4} {'fn':>4} {'prec':>6} {'rec':>6} {'f1':>6}"]
    for name, r in res.items():
        lines.append(f"{name:16} {r['method'][:38]:38} {r['cases']:5d} {r['tp']:4d} {r['fp']:4d} {r['fn']:4d} {r['precision']:6.3f} {r['recall']:6.3f} {r['f1']:6.3f}")
        for s, v in r.get("strata", {}).items():
            lines.append(f"  {s:52} {v['tp']:4d} {v['fp']:4d} {v['fn']:4d} {v['precision']:6.3f} {v['recall']:6.3f} {v['f1']:6.3f}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    only = [argv[argv.index("--only") + 1]] if "--only" in argv else None
    res = evaluate(only, with_cases="--cases" in argv)
    if "--write-baseline" in argv:
        BASELINE.write_text(json.dumps({"tolerance": TOLERANCE, "extractors": res}, indent=1) + "\n", encoding="utf-8")
        print(f"baseline written: {BASELINE.relative_to(ROOT)}")
    if "--json" in argv or "--cases" in argv:
        print(json.dumps(res, indent=1, ensure_ascii=False, default=str))
    else:
        print(table(res))
    if "--check" in argv:
        base = json.loads(BASELINE.read_text(encoding="utf-8"))
        problems = compare(res, base, base.get("tolerance", TOLERANCE))
        for p in problems:
            print("FAIL", p)
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
