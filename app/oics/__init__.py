"""OICS — Open Industry Classification Standard (taxonomy) + our own company classification.

Taxonomy: OICS v0.4.0, licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Publisher and
source URL are read from the unchanged copy in app/oics/oics-v0.4.0.json and credited in NOTICE. Our company
assignments are our own (SIC / Wikidata crosswalks and keyword rules in this package), not the publisher's.
"""
import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
TAXONOMY_FILE = HERE / "oics-v0.4.0.json"
LEVELS = ("sector", "group", "industry", "class")

_META = json.loads(TAXONOMY_FILE.read_text(encoding="utf-8"))
SOURCE_URL = _META.get("url", "")
# CC BY 4.0 credit, built from the taxonomy file's own publisher metadata
ATTRIBUTION = (
    f'"Open Industry Classification Standard (OICS) v0.4.0" by {_META.get("publisher", "the OICS publisher")}, '
    f"{SOURCE_URL}, licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)."
)


@lru_cache(maxsize=1)
def taxonomy() -> dict:
    return json.loads(TAXONOMY_FILE.read_text(encoding="utf-8"))


def nodes() -> list[dict]:
    """Flatten the tree: code, level, class_id, name, parent_code, definition, aliases, sort_order, version."""
    tax = taxonomy()
    out: list[dict] = []

    def walk(n: dict, depth: int, parent: str | None) -> None:
        out.append({
            "code": n["code"], "level": LEVELS[depth], "class_id": n.get("id"), "name": n["name"],
            "parent_code": parent, "definition": n.get("desc"), "aliases": list(n.get("aliases") or []),
            "sort_order": len(out), "version": tax["version"],
        })
        for c in n.get("children") or []:
            walk(c, depth + 1, n["code"])

    for s in tax["tree"]:
        walk(s, 0, None)
    return out


def node_map() -> dict[str, dict]:
    return {n["code"]: n for n in nodes()}
