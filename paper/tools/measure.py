"""Measurements reported in the paper. Read-only; run against a local instance.

    .venv/bin/python paper/tools/measure.py > paper/data/measurements.json

Every number in the paper's tables comes from this file. The output records the date and time of the run.
"""
import json
import random
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.db import connect

API = "http://localhost:8765"
ROOT = Path(__file__).resolve().parents[2]


def q(conn, sql, *args):
    return conn.execute(sql, args).fetchall()


def one(conn, sql, *args):
    return conn.execute(sql, args).fetchone()


def coverage(conn) -> dict:
    out = {}
    out["companies_total"] = one(conn, "select count(*) n from companies where merged_into_id is null")["n"]
    out["companies_with_filings"] = one(conn, "select count(distinct company_id) n from filings")["n"]
    out["filings_total"] = one(conn, "select count(*) n from filings")["n"]
    out["filings_by_source"] = {r["key"]: r["n"] for r in q(conn, """select s.key, count(*) n from filings f
        join sources s on s.id = f.source_id group by s.key order by n desc""")}
    out["countries_with_filings"] = one(conn, """select count(distinct c.country_code) n from companies c
        where exists (select 1 from filings f where f.company_id = c.id) and c.country_code is not null""")["n"]
    out["filings_with_text"] = one(conn, "select count(distinct filing_id) n from filing_texts where is_current")["n"]
    out["text_chunks"] = one(conn, "select count(*) n from filing_chunks")["n"]
    out["chunks_with_embedding"] = one(conn, "select count(*) n from filing_chunks where embedding is not null")["n"]
    out["xbrl_facts"] = one(conn, "select count(*) n from xbrl_facts")["n"]
    fv = one(conn, """select count(*) n, count(distinct company_id) companies, count(distinct line_item_code) items
                      from financial_values where known_to is null""")
    out["financial_values_current"] = fv["n"]
    out["financial_values_companies"] = fv["companies"]
    out["financial_values_line_items"] = fv["items"]
    out["financial_values_superseded"] = one(conn, "select count(*) n from financial_values where known_to is not null")["n"]
    out["financial_values_by_method"] = {r["method"] or "unknown": r["n"] for r in q(conn, """select method, count(*) n
        from financial_values where known_to is null group by method order by n desc""")}
    out["fiscal_years"] = {str(r["fiscal_year"]): r["n"] for r in q(conn, """select fiscal_year, count(distinct company_id) n
        from financial_values where known_to is null and fiscal_year between 2015 and 2026 group by 1 order by 1""")}
    out["doc_tables"] = one(conn, "select count(*) n from doc_tables")["n"]
    out["kpi_values"] = one(conn, "select count(*) n from kpi_values")["n"]
    return out


def quality(conn) -> dict:
    out = {}
    r = one(conn, """select count(*) filter (where qc_status = 'passed') passed,
                            count(*) filter (where 'bs_not_balanced' = any(qc_flags)) unbalanced,
                            count(*) filter (where qc_status is null or qc_status = 'unchecked') unchecked,
                            count(*) total
                     from financial_values where known_to is null and line_item_code = 'total_assets'""")
    out["balance_check"] = dict(r)
    out["qc_status_all_current"] = {r["qc_status"] or "none": r["n"] for r in q(conn, """select qc_status, count(*) n
        from financial_values where known_to is null group by 1 order by n desc""")}
    flags = q(conn, """select f, count(*) n from financial_values, unnest(qc_flags) f
                       where known_to is null group by f order by n desc limit 12""")
    out["qc_flags_top"] = {r["f"]: r["n"] for r in flags}
    # balance check per method (XBRL vs PDF)
    out["balance_check_by_method"] = {r["method"] or "unknown": {"passed": r["passed"], "total": r["total"]} for r in q(conn, """
        select method, count(*) filter (where qc_status = 'passed') passed, count(*) total
        from financial_values where known_to is null and line_item_code = 'total_assets' group by method""")}
    pages = json.loads((ROOT / "app" / "financials_pdf" / "pages.json").read_text())
    auto = [v for v in pages.values() if isinstance(v, dict) and v.get("auto")]
    manual = [v for v in pages.values() if isinstance(v, dict) and not v.get("auto")]
    out["pdf_page_maps"] = {"auto_total": len(auto), "auto_accepted": sum(1 for v in auto if not v.get("rejected")),
                            "auto_rejected": sum(1 for v in auto if v.get("rejected")), "manual": len(manual)}
    out["pdf_reports_with_values"] = one(conn, """select count(distinct source_filing_id) n from financial_values
        where known_to is null and method like 'pdf%%'""")["n"]
    out["pdf_companies_with_values"] = one(conn, """select count(distinct company_id) n from financial_values
        where known_to is null and method like 'pdf%%'""")["n"]
    # point in time: is known_from the publication date of the source filing? (deterministic 1 % sample)
    out["known_from_vs_release"] = {r["key"]: {"n": r["n"], "at_release": r["at_release"]} for r in q(conn, """
        select s.key, count(*) n, count(*) filter (where fv.known_from::date <= f.released_at::date + 1) at_release
        from financial_values fv join filings f on f.id = fv.source_filing_id join sources s on s.id = f.source_id
        where fv.known_to is null and fv.method <> 'derived' and ('x' || left(md5(fv.id::text), 2))::bit(8)::int < 3
        group by 1 order by n desc""")}
    return out


def latency(n: int = 40) -> dict:
    routes = {
        "company profile": "/v1/companies/sap-se",
        "standardised financials": "/v1/companies/sap-se/financials",
        "ratios": "/v1/companies/sap-se/ratios",
        "full-text search": "/v1/search?q=share%20buyback&limit=10",
        "company autocomplete": "/v1/companies/autocomplete?q=sie",
        "DCF valuation": "/v1/companies/sap-se/analysis/dcf",
    }
    out = {}
    with httpx.Client(base_url=API, timeout=60, headers={"X-Forwarded-For": "127.0.0.1"}) as c:
        for name, path in routes.items():
            st = c.get(path).status_code  # warm-up
            ts = []
            for _ in range(n):
                t = time.perf_counter()
                r = c.get(path)
                ts.append((time.perf_counter() - t) * 1000)
                if r.status_code == 429:
                    time.sleep(1)
            ts.sort()
            out[name] = {"path": path, "status": st, "n": n, "p50_ms": round(statistics.median(ts), 1),
                         "p95_ms": round(ts[int(0.95 * (n - 1))], 1)}
    return out


def main() -> None:
    random.seed(20261108)
    with connect() as conn:
        res = {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "coverage": coverage(conn), "quality": quality(conn)}
    res["latency"] = latency()
    print(json.dumps(res, indent=2, default=str))


if __name__ == "__main__":
    main()
