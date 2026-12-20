"""Source inventory: every host Open Company Facts reads, with its jobs, licence and conditions, generated into docs/sources.md.

  python tools/source_inventory.py           # write docs/sources.md
  python tools/source_inventory.py --check   # exit 1 when docs/sources.md is out of date or a read host has no terms

Inputs (the single sources of truth): app/source_targets.json (addresses the jobs read, checked against robots.txt every day
by app.blocked_sources, plus the regulation sources of app.regulation.sources), app/source_terms.json (licence and conditions
per host), app/robots_exceptions.json (documented APIs read despite a general robots.txt rule), and the per-issuer lists
(app/ir_sources*.json, app/consensus_sources.json, app/news_sources.json). Pure: no network, no database.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
APP = ROOT / "app"
DOC = ROOT / "docs" / "sources.md"
HOST_IN_CODE = re.compile(r"https?://((?:[a-z0-9-]+\.)+[a-z0-9-]+)")
ISSUER_LISTS = {
    "ir_sources.json": "issuer documents from investor-relations websites (curated by hand)",
    "ir_sources_de_index.json": "issuer documents of the DAX, MDAX and SDAX companies (curated list)",
    "consensus_sources.json": "analyst consensus that issuers publish on their own websites",
    "news_sources.json": "per-company news feeds, newswires and media feeds",
}


def _json(name: str) -> dict:
    return json.loads((APP / name).read_text("utf-8"))


def targets() -> list[dict]:
    from app.blocked_sources import targets as all_targets
    return all_targets()


def code_hosts(dirs: tuple[str, ...] = ("app", "tools")) -> dict[str, list[str]]:
    """{host: [files]} of every http(s) address written in the Python code."""
    out: dict[str, list[str]] = {}
    for d in dirs:
        for f in sorted((ROOT / d).rglob("*.py")):
            for m in HOST_IN_CODE.finditer(f.read_text("utf-8")):
                out.setdefault(m[1], [])
                rel = f.relative_to(ROOT).as_posix()
                if rel not in out[m[1]]:
                    out[m[1]].append(rel)
    return out


def terms_for(host: str, terms: dict) -> dict | None:
    """An exact entry, else the longest '.suffix' entry the host ends with."""
    if host in terms:
        return terms[host]
    best = max((k for k in terms if k.startswith(".") and host.endswith(k)), key=len, default=None)
    return terms[best] if best else None


def inventory() -> dict:
    listed = _json("source_targets.json")
    terms = _json("source_terms.json")["hosts"]
    exceptions = {(e["host"]): e for e in _json("robots_exceptions.json")["exceptions"]}
    hosts: dict[str, dict] = {}
    for t in targets():
        h = urlparse(t["url"]).hostname
        e = hosts.setdefault(h, {"host": h, "jobs": set(), "gives": [], "replaced": True, "ua": set()})
        e["jobs"] |= {j.strip() for j in t["job"].split(",")}
        if t["gives"] not in e["gives"]:
            e["gives"].append(t["gives"])
        e["replaced"] = e["replaced"] and bool(t.get("replaced"))
        if t.get("ua"):
            e["ua"].add(t["ua"])
    for h, e in hosts.items():
        e["terms"] = terms_for(h, terms)
        ex = exceptions.get(h)
        e["robots"] = f"exception: {ex['status'].replace('_', ' ')}" if ex else "robots.txt checked daily"
    issuer = {}
    for name, what in ISSUER_LISTS.items():
        if (APP / name).exists():
            text = (APP / name).read_text("utf-8")
            issuer[name] = {"what": what, "hosts": len(set(HOST_IN_CODE.findall(text)))}
    return {"hosts": dict(sorted(hosts.items())), "not_read": sorted(set(listed["not_read"])), "issuer_lists": issuer,
            "terms_keys": sorted(terms)}


def problems(inv: dict | None = None) -> list[str]:
    """Hosts in the code that the inventory does not know, read hosts without licence terms, terms of hosts nobody reads."""
    inv = inv or inventory()
    out = []
    known = set(inv["hosts"]) | set(inv["not_read"])
    for h, files in code_hosts().items():
        if h not in known:
            out.append(f"{h} in {', '.join(files)}: add it to app/source_targets.json (targets, or not_read for a mere link)")
    for h, e in inv["hosts"].items():
        if not e["terms"] or not all(e["terms"].get(k) for k in ("licence", "terms", "conditions")):
            out.append(f"{h}: no licence, terms and conditions in app/source_terms.json")
    for k in inv["terms_keys"]:
        if k.startswith("."):
            if not any(h.endswith(k) for h in inv["hosts"]):
                out.append(f"{k}: suffix entry in app/source_terms.json matches no host that is read")
        elif k not in inv["hosts"]:
            out.append(f"{k}: app/source_terms.json lists a host nothing reads")
    return out


def _cell(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def render(inv: dict | None = None) -> str:
    inv = inv or inventory()
    hosts = inv["hosts"]
    active = {h: e for h, e in hosts.items() if not e["replaced"]}
    jobs = sorted({j for e in active.values() for j in e["jobs"]})
    lines = [
        "<!-- generated by tools/source_inventory.py from app/source_targets.json, app/source_terms.json and app/robots_exceptions.json;",
        "     do not edit by hand: change the JSON files and run python tools/source_inventory.py -->",
        "# Sources",
        "",
        f"Open Company Facts reads **{len(active)} hosts** in **{len(jobs)} jobs**"
        + (f" ({len(hosts) - len(active)} more listed as replaced)" if len(hosts) > len(active) else "")
        + f", plus the issuer and news lists below. {len(inv['not_read'])} further hosts occur in the code only as links,"
        " namespaces or documentation addresses and are never fetched.",
        "",
        "Rules for every host: robots.txt and its Crawl-delay are obeyed (app/robots_gate.py, a daily check in"
        " app/blocked_sources.py reports a host that closes); the User-Agent names the project honestly; no proxies, relays or"
        " other ways around a block; a key-based API is used only with the key of this instance. A documented API whose operator"
        " invites programs although its robots.txt says otherwise is read only as listed in app/robots_exceptions.json.",
        "",
        "CI fails when the Python code names a host that is not listed here (tests/api/test_source_inventory.py).",
        "",
        "## Hosts that are read",
        "",
        "| Host | Jobs | What it gives | Licence | Conditions | robots.txt | Terms |",
        "|---|---|---|---|---|---|---|",
    ]
    for h, e in hosts.items():
        t = e["terms"] or {}
        gives = "; ".join(e["gives"]) + (" (replaced, kept for the record)" if e["replaced"] else "")
        cond = t.get("conditions", "**missing**") + (" (SEC User-Agent)" if "sec" in e["ua"] else "")
        lines.append(f"| {h} | {_cell(', '.join(sorted(e['jobs'])))} | {_cell(gives)} | {_cell(t.get('licence', '**missing**'))} | "
                     f"{_cell(cond)} | {e['robots']} | {('[terms](' + t['terms'] + ')') if t.get('terms') else ''} |")
    lines += ["", "## Issuer and news lists", "",
              "Documents of the issuers themselves (annual reports, notices, consensus pages) are mandatory or voluntary publications"
              " of the companies and are read from the addresses the lists name, under the same robots.txt rules. News items keep"
              " headline, link, date and publisher only.", "",
              "| List | What it holds | Hosts |", "|---|---|---|"]
    for name, x in inv["issuer_lists"].items():
        lines.append(f"| app/{name} | {x['what']} | {x['hosts']} |")
    lines += ["", "## Hosts that are not read", "",
              "Links, XML namespaces and documentation addresses in the code: " + ", ".join(inv["not_read"]) + ".", ""]
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    inv = inventory()
    bad = problems(inv)
    text = render(inv)
    if "--check" in argv:
        current = DOC.read_text("utf-8") if DOC.exists() else ""
        if current != text:
            bad.append("docs/sources.md is out of date: run python tools/source_inventory.py")
        for p in bad:
            print("FAIL", p)
        return 1 if bad else 0
    DOC.write_text(text, "utf-8")
    print(f"docs/sources.md: {len(inv['hosts'])} hosts")
    for p in bad:
        print("FAIL", p)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
