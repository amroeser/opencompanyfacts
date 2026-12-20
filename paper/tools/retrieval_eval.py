"""Experiment: does passage search find the passage that answers a factual question about a filing?

    PYTHONPATH=. .venv/bin/python paper/tools/retrieval_eval.py > paper/data/retrieval.json

Question set (built automatically, so it can be rebuilt and audited):
  1. Draw companies at random whose filing text is fully embedded and who have a standardised value for revenue,
     net income or total assets, taken from one of their own annual reports.
  2. Two query forms per question: the natural question "What was the <item> of <company> in fiscal year <year>?"
     and the keyword query "<item> <year>" an agent typically sends to a search tool. Search is restricted to the
     company, as an AI agent using the company-scoped search tool would do.
  3. Relevant passages (silver labels): every text chunk of the company that contains the reported figure as written
     in reports: in millions or thousands, with comma or point as thousands separator. Questions without any such
     chunk are dropped and counted.
Metrics: hit rate at k (a relevant chunk among the first k results) for k = 1, 5, 10, and mean reciprocal rank
(MRR) over the first 10 results, for full-text, vector and hybrid search.
"""

import json
import random
import re
import time
from datetime import datetime, timezone

import httpx

from app.db import connect

API = "http://localhost:8765"
SEED = 20261108
PER_ITEM = 25
ITEMS = {"revenue": "revenue", "net_income": "net income", "total_assets": "total assets"}
MODES = ("text", "vector", "hybrid")


def patterns(v: float) -> list[re.Pattern]:
    out = []
    for scale in (1e6, 1e3):
        n = round(abs(v) / scale)
        if n < 1000:
            continue
        s = f"{n:,}"
        for sep in (",", "."):
            t = s.replace(",", sep)
            out.append(re.compile(rf"(?<![\d.,]){re.escape(t)}(?![\d]|[.,]\d)"))
    return out


def main() -> None:
    rnd = random.Random(SEED)
    questions, dropped = [], 0
    with connect() as conn:
        for code, label in ITEMS.items():
            rows = conn.execute(
                """select distinct on (fv.company_id) fv.company_id::text as cid, c.name, fv.fiscal_year, fv.value
                   from financial_values fv
                   join companies c on c.id = fv.company_id
                   join filings f on f.id = fv.source_filing_id
                   join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
                   where fv.known_to is null and fv.line_item_code = %s and abs(fv.value) >= 1e8
                     and fv.fiscal_period = 'FY'
                     and exists (select 1 from filing_chunks ch where ch.company_id = fv.company_id)
                     and not exists (select 1 from filing_chunks ch where ch.company_id = fv.company_id and ch.embedding is null)
                   order by fv.company_id, fv.fiscal_year desc""",
                (code,),
            ).fetchall()
            rnd.shuffle(rows)
            taken = 0
            for r in rows:
                if taken >= PER_ITEM:
                    break
                pats = patterns(float(r["value"]))
                if not pats:
                    continue
                likes = list({p.pattern.split("(?<![\\d.,])")[1].split("(?![")[0].replace("\\", "") for p in pats})
                cand = conn.execute(
                    "select id::text, content from filing_chunks where company_id = %s and content like any(%s)",
                    (r["cid"], [f"%{x}%" for x in likes]),
                ).fetchall()
                rel = {c["id"] for c in cand if any(p.search(c["content"]) for p in pats)}
                if not rel:
                    dropped += 1
                    continue
                taken += 1
                questions.append(
                    {
                        "item": code,
                        "company_id": r["cid"],
                        "company": r["name"],
                        "fiscal_year": r["fiscal_year"],
                        "question": f"What was the {label} of {r['name']} in fiscal year {r['fiscal_year']}?",
                        "relevant": sorted(rel),
                    }
                )
    FORMS = {"question": lambda qd: qd["question"], "keywords": lambda qd: f"{ITEMS[qd['item']]} {qd['fiscal_year']}"}
    results = {(f, m): [] for f in FORMS for m in MODES}
    with httpx.Client(base_url=API, timeout=120) as c:
        for qd in questions:
            for f, make in FORMS.items():
                for m in MODES:
                    for _ in range(5):
                        resp = c.get("/v1/search", params={"q": make(qd), "mode": m, "company": qd["company_id"], "k": 10})
                        if resp.status_code != 429:
                            break
                        time.sleep(2)
                    ids = [h["chunk_id"] for h in resp.json()] if resp.status_code == 200 else []
                    rank = next((i + 1 for i, h in enumerate(ids) if h in set(qd["relevant"])), None)
                    results[(f, m)].append({"item": qd["item"], "rank": rank, "mode_used": (resp.json()[0]["mode"] if ids else None)})

    def summary(rs):
        n = len(rs)
        return {
            "n": n,
            **{f"hit@{k}": round(sum(1 for r in rs if r["rank"] and r["rank"] <= k) / n, 3) for k in (1, 5, 10)},
            "mrr@10": round(sum(1 / r["rank"] for r in rs if r["rank"]) / n, 3),
        }

    out = {
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": SEED,
        "questions": len(questions),
        "dropped_without_label": dropped,
        "relevant_per_question_median": sorted(len(q["relevant"]) for q in questions)[len(questions) // 2],
        "overall": {f: {m: summary(results[(f, m)]) for m in MODES} for f in FORMS},
        "by_item": {f: {m: {it: summary([r for r in results[(f, m)] if r["item"] == it]) for it in ITEMS} for m in MODES} for f in FORMS},
        "modes_used": sorted({r["mode_used"] for rs in results.values() for r in rs if r["mode_used"]}),
        "ranks": {f: {m: [r["rank"] for r in results[(f, m)]] for m in MODES} for f in FORMS},
    }
    print(json.dumps(out, indent=2))
    with open("paper/data/retrieval_questions.json", "w") as f:
        json.dump(questions, f, indent=1)


if __name__ == "__main__":
    main()
