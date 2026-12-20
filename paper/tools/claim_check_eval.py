"""Experiment: does the numeric claim check (app.ai.grounding.check) catch wrong figures?

    PYTHONPATH=. .venv/bin/python paper/tools/claim_check_eval.py > paper/data/claim_check.json

For a random sample of companies, the real context the report pipeline builds (stored figures) is rendered. For each
figure, sentences are written the way analysts write numbers (full value, millions, billions with one decimal) and
then perturbed. A perturbation counts as caught when the checker lists the number as unverified. True sentences
measure the false-alarm rate. No language model is involved: the experiment isolates the deterministic check.
"""
import json
import random
from datetime import datetime, timezone

from app.ai import grounding
from app.db import connect

SEED = 20261108
N_COMPANIES = 60
CODES = ["revenue", "ebit", "net_income", "operating_cash_flow", "total_assets", "total_equity"]
PERTURB = {  # name -> function on the true value
    "+0.5 %": lambda v: v * 1.005,
    "+2 %": lambda v: v * 1.02,
    "-5 %": lambda v: v * 0.95,
    "+10 %": lambda v: v * 1.10,
    "x10 (unit slip)": lambda v: v * 10,
    "digits swapped": None,  # handled below
}


def fmt(v: float, style: str) -> str:
    if style == "full":
        return f"{v:,.0f}"
    if style == "millions":
        return f"{v / 1e6:,.0f} million"
    return f"{v / 1e9:,.1f} billion"


def swap_digits(s: str) -> str | None:
    """Swap the first two different adjacent digits (a typical transcription error)."""
    ch = list(s)
    idx = [i for i, c in enumerate(ch) if c.isdigit()]
    for a, b in zip(idx, idx[1:]):
        if b == a + 1 and ch[a] != ch[b]:
            ch[a], ch[b] = ch[b], ch[a]
            return "".join(ch)
    return None


def main() -> None:
    rnd = random.Random(SEED)
    with connect() as conn:
        pool = [r["company_id"] for r in conn.execute(
            """select company_id::text from financial_values where known_to is null and line_item_code = 'revenue'
               and value > 1e9 and fiscal_year >= 2021 group by company_id having count(distinct fiscal_year) >= 3""").fetchall()]
        sample = rnd.sample(sorted(pool), min(N_COMPANIES, len(pool)))
        cases = []
        for cid in sample:
            try:
                blocks, cur = grounding.figures(conn, cid, years=4, codes=CODES)
            except Exception:
                continue
            blocks = [b for b in blocks if abs(b["value"]) >= 1e8]
            if not blocks:
                continue
            context, cmap = grounding.render(blocks)
            for b in blocks:
                style = rnd.choice(["full", "millions", "billions"])
                true_s = fmt(b["value"], style)
                variants = {"true": true_s}
                for name, f in PERTURB.items():
                    variants[name] = swap_digits(true_s) if f is None else fmt(f(b["value"]), style)
                for name, s in variants.items():
                    if s is None or (name != "true" and s == true_s):
                        continue  # perturbation invisible at this precision: counted separately
                    sent = f"{b['line_item']} was {cur or ''} {s} in fiscal {b['fiscal_year']} [F1]."
                    res = grounding.check(sent, context, cmap)
                    cases.append({"company": cid, "style": style, "variant": name, "flagged": bool(res["unverified_numbers"])})
    by = {}
    for c in cases:
        d = by.setdefault(c["variant"], {"n": 0, "flagged": 0})
        d["n"] += 1
        d["flagged"] += c["flagged"]
    by_style = {}
    for c in cases:
        if c["variant"] == "true":
            continue
        d = by_style.setdefault(c["style"], {"n": 0, "flagged": 0})
        d["n"] += 1
        d["flagged"] += c["flagged"]
    print(json.dumps({"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "seed": SEED,
                      "companies_sampled": len(sample), "sentences": len(cases), "by_variant": by,
                      "perturbed_by_style": by_style}, indent=2))


if __name__ == "__main__":
    main()
