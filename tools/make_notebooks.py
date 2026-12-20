"""Write the teaching notebooks in notebooks/ (plain nbformat 4 JSON, no outputs).

    .venv/bin/python tools/make_notebooks.py

The notebooks use the generated Python SDK (sdk/python, package `opencompanyfacts`) against a local instance
(http://localhost:8765 by default; set OPENCOMPANYFACTS_URL and, for higher limits, OPENCOMPANYFACTS_API_KEY).
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "notebooks"

SETUP = '''# Setup: the SDK lives in sdk/python of this repository (pip install -e ../sdk/python)
import json
import os
import sys
sys.path.insert(0, os.path.abspath("../sdk/python"))  # works without installing the package

from opencompanyfacts import AuthenticatedClient, Client

BASE = os.environ.get("OPENCOMPANYFACTS_URL", "http://localhost:8765")
KEY = os.environ.get("OPENCOMPANYFACTS_API_KEY")  # optional; keep keys in the environment, never in a notebook
client = (AuthenticatedClient(base_url=BASE, token=KEY, prefix="", auth_header_name="X-API-Key", timeout=120)
          if KEY else Client(base_url=BASE, timeout=120))


def data(resp):
    """The JSON body of an SDK response (raises on errors, so a failed call never looks like empty data)."""
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.content[:300]!r}")
    return json.loads(resp.content)'''


def md(text: str) -> dict:
    return {"cell_type": "markdown", "metadata": {}, "source": text.strip("\n").splitlines(keepends=True)}


def code(text: str) -> dict:
    return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
            "source": text.strip("\n").splitlines(keepends=True)}


def notebook(cells: list[dict]) -> dict:
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                         "language_info": {"name": "python"}}, "nbformat": 4, "nbformat_minor": 5}


REGRESSION = notebook([
    md("""
# 1. Cross-sectional regression: what explains return on equity?

A first empirical exercise on open data. We take the latest fiscal year of every company in one index, read four
fundamentals from the screener, and estimate

$$ROE_i = \\beta_0 + \\beta_1\\,\\text{operating margin}_i + \\beta_2\\,\\text{net debt / EBITDA}_i + \\varepsilon_i$$

by ordinary least squares (OLS) with heteroscedasticity-robust (HC3) standard errors.

**Reproducibility:** note the date you ran this and the API version printed below. Values change when companies
publish new reports. Every value can be traced to its filing in the web app (Financials tab, source column).
"""),
    code(SETUP),
    code('''
from datetime import date
from opencompanyfacts.api.meta import stats_v1_stats_get as stats

s = data(stats.sync_detailed(client=client))
print(f"API {BASE}, run on {date.today()}: {s['filings']:,} filings from {s['companies']:,} companies")
'''),
    md("## Data: one row per company (latest fiscal year)"),
    code('''
import pandas as pd
from opencompanyfacts.api.screener import screener_v1_screener_get as screener

INDEX = os.environ.get("OPENCOMPANYFACTS_INDEX", "DAX")  # try MDAX, SDAX, AEX, CAC40 ... (GET /v1/indices)
cols = ["revenue", "operating_margin", "roe", "net_debt_to_ebitda", "quality_score"]
body = data(screener.sync_detailed(client=client, index=INDEX, columns=cols, limit=500))
df = pd.DataFrame([{"name": r["name"], "country": r["country_code"], "year": r["fiscal_year"], **r["values"]} for r in body["items"]])
print(f"{len(df)} companies in {INDEX}; notes from the API: {body.get('notes')}")
df.head()
'''),
    md("""
## Cleaning

Banks and insurers have no meaningful operating margin or EBITDA, and a few values are extreme. We drop missing
values and winsorise at the 5th and 95th percentile. Write down every cleaning step in your paper.
"""),
    code('''
d = df.dropna(subset=["roe", "operating_margin", "net_debt_to_ebitda"]).copy()
for c in ["roe", "operating_margin", "net_debt_to_ebitda"]:
    lo, hi = d[c].quantile([0.05, 0.95])
    d[c] = d[c].clip(lo, hi)
print(f"{len(d)} of {len(df)} companies remain")
d.describe().T[["mean", "std", "min", "max"]]
'''),
    md("## Estimation"),
    code('''
import statsmodels.formula.api as smf

model = smf.ols("roe ~ operating_margin + net_debt_to_ebitda", data=d).fit(cov_type="HC3")
print(model.summary())
'''),
    md("""
## Interpretation (write your own)

- Sign and size of $\\beta_1$: how much higher is ROE for a one-percentage-point higher operating margin?
- Is leverage ($\\beta_2$) significant once margins are controlled for? Why might ROE rise with leverage?
- With ~40 observations, how much do you trust the standard errors? Re-run with `INDEX = "MDAX"` and compare.
"""),
])

RAG = notebook([
    md("""
# 2. Retrieval with citations: how do companies describe one topic?

