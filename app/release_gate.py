"""Release gate against score and ranking drift: freeze the distributions and the top rankings per sector cohort, then
audit the current state against such a snapshot before a release (docs/methods/release-gate.md).

    python -m app.release_gate freeze [--out PATH] [--top N]
    python -m app.release_gate audit --baseline PATH [--out report.md] [--top N] [--strict]
    python -m app.release_gate weekly [--dir data/release-gate]       # audit against the latest snapshot, then freeze

What is frozen, per cohort (OICS sector, the first segment of the code; "ALL" for everything):
  - each signal's distribution: count, coverage, min, p10, p25, median, p75, p90, max, mean, standard deviation, distinct
    values, share at the minimum and at the maximum, mean number of inputs;
  - the ranking by the quality score (ties: Piotroski F, then name) with every company's rank.
Signals: the latest Piotroski F, Altman Z, Beneish M and quality score per company (app.scores), the fundamentals
category of the decision support (app.dss.scoring, from the same scores), and from the track record job the latest
point-in-time fair value margin and decision-support total (app.accuracy, accuracy_company_state) where present.

What the audit flags (the report lists every section, empty ones included, so a reader learns to look for them):
  movers       companies with a rank change of RANK_JUMP places or more, or entering / leaving a cohort's top N
  saturated    a signal with SATURATION or more of a cohort at its minimum or maximum (a goalpost every company passes)
  constant     a signal with one value across a cohort of at least CONSTANT_MIN companies
  low inputs   a company in a top N whose score rests on less than LOW_INPUTS of the model's inputs, or on one year
  drift        a cohort median that moved by more than DRIFT_IQR interquartile ranges (any move where the baseline
               had no spread), or coverage that moved by more
               than DRIFT_COVERAGE (share of the cohort)
  cohorts      cohorts that appeared, disappeared or changed size by more than COHORT_SIZE
--strict exits with 3 when a blocking finding (constant, drift, low inputs) is there; the report is written first.
The gate tells release review what to look at; it decides nothing by itself.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path
from statistics import fmean, pstdev

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "data" / "release-gate"
SNAPSHOT_KIND = "ocf-release-gate-snapshot"
VERSION = 1
TOP_N = 25
MOVERS_N = 40
RANK_JUMP = 10
SATURATION = 0.4
CONSTANT_MIN = 5
LOW_INPUTS = 0.75
DRIFT_IQR = 0.5
DRIFT_COVERAGE = 0.10
COHORT_SIZE = 0.20
KEEP = 12
RANK_BY = "quality"
SCORES = ("quality", "piotroski", "altman", "beneish")
MAX_INPUTS = {"quality": 4, "piotroski": 9}
BLOCKING = ("constant", "drift", "low_inputs")


# ───────────────────────── pure ─────────────────────────

def _q(s: list[float], p: float) -> float:
    """Quantile with linear interpolation between closest ranks (s sorted, non-empty)."""
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def distribution(values: list[float], cohort_size: int, inputs: list[int] | None = None) -> dict:
    v = sorted(x for x in values if x is not None and math.isfinite(x))
    if not v:
        return {"n": 0, "coverage": 0.0 if cohort_size else None}
    lo, hi = v[0], v[-1]
    out = {"n": len(v), "coverage": round(len(v) / cohort_size, 4) if cohort_size else None, "min": lo,
           **{f"p{int(p * 100)}": round(_q(v, p), 6) for p in (0.1, 0.25, 0.5, 0.75, 0.9)}, "max": hi,
           "mean": round(fmean(v), 6), "sd": round(pstdev(v), 6), "distinct": len(set(v)),
           "share_at_min": round(sum(1 for x in v if x == lo) / len(v), 4), "share_at_max": round(sum(1 for x in v if x == hi) / len(v), 4)}
    if inputs:
        out["mean_inputs"] = round(fmean(inputs), 3)
    return out


def ranking(companies: list[dict]) -> list[dict]:
    """Companies with the ranking signal, best first (ties: Piotroski F, then name)."""
    have = [c for c in companies if c.get(RANK_BY) is not None]
    return sorted(have, key=lambda c: (-c[RANK_BY], -(c.get("piotroski") or -1), c.get("name") or c["slug"]))


def build_snapshot(companies: list[dict], top_n: int = TOP_N, created_at: str | None = None) -> dict:
    """companies: {slug, name, cohort, years, <signal>: value, <signal>_inputs: n}. Pure."""
    signals = sorted({k for c in companies for k in c if k not in ("slug", "name", "cohort", "years") and not k.endswith("_inputs")})
    cohorts: dict[str, list[dict]] = {"ALL": list(companies)}
    for c in companies:
        cohorts.setdefault(c["cohort"] or "unclassified", []).append(c)
    snap = {"kind": SNAPSHOT_KIND, "version": VERSION, "created_at": created_at or datetime.now(UTC).isoformat(timespec="seconds"),
            "rank_by": RANK_BY, "top_n": top_n, "signals": signals, "cohorts": {}, "companies": {}}
    for name, cs in sorted(cohorts.items()):
        ranked = ranking(cs)
        snap["cohorts"][name] = {
            "size": len(cs),
            "signals": {s: distribution([c.get(s) for c in cs], len(cs),
                                        [c[f"{s}_inputs"] for c in cs if c.get(f"{s}_inputs") is not None] or None) for s in signals},
            "top": [{"slug": c["slug"], "name": c.get("name"), "rank": i + 1, "value": c[RANK_BY]} for i, c in enumerate(ranked[:top_n])],
            "ranks": {c["slug"]: i + 1 for i, c in enumerate(ranked)},
        }
    for c in companies:
        snap["companies"][c["slug"]] = {k: v for k, v in c.items() if k != "slug"}
    return snap


def _top(snap: dict, cohort: str, n: int) -> list[str]:
    return [t["slug"] for t in snap["cohorts"].get(cohort, {}).get("top", [])[:n]]


def audit(base: dict, cur: dict, top_n: int = TOP_N) -> dict:
    """Findings of the current snapshot against the baseline. Pure."""
    f: dict[str, list[dict]] = {k: [] for k in ("movers", "saturated", "constant", "low_inputs", "drift", "cohorts")}
    names = {**{s: c.get("name") for s, c in base.get("companies", {}).items()}, **{s: c.get("name") for s, c in cur["companies"].items()}}
    for cohort, cc in sorted(cur["cohorts"].items()):
        bc = base.get("cohorts", {}).get(cohort)
        # movers: everyone in either top N
        if bc:
            br, cr = bc.get("ranks", {}), cc.get("ranks", {})
            for slug in dict.fromkeys(_top(base, cohort, top_n) + _top(cur, cohort, top_n)):
                b, c = br.get(slug), cr.get(slug)
                entered = c is not None and c <= top_n and (b is None or b > top_n)
                left = b is not None and b <= top_n and (c is None or c > top_n)
                jump = b is not None and c is not None and abs(b - c) >= RANK_JUMP
                if entered or left or jump:
                    f["movers"].append({"cohort": cohort, "slug": slug, "name": names.get(slug), "before": b, "now": c,
                                        "change": (b - c) if b is not None and c is not None else None,
                                        "event": "entered top" if entered else "left top" if left else "jump"})
            for s, d in cc["signals"].items():
                bd = bc["signals"].get(s)
                if not bd or not bd.get("n") or not d.get("n"):
                    continue
                iqr = (bd.get("p75") or 0) - (bd.get("p25") or 0)
                moved = abs(d["p50"] - bd["p50"])
                if d["n"] >= CONSTANT_MIN and moved > 0 and (iqr <= 0 or moved > DRIFT_IQR * iqr):   # no spread before: any move
                    f["drift"].append({"cohort": cohort, "signal": s, "what": "median", "before": bd["p50"], "now": d["p50"], "iqr": iqr})
                if bd.get("coverage") is not None and d.get("coverage") is not None and abs(d["coverage"] - bd["coverage"]) > DRIFT_COVERAGE:
                    f["drift"].append({"cohort": cohort, "signal": s, "what": "coverage", "before": bd["coverage"], "now": d["coverage"]})
            if bc["size"] and abs(cc["size"] - bc["size"]) / bc["size"] > COHORT_SIZE:
                f["cohorts"].append({"cohort": cohort, "event": "size", "before": bc["size"], "now": cc["size"]})
        else:
            f["cohorts"].append({"cohort": cohort, "event": "new", "before": None, "now": cc["size"]})
        for s, d in cc["signals"].items():
            if d.get("n", 0) >= CONSTANT_MIN and d.get("distinct") == 1:
                f["constant"].append({"cohort": cohort, "signal": s, "n": d["n"], "value": d["min"]})
            elif d.get("n", 0) >= 10:
                for side in ("max", "min"):
                    if d[f"share_at_{side}"] >= SATURATION:
                        f["saturated"].append({"cohort": cohort, "signal": s, "side": side, "value": d[side], "share": d[f"share_at_{side}"],
                                               "n": d["n"]})
        for slug in _top(cur, cohort, top_n):
            c = cur["companies"].get(slug, {})
            why = []
            for s, mx in MAX_INPUTS.items():
                n = c.get(f"{s}_inputs")
                if n is not None and n / mx < LOW_INPUTS:
                    why.append(f"{s} on {n} of {mx} inputs")
            if (c.get("years") or 0) == 1:
                why.append("one fiscal year of figures")
            if why:
                f["low_inputs"].append({"cohort": cohort, "slug": slug, "name": c.get("name"), "rank": cc["ranks"].get(slug), "why": why})
    for cohort, bc in base.get("cohorts", {}).items():
        if cohort not in cur["cohorts"]:
            f["cohorts"].append({"cohort": cohort, "event": "gone", "before": bc["size"], "now": None})
    f["movers"].sort(key=lambda m: (-(abs(m["change"]) if m["change"] is not None else 10**6), m["cohort"], m["slug"]))
    return f


def blocking(findings: dict) -> int:
    return sum(len(findings[k]) for k in BLOCKING)


def _cell(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.4g}"
    return str(v).replace("|", "\\|")


def _table(head: list[str], rows: list[list]) -> list[str]:
    if not rows:
        return ["_none_", ""]
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(_cell(x) for x in r) + " |" for r in rows), ""]


def render(findings: dict, base: dict, cur: dict, top_n: int = TOP_N, movers_n: int = MOVERS_N) -> str:
    b = blocking(findings)
    out = [f"# Release gate: score and ranking audit ({cur['created_at'][:10]})", "",
           f"Baseline: snapshot of {base.get('created_at', '?')[:19]} · current: {cur['created_at'][:19]} · ranked by {cur['rank_by']} · top {top_n} per cohort.", "",
           ("**Blocking findings: %d** (constant signals, distribution drift, low-input leaders). Review before publishing." % b) if b else
           "No blocking findings. Review the movers and saturated signals below.", "",
           "| Section | Findings |", "|---|---|", *(f"| {k} | {len(v)} |" for k, v in findings.items()), ""]
    out += ["## Movers", f"Rank change of {RANK_JUMP} places or more, or entering / leaving the top {top_n}.", ""]
    out += _table(["Cohort", "Company", "Before", "Now", "Change", "Event"],
                  [[m["cohort"], m["name"] or m["slug"], m["before"], m["now"], m["change"], m["event"]] for m in findings["movers"][:movers_n]])
    if len(findings["movers"]) > movers_n:
        out += [f"{len(findings['movers']) - movers_n} more not shown.", ""]
    out += ["## Saturated signals", f"{SATURATION:.0%} or more of a cohort at the minimum or maximum.", ""]
    out += _table(["Cohort", "Signal", "Side", "Value", "Share", "n"],
                  [[s["cohort"], s["signal"], s["side"], s["value"], f"{s['share']:.0%}", s["n"]] for s in findings["saturated"]])
    out += ["## Constant signals", f"One value across a cohort of {CONSTANT_MIN} or more companies.", ""]
    out += _table(["Cohort", "Signal", "Value", "n"], [[s["cohort"], s["signal"], s["value"], s["n"]] for s in findings["constant"]])
    out += ["## Leaders on low inputs", f"Top-{top_n} companies whose score rests on less than {LOW_INPUTS:.0%} of the inputs or one year.", ""]
    out += _table(["Cohort", "Rank", "Company", "Why"], [[x["cohort"], x["rank"], x["name"] or x["slug"], "; ".join(x["why"])] for x in findings["low_inputs"]])
    out += ["## Distribution drift", f"Median moved by more than {DRIFT_IQR:g} IQR, or coverage by more than {DRIFT_COVERAGE:.0%} of the cohort.", ""]
    out += _table(["Cohort", "Signal", "What", "Before", "Now"], [[d["cohort"], d["signal"], d["what"], d["before"], d["now"]] for d in findings["drift"]])
    out += ["## Cohorts", f"New, gone, or size changed by more than {COHORT_SIZE:.0%}.", ""]
    out += _table(["Cohort", "Event", "Before", "Now"], [[c["cohort"], c["event"], c["before"], c["now"]] for c in findings["cohorts"]])
    out += ["## Cohort sizes and the ranking signal", ""]
    out += _table(["Cohort", "Companies", f"{cur['rank_by']} n", "median", "p90", "at max"],
                  [[k, c["size"], c["signals"].get(cur["rank_by"], {}).get("n"), c["signals"].get(cur["rank_by"], {}).get("p50"),
                    c["signals"].get(cur["rank_by"], {}).get("p90"), c["signals"].get(cur["rank_by"], {}).get("share_at_max")]
                   for k, c in sorted(cur["cohorts"].items(), key=lambda kv: -kv[1]["size"])])
    out += ["Method: docs/methods/release-gate.md", ""]
    return "\n".join(out)


# ───────────────────────── database ─────────────────────────

def load(conn) -> list[dict]:
    """One dict per company with its latest scores, the DSS fundamentals category and the track-record values."""
    from app.dss.scoring import fundamentals
    rows = conn.execute(
        """select distinct on (s.company_id, s.score) s.company_id::text as cid, s.score, s.fiscal_year, s.value, s.zone, s.n_inputs,
                  c.slug, c.name, split_part(c.oics_code, '.', 1) as cohort
           from company_scores s join companies c on c.id = s.company_id
           where s.value is not null and c.merged_into_id is null
           order by s.company_id, s.score, s.fiscal_year desc""").fetchall()
    years = {r["cid"]: r["n"] for r in conn.execute(
        "select company_id::text as cid, count(*) as n from company_scores where score = 'quality' and value is not null group by 1").fetchall()}
    out: dict[str, dict] = {}
    zones: dict[str, dict] = {}
    for r in rows:
        c = out.setdefault(r["cid"], {"slug": r["slug"], "name": r["name"], "cohort": r["cohort"] or None, "years": years.get(r["cid"], 0)})
        c[r["score"]] = float(r["value"])
        c[f"{r['score']}_inputs"] = r["n_inputs"]
        zones.setdefault(r["cid"], {})[r["score"]] = {"value": float(r["value"]), "zone": r["zone"]}
    for cid, sc in zones.items():
        f = fundamentals(sc)
        if f:
            out[cid]["dss_fundamentals"] = f["score"]
    if conn.execute("select to_regclass('accuracy_company_state') is not null as x").fetchone()["x"]:
        for r in conn.execute("select company_id::text as cid, fv_margin, dss_total from accuracy_company_state").fetchall():
            if r["cid"] in out:
                if r["fv_margin"] is not None:
                    out[r["cid"]]["fv_margin"] = float(r["fv_margin"])
                if r["dss_total"] is not None:
                    out[r["cid"]]["dss_total"] = float(r["dss_total"])
    return list(out.values())


def current(top_n: int = TOP_N) -> dict:
    from app.db import connect
    with connect() as conn:
        return build_snapshot(load(conn), top_n)


def read(path: Path) -> dict:
    snap = json.loads(Path(path).read_text(encoding="utf-8"))
    if snap.get("kind") != SNAPSHOT_KIND:
        raise ValueError(f"{path} is not a release-gate snapshot")
    return snap


def write_json(snap: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snap, ensure_ascii=False, sort_keys=True, separators=(",", ":")), encoding="utf-8")
    return path


def latest_snapshot(d: Path) -> Path | None:
    files = sorted(Path(d).glob("snapshot-*.json"))
    return files[-1] if files else None


def weekly(d: Path = DEFAULT_DIR, top_n: int = TOP_N) -> dict:
    """Audit against the newest snapshot in d (when there is one), then freeze today's state; keep the last KEEP."""
    cur = current(top_n)
    day = cur["created_at"][:10]
    base_path = latest_snapshot(d)
    out = {"snapshot": None, "report": None, "blocking": None}
    if base_path:
        base = read(base_path)
        f = audit(base, cur, top_n)
        md = render(f, base, cur, top_n)
        for name in (f"audit-{day}.md", "audit-latest.md"):
            (Path(d) / name).write_text(md, encoding="utf-8")
        out.update(report=str(Path(d) / f"audit-{day}.md"), blocking=blocking(f), findings={k: len(v) for k, v in f.items()})
    out["snapshot"] = str(write_json(cur, Path(d) / f"snapshot-{day}.json"))
    for old in sorted(Path(d).glob("snapshot-*.json"))[:-KEEP]:
        old.unlink()
    for old in sorted(Path(d).glob("audit-2*.md"))[:-KEEP]:
        old.unlink()
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.release_gate")
    sub = ap.add_subparsers(dest="cmd", required=True)
    fz = sub.add_parser("freeze", help="write the current distributions and rankings as a JSON snapshot")
    fz.add_argument("--out", type=Path)
    fz.add_argument("--top", type=int, default=TOP_N)
    au = sub.add_parser("audit", help="compare the current state with a snapshot; Markdown report")
    au.add_argument("--baseline", type=Path, help="snapshot JSON (default: the newest in data/release-gate)")
    au.add_argument("--current", type=Path, help="compare with this snapshot instead of the database")
    au.add_argument("--out", type=Path)
    au.add_argument("--top", type=int, default=TOP_N)
    au.add_argument("--strict", action="store_true", help="exit 3 when blocking findings are there")
    wk = sub.add_parser("weekly", help="audit against the newest snapshot in --dir, then freeze")
    wk.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    wk.add_argument("--top", type=int, default=TOP_N)
    a = ap.parse_args(argv)
    if a.cmd == "freeze":
        snap = current(a.top)
        path = write_json(snap, a.out or DEFAULT_DIR / f"snapshot-{snap['created_at'][:10]}.json")
        print(f"snapshot: {path} ({len(snap['companies'])} companies, {len(snap['cohorts'])} cohorts)")
        return 0
    if a.cmd == "audit":
        base_path = a.baseline or latest_snapshot(DEFAULT_DIR)
        if not base_path:
            print("no baseline snapshot: run freeze first", file=sys.stderr)
            return 2
        base = read(base_path)
        cur = read(a.current) if a.current else current(a.top)
        f = audit(base, cur, a.top)
        md = render(f, base, cur, a.top)
        if a.out:
            a.out.parent.mkdir(parents=True, exist_ok=True)
            a.out.write_text(md, encoding="utf-8")
            print(f"report: {a.out}")
        else:
            print(md)
        b = blocking(f)
        print(f"findings: {', '.join(f'{k} {len(v)}' for k, v in f.items())}; blocking {b}", file=sys.stderr)
        return 3 if a.strict and b else 0
    print(json.dumps(weekly(a.dir, a.top)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
