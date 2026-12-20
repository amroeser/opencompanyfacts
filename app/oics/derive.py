"""Can the class of an industry label (SEC SIC description, Wikidata industry) be derived from the OICS definitions alone,
without the crosswalk lists? This measures it: every label used by a stored company is embedded with a local model and given
the OICS class whose name, aliases and definition are nearest; the result is compared with the crosswalk lists.

    python -m app.oics.derive [--model BAAI/bge-large-en-v1.5] [--show 25]

The crosswalk lists (sic_crosswalk.csv, wikidata_crosswalk.csv) are to be replaced by the derivation once it agrees on the
sector for at least REPLACE_AT of the companies; until then they stay, and this report says where both differ.
Measured on 2026-12-05 (483 labels, weighted by companies, sector / industry group / class):
    paraphrase-multilingual-MiniLM-L12-v2  0.80 / 0.69 / 0.37
    intfloat/multilingual-e5-large         0.82 / 0.75 / 0.43
    BAAI/bge-large-en-v1.5                 0.87 / 0.80 / 0.44
    Qwen/Qwen3-Embedding-0.6B              0.70 / 0.58 / 0.28"""
from __future__ import annotations

import argparse
import sys

import numpy as np

REPLACE_AT = 0.95
PREFIX = {"BAAI/bge-large-en-v1.5": ("Represent this sentence for searching relevant passages: ", ""), "intfloat/multilingual-e5-large": ("query: ", "passage: ")}


def node_text(n: dict, by_code: dict) -> str:
    parent = by_code.get(n["parent_code"])
    return "; ".join([n["name"], *n["aliases"][:12]]) + ". " + (n["definition"] or "") + (f" ({parent['name']})" if parent else "")


def agreement(pairs: list[tuple[str, str, int]]) -> dict[int, float]:
    """pairs: (derived code, list code, companies). Share of companies whose codes agree on the first k levels. Pure."""
    tot = sum(w for _, _, w in pairs) or 1
    return {k: round(sum(w for a, b, w in pairs if a.split(".")[:k] == b.split(".")[:k]) / tot, 3) for k in (1, 2, 3, 4)}


def main(argv: list[str]) -> int:
    from fastembed import TextEmbedding

    from app.db import connect
    from app.oics import nodes
    from app.oics.__main__ import sic_rules, wikidata_rules
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="BAAI/bge-large-en-v1.5")
    ap.add_argument("--show", type=int, default=25)
    a = ap.parse_args(argv)
    q, p = PREFIX.get(a.model, ("", ""))
    model = TextEmbedding(a.model)
    by_code = {n["code"]: n for n in nodes()}
    classes = [n for n in nodes() if n["level"] == "class"]
    nv = np.array(list(model.embed([p + node_text(n, by_code) for n in classes])))
    nv /= np.linalg.norm(nv, axis=1, keepdims=True)
    with connect() as conn:
        sic = conn.execute("select sic, max(sic_description) as d, count(*) as n from sec_company_meta where sic is not null and sic_description is not null group by 1").fetchall()
        wd = conn.execute("select industry_label as l, count(*) as n from companies where industry_scheme = 'wikidata' and industry_label is not null group by 1").fetchall()
    sics, wdr = sic_rules(), wikidata_rules()

    def by_sic(s: str) -> str | None:
        return next((c for pre, c, _ in sics if s.startswith(pre)), None)
    items = [(f"SIC {r['sic']} {r['d']}", r["d"], r["n"], by_sic(r["sic"])) for r in sic] + [(f"Wikidata {r['l']}", r["l"], r["n"], (wdr.get(r["l"].lower()) or (None,))[0]) for r in wd]
    items = [i for i in items if i[3]]
    qv = np.array(list(model.embed([q + i[1] for i in items])))
    qv /= np.linalg.norm(qv, axis=1, keepdims=True)
    best = [classes[int(j)]["code"] for j in (qv @ nv.T).argmax(axis=1)]
    pairs = [(b, i[3], i[2]) for b, i in zip(best, items)]
    ag = agreement(pairs)
    print(f"{a.model}: {len(items)} labels, agreement weighted by companies (sector, group, industry, class): {ag}")
    print("replace the lists:", "yes" if ag[1] >= REPLACE_AT else f"no (sector agreement {ag[1]} < {REPLACE_AT})")
    for (label, _, n, ref), b in sorted(((i, b) for i, b in zip(items, best) if b.split(".")[0] != i[3].split(".")[0]), key=lambda x: -x[0][2])[:a.show]:
        print(f"  {n:4d}  {label[:60]:60s} list {ref:16s} derived {b} {by_code[b]['name']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