Retrieval-augmented generation (RAG) means: find the relevant passages first, then let a language model answer
**only** from them, with citations. This notebook does the retrieval part with the Open Company Facts search API and
builds a prompt you can paste into any model. Every passage keeps its filing id, character offset and page, so a
claim in your paper can link back to the exact place in the report.
"""),
    code(SETUP),
    md("## Step 1: find annual reports with text for a few companies"),
    code('''
from opencompanyfacts.api.companies import resolve_companies_v1_companies_resolve_post as resolve
from opencompanyfacts.models import ResolveRequest

names = ["ASML Holding NV", "SAP SE", "Siemens Aktiengesellschaft", "Novo Nordisk A/S"]
res = data(resolve.sync_detailed(client=client, body=ResolveRequest.from_dict({"items": [{"value": n} for n in names]})))
companies = [r["company"] for r in res["results"] if r["status"] == "matched"]
for r in res["results"]:
    print(f"{r['input']:<32} {r['status']:<10} {(r.get('company') or {}).get('slug', '')}")
'''),
    code('''
from opencompanyfacts.api.filings import company_filings_v2_v1_companies_company_id_filings_get as company_filings

def latest_ar_with_text(company_id):
    rows = data(company_filings.sync_detailed(company_id, client=client, limit=200))
    rows = rows["items"] if isinstance(rows, dict) else rows
    return next((f for f in rows if f["type_code"] == "AR" and f["has_text"]), None)

reports = {c["name"]: latest_ar_with_text(c["id"]) for c in companies}
reports = {k: v for k, v in reports.items() if v}
for k, v in reports.items():
    print(f"{k:<32} {v['title']}")
'''),
    md("## Step 2: one query across all reports (batch search)"),
    code('''
from opencompanyfacts.api.search import batch_search_v1_search_batch_post as batch_search
from opencompanyfacts.models import BatchSearchRequest

QUESTION = "How does the company describe its climate targets?"
QUERY = "climate targets emissions reduction"
hits = data(batch_search.sync_detailed(client=client, body=BatchSearchRequest.from_dict(
    {"q": QUERY, "filing_ids": [r["id"] for r in reports.values()], "k_per_filing": 3})))
for f in hits["filings"]:
    print(f"\\n## {f['company_name']}  ({len(f['passages'])} passages)")
    for p in f["passages"]:
        page = f", p. {p['page_from']}" if p.get("page_from") else ""
        print(f"- [{f['filing_id'][:8]}@{p['char_start']}{page}] {p['snippet'][:200]}")
'''),
    md("## Step 3: a grounded prompt (paste it into a model of your choice)"),
    code('''
context = []
for f in hits["filings"]:
    for p in f["passages"]:
        cite = f"{f['company_name']}, {f['filing_title']}, offset {p['char_start']}"
        context.append(f"[{len(context) + 1}] ({cite})\\n{p['snippet'].replace('<<', '').replace('>>', '')}")
prompt = (
    "Answer the question using ONLY the numbered passages. Cite passages like [2]. "
    "If the passages do not answer it, say so.\\n\\n"
    f"Question: {QUESTION}\\n\\nPassages:\\n" + "\\n\\n".join(context)
)
print(prompt[:3000])
'''),
    md("""
**Check the model's answer:** open each cited passage in the web app (`/filings/<id>?at=<offset>`) and verify the claim.
A model can still misread a passage; the citation lets you and your reader check it.
"""),
])

PEERS = notebook([
    md("""
# 3. Peer comparison: margins and returns side by side

Pick a company, let the API find peers in the same industry (SIC group or OICS class), and compare ratios over time. Ratios are computed
from reported line items; every input value carries its source filing.
"""),
    code(SETUP),
    code('''
import pandas as pd
from opencompanyfacts.api.financials import ratios_v1_companies_key_ratios_get as ratios
from opencompanyfacts.api.screener import industry_peers_v1_companies_key_peers_industry_get as industry_peers

COMPANY = "asml-holding-n-v"
body = data(industry_peers.sync_detailed(COMPANY, client=client, limit=10))
peer_list = [p for p in body["items"] if not p.get("is_self")][:6]
print("Peer basis:", body["basis_label"])
print("Peers:", ", ".join(p["name"] for p in peer_list))
'''),
    code('''
def ratio_table(slug, codes=("gross_margin", "operating_margin", "roe", "net_debt_to_ebitda")):
    body = data(ratios.sync_detailed(slug, client=client))
    out = {}
    for r in body["ratios"]:
        if r["code"] in codes:
            out[r["code"]] = {int(y): v["value"] for y, v in r["values"].items() if v and v.get("value") is not None}
    return pd.DataFrame(out)

frames = {COMPANY: ratio_table(COMPANY)}
for p in peer_list:
    try:
        frames[p["slug"]] = ratio_table(p["slug"])
    except RuntimeError as e:  # a peer without financials
        print(p["name"], e)
panel = pd.concat(frames, names=["company", "year"]).sort_index()
panel.tail(12)
'''),
    md("## Latest year, ranked"),
    code('''
latest = panel.groupby(level="company").tail(1).droplevel("year")
pct = ["gross_margin", "operating_margin", "roe"]
latest.sort_values("operating_margin", ascending=False).assign(**{c: latest[c].map("{:.1%}".format) for c in pct if c in latest})
'''),
    md("## Margin over time"),
    code('''
ax = panel["operating_margin"].unstack("company").sort_index().plot(marker="o", figsize=(9, 4), title="Operating margin")
ax.yaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
'''),
    md("""
**Questions for discussion:** Are the peers really comparable (business model, currency, fiscal year end)? Which
differences come from accounting choices rather than performance? Save the query you used as a *saved search* in the
web app so a reader can repeat it.
"""),
])


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, nb in (("01_regression.ipynb", REGRESSION), ("02_rag_citations.ipynb", RAG), ("03_peers.ipynb", PEERS)):
        (OUT / name).write_text(json.dumps(nb, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
