"""XBRL facts from filings.xbrl.org xBRL-JSON -> xbrl_facts + standardised financial_values (with QC).

    .venv/bin/python -m app.facts

Only facts whose period ends on the filing's own period end are standardised (as first reported;
comparatives in later filings are restatements and are kept for a later 'restated' view).
Mappings are public and versioned (MAPPING_VERSION); see LINE_ITEMS / CONCEPTS below.
"""
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx
from psycopg.types.json import Jsonb

from app.db import connect

FXO = "https://filings.xbrl.org"
UA = "opencompanyfacts/0.1 (open-source research project)"
OBJECTS = Path(__file__).resolve().parent.parent / "data" / "objects"
MAPPING_VERSION = "2026.11-0"

# code, name, statement, depth, sort, parent
LINE_ITEMS = [
    ("revenue", "Revenue", "IS", 0, 10, None),
    ("gross_profit", "Gross profit", "IS", 0, 20, None),
    ("operating_income", "Operating profit", "IS", 0, 30, None),
    ("profit_before_tax", "Profit before tax", "IS", 0, 40, None),
    ("income_tax", "Income tax expense", "IS", 1, 45, "profit_before_tax"),
    ("net_income", "Net income", "IS", 0, 50, None),
    ("net_income_parent", "Attributable to owners of the parent", "IS", 1, 55, "net_income"),
    ("eps_basic", "Earnings per share, basic", "IS", 0, 60, None),
    ("total_assets", "Total assets", "BS", 0, 110, None),
    ("cash", "Cash and cash equivalents", "BS", 1, 115, "total_assets"),
    ("total_liabilities", "Total liabilities", "BS", 0, 120, None),
    ("total_equity", "Total equity", "BS", 0, 130, None),
    ("operating_cash_flow", "Cash flow from operating activities", "CF", 0, 210, None),
    ("capex", "Purchase of property, plant and equipment", "CF", 1, 215, "operating_cash_flow"),
]
# line item -> IFRS concepts in priority order
CONCEPTS = {
    "revenue": ["ifrs-full:Revenue", "ifrs-full:RevenueFromContractsWithCustomers"],
    "gross_profit": ["ifrs-full:GrossProfit"],
    "operating_income": ["ifrs-full:ProfitLossFromOperatingActivities"],
    "profit_before_tax": ["ifrs-full:ProfitLossBeforeTax"],
    "income_tax": ["ifrs-full:IncomeTaxExpenseContinuingOperations"],
    "net_income": ["ifrs-full:ProfitLoss"],
    "net_income_parent": ["ifrs-full:ProfitLossAttributableToOwnersOfParent"],
    "eps_basic": ["ifrs-full:BasicEarningsLossPerShare"],
    "total_assets": ["ifrs-full:Assets"],
    "cash": ["ifrs-full:CashAndCashEquivalents"],
    "total_liabilities": ["ifrs-full:Liabilities"],
    "total_equity": ["ifrs-full:Equity"],
    "operating_cash_flow": ["ifrs-full:CashFlowsFromUsedInOperatingActivities"],
    "capex": ["ifrs-full:PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"],
}
INSTANT = {"total_assets", "cash", "total_liabilities", "total_equity"}

client = httpx.Client(headers={"User-Agent": UA}, timeout=180, follow_redirects=True)


def get_json(url: str) -> dict:
    for attempt in range(5):
        time.sleep(2.0 * (2 ** attempt if attempt else 1))
        try:
            r = client.get(url)
        except httpx.TransportError:
            continue
        if r.status_code == 429 or r.status_code >= 500:
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"giving up on {url}")


def seed_line_items(conn) -> None:
    for code, name, st, depth, sort, _parent in LINE_ITEMS:
        conn.execute(
            """insert into line_item_definitions (code, name, statement, parent_code, depth, sort_order)
               values (%s,%s,%s,%s,%s,%s) on conflict (code) do update set name = excluded.name,
               statement = excluded.statement, depth = excluded.depth, sort_order = excluded.sort_order""",
            (code, name, st, None, depth, sort),
        )
    for code, _, _, _, _, parent in LINE_ITEMS:
        if parent:
            conn.execute("update line_item_definitions set parent_code = %s where code = %s", (parent, code))
    for code, concepts in CONCEPTS.items():
        for prio, c in enumerate(concepts):
            tax, name = c.split(":")
            conn.execute(
                """insert into concept_mappings (taxonomy, concept, line_item_code, priority, mapping_version)
                   values (%s,%s,%s,%s,%s) on conflict do nothing""",
                (tax, name, code, prio * 10, MAPPING_VERSION),
            )


def parse_period(p: str) -> tuple[date | None, date, bool]:
    """xBRL-JSON period: 'YYYY-MM-DDT00:00:00/YYYY-MM-DDT00:00:00' (end exclusive) or an instant."""
    if "/" in p:
        a, b = p.split("/")
        return date.fromisoformat(a[:10]), date.fromisoformat(b[:10]) - timedelta(days=1), False
    d = date.fromisoformat(p[:10])
    # instants at midnight mean "end of previous day"
    return None, (d - timedelta(days=1)) if "T00:00:00" in p else d, True


