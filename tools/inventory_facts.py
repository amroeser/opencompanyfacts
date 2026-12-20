"""Counts in the documentation, generated from the code: REST operations, MCP tools, jobs, migrations, sources, KPIs, gold cases.

A count in a Markdown file is written between markers and filled in by this script:

  inline:  <!-- fact:mcp_tools -->45<!-- /fact --> tools
  table:   <!-- facts:table --> ... <!-- /facts:table -->   (every fact with its description)

  python tools/inventory_facts.py           # rewrite the marked places in README.md and docs/**/*.md
  python tools/inventory_facts.py --check   # exit 1 when a marked value is stale, a marker names an unknown fact,
                                            # or a counted phrase ("45 tools") stands outside a marker
  python tools/inventory_facts.py --json    # the facts as JSON
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

INLINE = re.compile(r"<!-- fact:([a-z_]+) -->(.*?)<!-- /fact -->")
TABLE = re.compile(r"(<!-- facts:table -->\n)(.*?)(<!-- /facts:table -->)", re.S)
# phrases that state a count of something this script counts: they must carry a marker
CONTRACTS = {
    "mcp_tools": re.compile(r"\b\d[\d,]* (?:MCP )?tools\b|\b[Tt]ools \(\d[\d,]*\)"),
    "rest_operations": re.compile(r"\b\d[\d,]* (?:REST )?(?:API )?operations\b"),
    "migrations": re.compile(r"\b\d[\d,]* (?:database )?migrations\b"),
    "worker_jobs": re.compile(r"\b\d[\d,]* (?:worker |scheduled )jobs\b"),
}


def _rest_operations() -> int:
    from app.main import app
    spec = app.openapi()
    return sum(1 for d in spec["paths"].values() for m in d if m in ("get", "post", "put", "patch", "delete"))


def _mcp_tool_names() -> set[str]:
    from app.mcp_server import mcp
    return {t.name for t in asyncio.run(mcp.list_tools())}


def _mcp_tools() -> int:
    return len(_mcp_tool_names())


# A list of MCP tools in a document (between these markers) must name exactly the tools the server registers
TOOL_LIST = re.compile(r"<!-- mcp:tools -->(.*?)<!-- /mcp:tools -->", re.S)


def tool_list_problems(text: str, names: set[str]) -> list[str]:
    out = []
    for m in TOOL_LIST.finditer(text):
        listed = set(re.findall(r"`([a-z_]+)`", m[1]))
        out += [f"MCP tool '{t}' is missing from the tool list" for t in sorted(names - listed)]
        out += [f"MCP tool '{t}' in the tool list does not exist" for t in sorted(listed - names)]
    return out


def _migrations() -> tuple[int, str]:
    files = sorted((ROOT / "app" / "migrations").glob("*.sql"))
    return len(files), files[-1].name.split("_")[0] if files else "0000"


def facts() -> dict[str, dict]:
    """{name: {"value", "about"}}: everything is counted from the code and the repository files."""
    import yaml

    from app import worker
    from app.esg.mapping import KPIS
    from tools import gold_eval, source_inventory
    n_mig, last = _migrations()
    inv = source_inventory.inventory()
    catalog = yaml.safe_load((ROOT / "app" / "kpis" / "catalog.yaml").read_text("utf-8"))
    gold = sum(len(gold_eval.load(n)) for n in ("financials_pdf", "guidance", "esg", "supply_chain"))
    out = {
        "rest_operations": (_rest_operations(), "operations in the OpenAPI spec (app.main)"),
        "mcp_tools": (_mcp_tools(), "tools of the MCP server (app.mcp_server)"),
        "worker_jobs": (len(worker.JOBS), "jobs the worker knows (app.worker.JOBS)"),
        "migrations": (n_mig, "SQL migrations in app/migrations"),
        "latest_migration": (last, "number of the newest migration"),
        "sources_read": (sum(1 for e in inv["hosts"].values() if not e["replaced"]), "hosts that are read (docs/sources.md)"),
        "kpi_catalog": (len(catalog["kpis"]), "KPIs in the catalogue app/kpis/catalog.yaml"),
        "esg_kpis": (len(KPIS), "ESG key figures read from sustainability statements (app.esg.mapping)"),
        "gold_cases": (gold, "cases in the extractor gold sets (tests/gold)"),
    }
    return {k: {"value": v, "about": a} for k, (v, a) in out.items()}


def fmt(v) -> str:
    return f"{v:,}" if isinstance(v, int) else str(v)


def table(fs: dict) -> str:
    rows = ["| Count | Value | Counted from |", "|---|---|---|"]
    rows += [f"| {k} | {fmt(f['value'])} | {f['about']} |" for k, f in fs.items()]
    return "\n".join(rows) + "\n"


def documents() -> list[Path]:
    out = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *sorted((ROOT / "docs").rglob("*.md"))]
    # generated pages say so in their first lines (docs/mcp-errors.md has its title first): they are not counted
    return [p for p in out if p.exists() and "<!-- generated" not in "\n".join(p.read_text("utf-8").splitlines()[:5])]


def render(text: str, fs: dict) -> tuple[str, list[str]]:
    """The text with every marker filled in; unknown fact names are reported, not guessed."""
    unknown = sorted({m[1] for m in INLINE.finditer(text) if m[1] not in fs})
    text = INLINE.sub(lambda m: f"<!-- fact:{m[1]} -->{fmt(fs[m[1]]['value']) if m[1] in fs else m[2]}<!-- /fact -->", text)
    text = TABLE.sub(lambda m: m[1] + table(fs) + m[3], text)
    return text, unknown


def unmarked(text: str) -> list[str]:
    """Counted phrases outside a marker, e.g. "43 tools" written by hand."""
    bare = INLINE.sub("", TABLE.sub("", text))
    return [f"{name}: '{m[0]}'" for name, rx in CONTRACTS.items() for m in rx.finditer(bare)]


def problems(fs: dict | None = None) -> list[str]:
    fs = fs or facts()
    out = []
    for p in documents():
        text = p.read_text("utf-8")
        new, unknown = render(text, fs)
        rel = p.relative_to(ROOT).as_posix()
        out += [f"{rel}: unknown fact '{u}'" for u in unknown]
        if new != text:
            out.append(f"{rel}: counts are out of date: run python tools/inventory_facts.py")
        out += [f"{rel}: {u} written by hand: put it between <!-- fact:... --> markers" for u in unmarked(text)]
        if TOOL_LIST.search(text):
            out += [f"{rel}: {u}" for u in tool_list_problems(text, _mcp_tool_names())]
    return out


def main(argv: list[str]) -> int:
    fs = facts()
    if "--json" in argv:
        print(json.dumps({k: f["value"] for k, f in fs.items()}, indent=1))
        return 0
    if "--check" in argv:
        bad = problems(fs)
        for b in bad:
            print("FAIL", b)
        return 1 if bad else 0
    for p in documents():
        text = p.read_text("utf-8")
        new, unknown = render(text, fs)
        for u in unknown:
            print(f"unknown fact '{u}' in {p.relative_to(ROOT)}")
        if new != text:
            p.write_text(new, "utf-8")
            print(f"updated {p.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
