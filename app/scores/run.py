"""Compute scores + flat screener metrics for every company with standardised annual figures.

    .venv/bin/python -m app.scores [--company <slug>]

Idempotent: rows of a company are replaced in one transaction per company.
"""
import json
import sys
from collections import defaultdict

from psycopg.types.json import Jsonb

from app.db import connect
from app.financials.ratios import compute as compute_ratios
from app.scores.models import altman, beneish, classify, piotroski, quality

PER_SHARE = {"eps_basic", "eps_diluted", "dividends_per_share"}
SHARES = {"shares_weighted_basic", "shares_weighted_diluted", "shares_outstanding"}


def load(conn, slug: str | None):
    rows = conn.execute(
        """select fv.company_id::text as cid, fv.fiscal_year, fv.line_item_code as code, fv.value::float8 as value,
                  fv.currency, fv.source_filing_id::text as fid
           from financial_values fv join companies c on c.id = fv.company_id
           where fv.known_to is null and fv.fiscal_period = 'FY' and c.merged_into_id is null
             and (%s::text is null or c.slug = %s)""", (slug, slug)).fetchall()
    data: dict[str, dict[int, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    cur: dict[str, str] = {}
    sources: dict[tuple[str, int], str] = {}
    for r in rows:
        data[r["cid"]][r["fiscal_year"]][r["code"]] = r["value"]
        if r["code"] == "revenue" or r["cid"] not in cur:
            cur[r["cid"]] = r["currency"]
        sources[(r["cid"], r["fiscal_year"])] = r["fid"]
    meta = {r["id"]: r for r in conn.execute(
        "select id::text, industry_label, industry_scheme, industry_code from companies where id = any(%s::uuid[])", (list(data),)).fetchall()}
    return data, cur, sources, meta


def unit_of(code: str) -> str:
    return "per_share" if code in PER_SHARE else "shares" if code in SHARES else "currency"


def run_company(conn, cid: str, by_year: dict[int, dict[str, float]], currency: str | None, sources, meta) -> int:
    m = meta.get(cid, {})
    items = {c for v in by_year.values() for c in v}
    is_fin, is_man = classify(m.get("industry_label"), m.get("industry_scheme"), m.get("industry_code"), items)
    metrics, scores = [], []
    for y, vals in by_year.items():
        for code, value in vals.items():
            metrics.append((cid, y, code, "line_item", value, currency if unit_of(code) == "currency" else None, unit_of(code)))
    for r in compute_ratios(dict(by_year)):
        for y, e in r["values"].items():
            if e.get("value") is not None:
                metrics.append((cid, int(y), r["code"], "ratio", float(e["value"]), None, r["unit"]))
    for y in sorted(by_year):
        cur, prev, prev2 = by_year[y], by_year.get(y - 1), by_year.get(y - 2)
        src = sources.get((cid, y))
        res = {"piotroski": piotroski(cur, prev, prev2), "quality": quality(by_year, y), "beneish": beneish(cur, prev)}
        if is_fin:
            res["altman"] = {"value": None, "zone": None, "n_inputs": 0, "model": "not_applicable", "applicable": False,
                             "details": {"note": "Altman Z is not meaningful for banks and insurers"}}
            res["beneish"] = {**res["beneish"], "value": None, "zone": None, "applicable": False,
                              "details": {"note": "Beneish M is not meaningful for banks and insurers"}}
        else:
            res["altman"] = altman(cur, is_man)
        for name, s in res.items():
            details = {**s.get("details", {}), "source_filing_id": src, "classification": {"financial": is_fin, "manufacturing": is_man}}
            scores.append((cid, y, name, s.get("value"), s.get("zone"), s.get("model"), s.get("n_inputs"), s.get("applicable", True), Jsonb(details)))
            if s.get("value") is not None:
                code = {"piotroski": "piotroski_f", "altman": "altman_z", "beneish": "beneish_m", "quality": "quality_score"}[name]
                metrics.append((cid, y, code, "score", float(s["value"]), None, "score"))
    if _unchanged(conn, cid, metrics, scores):
        return len(metrics)  # same rows as stored: skip the delete + re-insert (~1M rows per run otherwise)
    conn.execute("delete from company_metrics where company_id = %s", (cid,))
    conn.execute("delete from company_scores where company_id = %s", (cid,))
    with conn.cursor() as c:
        c.executemany("insert into company_metrics (company_id, fiscal_year, code, kind, value, currency, unit) values (%s,%s,%s,%s,%s,%s,%s) on conflict do nothing", metrics)
        c.executemany("""insert into company_scores (company_id, fiscal_year, score, value, zone, model, n_inputs, applicable, details)
                         values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", scores)
    return len(metrics)


def _unchanged(conn, cid: str, metrics: list[tuple], scores: list[tuple]) -> bool:
    """True if the stored rows of the company equal what run_company would write (same end state, no writes needed).
    Metrics: the first row per (fiscal_year, code) wins, as with 'on conflict do nothing'. Any doubt (NaN, types that
    jsonb would change) compares unequal, and the rows are rewritten as before."""
    want_m: dict[tuple, tuple] = {}
    for _, y, code, kind, value, currency, unit in metrics:
        want_m.setdefault((y, code), (kind, value, currency, unit))
    have_m = {(r["fiscal_year"], r["code"]): (r["kind"], r["value"], r["currency"], r["unit"]) for r in conn.execute(
        "select fiscal_year, code, kind, value, currency, unit from company_metrics where company_id = %s", (cid,)).fetchall()}
    if want_m != have_m:
        return False
    try:
        want_s = {(y, name): (value, zone, model, n_inputs, applicable, json.loads(json.dumps(details.obj, allow_nan=False)))
                  for _, y, name, value, zone, model, n_inputs, applicable, details in scores}
    except (TypeError, ValueError):
        return False
    if len(want_s) != len(scores):
        return False
    have_s = {(r["fiscal_year"], r["score"]): (r["value"], r["zone"], r["model"], r["n_inputs"], r["applicable"], r["details"])
              for r in conn.execute("""select fiscal_year, score, value, zone, model, n_inputs, applicable, details
                                       from company_scores where company_id = %s""", (cid,)).fetchall()}
    return want_s == have_s


def main() -> None:
    slug = sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None
    with connect() as conn:
        data, cur, sources, meta = load(conn, slug)
        total = 0
        for i, (cid, by_year) in enumerate(data.items(), 1):
            total += run_company(conn, cid, by_year, cur.get(cid), sources, meta)
            conn.commit()
            if i % 50 == 0:
                print(f"  {i}/{len(data)} companies", flush=True)
        print(f"companies: {len(data)}, metric rows: {total}")
        print(conn.execute("""select score, count(*) filter (where value is not null) as computed, count(*) as rows
                              from company_scores group by 1 order by 1""").fetchall())


if __name__ == "__main__":
    main()
