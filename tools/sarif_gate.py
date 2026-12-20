"""Fail when a CodeQL SARIF result is high severity (security-severity >= 7.0, or level "error").

    python3 tools/sarif_gate.py <dir-or-file> [--min 7.0] [--accepted .github/codeql/accepted.json]

Used in .github/workflows/security.yml while code scanning cannot receive uploads (private repository).
Lists every finding; exits 1 if any reaches the threshold and is not in the accepted list (reviewed findings, each
with a reason, matched by rule and file). Standard library only.
"""
import json
import sys
from pathlib import Path


def findings(path: Path):
    files = sorted(path.rglob("*.sarif")) if path.is_dir() else [path]
    for f in files:
        doc = json.loads(f.read_text(encoding="utf-8"))
        for run in doc.get("runs", []):
            rules = {}
            for comp in [run.get("tool", {}).get("driver", {}), *run.get("tool", {}).get("extensions", [])]:
                for r in comp.get("rules", []):
                    rules[r.get("id")] = r
            for res in run.get("results", []):
                rule = rules.get(res.get("ruleId"), {})
                sev = float((rule.get("properties") or {}).get("security-severity") or 0)
                level = res.get("level") or (rule.get("defaultConfiguration") or {}).get("level", "warning")
                loc = (res.get("locations") or [{}])[0].get("physicalLocation", {})
                where = f'{loc.get("artifactLocation", {}).get("uri", "?")}:{loc.get("region", {}).get("startLine", "?")}'
                yield sev, level, res.get("ruleId"), where, (res.get("message") or {}).get("text", "")


def main() -> int:
    args = sys.argv[1:]
    threshold = float(args[args.index("--min") + 1]) if "--min" in args else 7.0
    path = Path(args[0]) if args and not args[0].startswith("--") else Path("sarif")
    acc_file = Path(args[args.index("--accepted") + 1]) if "--accepted" in args else Path(".github/codeql/accepted.json")
    accepted = {(a["rule"], a["path"]) for a in json.loads(acc_file.read_text())["accepted"]} if acc_file.exists() else set()
    bad = 0
    for sev, level, rule, where, msg in findings(path):
        high = sev >= threshold or (sev == 0 and level == "error")
        ok = high and (rule, where.rsplit(":", 1)[0]) in accepted
        bad += high and not ok
        tag = "accepted" if ok else "FAIL" if high else "note"
        print(f"{tag:8s} {sev:4.1f} {level:7s} {rule} {where} {msg[:160]}")
    print(f"{bad} finding(s) at or above {threshold}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