def process_filing(conn, f: dict, wanted: dict[str, str]) -> int:
    key = f"xbrl-json/{f['source_filing_id']}.json"
    path = OBJECTS / key
    if path.exists():
        doc = json.loads(path.read_text())
    else:
        doc = get_json(FXO + f["json_url"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(doc))
    period_end = f["period_end"]
    conn.execute("delete from xbrl_facts where filing_id = %s", (f["id"],))
    best: dict[str, tuple[int, float, str, str, int | None]] = {}
    rows = []
    durations: list[int] = []  # lengths (days) of IS/CF periods ending at the filing's period end
    for fact in doc.get("facts", {}).values():
        dims = fact.get("dimensions", {})
        concept = dims.get("concept")
        if concept not in wanted:
            continue
        extra = {k: v for k, v in dims.items() if k not in ("concept", "entity", "period", "unit", "language")}
        if extra:  # segments/members: keep consolidated totals only in the slice
            continue
        try:
            value = float(fact["value"])
        except (TypeError, ValueError, KeyError):
            continue
        start, end, instant = parse_period(dims.get("period", ""))
        unit = (dims.get("unit") or "").replace("iso4217:", "")
        tax, name = concept.split(":")
        rows.append((f["id"], f["company_id"], tax, name, start, end, instant, Jsonb({}), unit, value, fact.get("decimals")))
        if end.isoformat() != period_end:
            continue
        if start is not None:
            durations.append((end - start).days)
        code = wanted[concept]
        if code not in INSTANT and (start is None or not 330 <= (end - start).days <= 380):
            continue
        prio = CONCEPTS[code].index(concept)
        if code not in best or prio < best[code][0]:
            best[code] = (prio, value, unit, concept, None)
    with conn.cursor() as cur:
        cur.executemany(
            """insert into xbrl_facts (filing_id, company_id, taxonomy, concept, period_start, period_end, instant,
                                       dimensions, unit, value, decimals) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            rows,
        )
    fy = int(period_end[:4])
    # A25: classify by the reporting period itself: ~12-month income statement = annual report, else interim
    annual = any(330 <= d <= 380 for d in durations)
    code_t = "AR" if annual else "IR"
    title = f"Annual financial report {fy} (ESEF)" if annual else f"Interim financial report, period ended {period_end} (ESEF)"
    conn.execute(
        """update filings set filing_type_id = (select id from filing_types where code = %s), type_confidence = 0.98,
                  type_method = 'rule', title = %s, fiscal_period = %s where id = %s""",
        (code_t, title, "FY" if annual else None, f["id"]),
    )
    if not annual:
        conn.execute("update financial_values set known_to = now() where source_filing_id = %s and known_to is null", (f["id"],))
        return 0
    for code, (_, value, unit, concept, _) in best.items():
        fact_id = conn.execute(
            "select id from xbrl_facts where filing_id = %s and concept = %s and period_end = %s limit 1",
            (f["id"], concept.split(":")[1], period_end),
        ).fetchone()["id"]
        conn.execute(
            """update financial_values set known_to = now()
               where company_id = %s and line_item_code = %s and fiscal_year = %s and fiscal_period = 'FY' and known_to is null""",
            (f["company_id"], code, fy),
        )
        conn.execute(
            """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                             accounting_standard, source_filing_id, source_fact_id, method, mapping_version)
               values (%s,%s,%s,'FY',%s,%s,%s,'ifrs',%s,%s,'xbrl',%s)""",
            (f["company_id"], code, fy, period_end, value, unit[:3] if unit else "EUR", f["id"], fact_id, MAPPING_VERSION),
        )
    return len(best)


def run_qc(conn, company_id=None) -> int:
    """Plausibility checks over every current value (or one company's); flags are shown in the UI, never silently corrected.

    This hourly sweep owns yoy_jump and bs_not_balanced only (app.qc): flags of other steps (gross_gt_revenue and
    negative_not_expected from app.financials, ...) stay. Only rows whose flags change are written."""
    from app import qc

    scope, params = ("f.company_id = %(cid)s::uuid", {"cid": str(company_id)}) if company_id else ("true", {})
    return qc.run(conn, scope, params, flags=("yoy_jump", "bs_not_balanced"))["flagged"]


def main() -> None:
    with connect() as conn:
        seed_line_items(conn)
        wanted = {c: code for code, cs in CONCEPTS.items() for c in cs}
        # default: only filings without any extracted facts, so this never overwrites the full statements of
        # app.financials (it deletes and rewrites a filing's xbrl_facts). --all re-runs every ESEF filing.
        gaps_only = "" if "--all" in sys.argv else " and not exists (select 1 from xbrl_facts x where x.filing_id = f.id)"
        filings = conn.execute(
            f"""select f.id, f.company_id, f.source_filing_id, f.period_end::text, f.source_url
               from filings f join sources s on s.id = f.source_id
               where s.key = 'xbrl_org_esef'{gaps_only} order by f.period_end""",
        ).fetchall()
        for f in filings:
            # json_url: viewer url .../<pkg>/reports/ixbrlviewer.html -> ask the API for the exact json_url
            fx = get_json(f"{FXO}/api/filings?filter%5Bfxo_id%5D={f['source_filing_id']}")
            items = fx.get("data", [])
            if not items or not items[0]["attributes"].get("json_url"):
                print(f"  no xBRL-JSON for {f['source_filing_id']}")
                continue
            f["json_url"] = items[0]["attributes"]["json_url"]
            n = process_filing(conn, f, wanted)
            conn.commit()
            print(f"  {f['source_filing_id']}: {n} line items")
        print(f"QC flags: {run_qc(conn)}")
        conn.commit()


if __name__ == "__main__":
    main()
