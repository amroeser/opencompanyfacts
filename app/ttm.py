"""Last four quarters (trailing twelve months, TTM) of SEC filers.

    python -m app.ttm [--limit 500] [--company SLUG]

TTM = last fiscal year + current year to date - the same months of the year before, per concept, all three from the
company's own 10-K / 10-Q facts. Periods are matched by their dates: the SEC's fiscal-year labels (fy, fp) do not say the
same thing for every filer whose year ends in January. Nothing is stored unless all three parts exist for one concept
and one currency. The daily facts run (app.ingest_edgar) stores this for the companies it reads; this job reads the
other SEC filers that have share prices.
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

from app.db import connect
from app.financials.template import DERIVED
from app.financials_us.mapping import CONCEPT_INDEX, CORE_INFO

FORMS = ("10-K", "10-Q", "10-KT")
FLOW = ("net_income_parent", "net_income", "revenue", "operating_income", "depreciation_amortisation",
        "cf_depreciation_amortisation", "eps_diluted")
# further flows and the quarter's balance sheet: for the report's base figures (app.current); they never decide whether a TTM exists
MORE_FLOW = ("profit_before_tax", "income_tax", "net_income_nci", "operating_cash_flow", "capex", "capex_intangibles", "dividends_paid", "share_buyback",
             "interest_expense", "interest_income", "impairment_loss", "gross_profit", "research_development", "cost_of_sales")
PRIOR = ("revenue", "operating_income", "net_income_parent")
BALANCE = {"cash", "other_current_financial_assets", "other_noncurrent_financial_assets", "total_assets", "equity_parent", "total_equity", "nci", "ppe", "goodwill",
           "intangible_assets", "right_of_use_assets", "trade_receivables", "inventories", "trade_payables", "noncurrent_borrowings", "current_borrowings",
           "current_portion_lt_borrowings", "noncurrent_lease_liabilities", "current_lease_liabilities", "pension_liabilities", "total_debt", "net_debt",
           "equity_method_investments", "total_current_assets", "total_current_liabilities", "total_liabilities"}
INSTANT = BALANCE | {"shares_outstanding"}
SHARES = "shares_weighted_diluted"
SLACK = 10  # days: 52/53-week years start on a different date every year
EPS_GAP = 0.15  # EPS added up from periods must agree with net income / diluted shares (else a share split lies between)
MAX_AGE_DAYS = 220  # an older last quarter says nothing about today
RECHECK_DAYS = 3


def _periods(recs: list[dict]) -> dict[tuple[date, date], dict]:
    """(start, end) -> the fact as filed last (a later filing restates)."""
    out: dict[tuple[date, date], dict] = {}
    for r in recs:
        if r.get("form", "").replace("/A", "") not in FORMS or not r.get("start"):
            continue
        key = (date.fromisoformat(r["start"]), date.fromisoformat(r["end"]))
        if key not in out or r.get("filed", "") >= out[key].get("filed", ""):
            out[key] = r
    return out


def _near(a: date, b: date) -> bool:
    return abs((a - b).days) <= SLACK


def trailing(recs: list[dict], until: date | None = None) -> dict | None:
    """{value, end, fy_end, accn} of one concept in one unit, or None; `until`: only periods that end by then. Pure."""
    p = {k: r for k, r in _periods(recs).items() if until is None or k[1] <= until}
    years = [k for k in p if 350 <= (k[1] - k[0]).days <= 380]
    if not years:
        return None
    fy = max(years, key=lambda k: k[1])
    ytd = [k for k in p if _near(k[0], fy[1] + timedelta(days=1)) and 70 <= (k[1] - k[0]).days <= 300]
    if not ytd:
        return None
    cur = max(ytd, key=lambda k: k[1])
    length = (cur[1] - cur[0]).days
    before = [k for k in p if _near(k[0], fy[0]) and abs((k[1] - k[0]).days - length) <= SLACK]
    if not before:
        return None
    prev = min(before, key=lambda k: abs((k[1] - k[0]).days - length))
    return {"value": float(p[fy]["val"]) + float(p[cur]["val"]) - float(p[prev]["val"]), "end": cur[1], "fy_end": fy[1],
            "accn": p[cur]["accn"]}


def at(recs: list[dict], end: date) -> dict | None:
    """The balance sheet value on a day (as filed last). Pure."""
    hits = [r for r in recs if not r.get("start") and r.get("form", "").replace("/A", "") in FORMS and abs((date.fromisoformat(r["end"]) - end).days) <= 3]
    return max(hits, key=lambda r: r.get("filed", "")) if hits else None


def more(facts: dict, end: date, fy_end: date, currency: str, accn: str | None) -> dict[str, dict]:
    """Further flows of the same four quarters, the four quarters a year before, and the balance sheet at their end. Pure."""
    out: dict[str, dict] = {}

    def units(code: str):
        for concept in _concepts(code):
            for unit, recs in facts.get(concept, {}).get("units", {}).items():
                if unit == currency or (unit == "shares" and code == "shares_outstanding"):
                    yield recs

    for code in MORE_FLOW:
        hit = next((t for recs in units(code) if (t := trailing(recs)) and t["end"] == end and t["fy_end"] == fy_end), None)
        if hit:
            out[code] = {**hit, "currency": currency}
    for code in PRIOR:
        hit = next((t for recs in units(code) if (t := trailing(recs, end - timedelta(days=300))) and abs((end - t["end"]).days - 365) <= SLACK), None)
        if hit:
            out[code + "_py"] = {"value": hit["value"], "end": end, "fy_end": fy_end, "accn": hit["accn"], "currency": currency}
    for code in sorted(INSTANT - {"total_debt", "net_debt"}):
        hit = next((r for recs in units(code) if (r := at(recs, end))), None)
        if hit:
            out[code] = {"value": float(hit["val"]), "end": end, "fy_end": fy_end, "accn": hit.get("accn") or accn, "currency": currency}
    return out


def _latest_quarter_shares(facts: dict) -> tuple[date, float] | None:
    for concept in _concepts(SHARES):
        for unit, recs in facts.get(concept, {}).get("units", {}).items():
            if unit != "shares":
                continue
            q = [(k[1], float(r["val"])) for k, r in _periods(recs).items() if 70 <= (k[1] - k[0]).days <= 110]
            if q and max(q)[1] > 0:
                return max(q)
    return None


def _concepts(code: str) -> list[str]:
    hits = [(prio, concept) for concept, targets in CONCEPT_INDEX.items() for c, prio in targets if c == code]
    return [c for _, c in sorted(hits)]


def compute(cf: dict) -> dict[str, dict]:
    """code -> {value, currency, end, fy_end, accn}; every code ends on the same day. Pure."""
    from app.financials.extract import safe_eval

    facts = cf.get("facts", {}).get("us-gaap", {})
    found: dict[str, list[dict]] = {}
    for code in FLOW:
        kind = CORE_INFO.get(code, {}).get("unit_kind", "monetary")
        for concept in _concepts(code):
            for unit, recs in facts.get(concept, {}).get("units", {}).items():
                if (kind == "per_share") != ("/shares" in unit) or len(unit.split("/")[0]) != 3:
                    continue
                t = trailing(recs)
                if t:
                    found.setdefault(code, []).append({**t, "currency": unit[:3].upper()})
    ni = [x for c in ("net_income_parent", "net_income") for x in found.get(c, [])]
    if not ni:
        return {}
    end = max(x["end"] for x in ni)
    anchor = next(x for x in ni if x["end"] == end)
    out = {}
    for code, xs in found.items():
        # concepts are in priority order; another period or currency than net income's is not mixed in
        hit = next((x for x in xs if x["end"] == end and x["fy_end"] == anchor["fy_end"] and x["currency"] == anchor["currency"]), None)
        if hit:
            out[code] = hit
    owners = out.get("net_income_parent") or out.get("net_income")
    sh = _latest_quarter_shares(facts)
    if sh and sh[0] == end and owners:
        per = owners["value"] / sh[1]
        eps = out.get("eps_diluted")
        if eps is None or abs(eps["value"] - per) > EPS_GAP * abs(per):
            out["eps_diluted"] = {**owners, "value": per}
    else:
        out.pop("eps_diluted", None)  # nothing to check it against: a split could hide in it
    for code, x in more(facts, end, anchor["fy_end"], anchor["currency"], anchor.get("accn")).items():
        out.setdefault(code, x)
    cover = cf.get("facts", {}).get("dei", {}).get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", [])
    new = [r for r in cover if r.get("form", "") in FORMS and 0 <= (date.fromisoformat(r["end"]) - end).days <= 75]
    if new and sh and sh[0] == end and 0.85 <= float(max(new, key=lambda r: r["end"])["val"]) / sh[1] <= 1.15:
        out["shares_outstanding"] = {**anchor, "value": float(max(new, key=lambda r: r["end"])["val"])}       # the cover page is the newest count
    elif "shares_outstanding" in out and sh and not 0.85 <= out["shares_outstanding"]["value"] / sh[1] <= 1.15:
        del out["shares_outstanding"]           # one class only, or before a split
    if "noncurrent_borrowings" in out or "current_borrowings" in out or "current_portion_lt_borrowings" in out:
        for name in ("total_debt", "net_debt"):
            e = next((e for c, _l, _s, e in DERIVED if c == name), None)
            val = safe_eval(e, {c: v["value"] for c, v in out.items()}) if e else None
            if val is not None:
                out[name] = {**anchor, "value": val}
    expr = next(e for c, _l, _s, e in DERIVED if c == "ebitda")
    ebitda = safe_eval(expr, {c: v["value"] for c, v in out.items()})
    if ebitda is not None and out.get("operating_income"):
        out["ebitda"] = {**out["operating_income"], "value": ebitda}
    return out


def store(conn, company_id: str, cf: dict) -> int:
    rows = compute(cf)
    conn.execute("delete from company_ttm where company_id = %s", (company_id,))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into company_ttm (company_id, line_item_code, value, currency, period_end, fy_end, accession)
               values (%s,%s,%s,%s,%s,%s,%s)""",
            [(company_id, c, v["value"], v["currency"], v["end"], v["fy_end"], v["accn"]) for c, v in rows.items()])
    conn.execute("""insert into company_ttm_checked (company_id) values (%s)
                    on conflict (company_id) do update set checked_at = now()""", (company_id,))
    return len(rows)


def load(conn, company_id: str, currency: str | None, fy_end: date | None) -> dict:
    """{values: {code: value}, end} when the quarters are newer than the annual figures in use, continue from exactly that
    year, are in the same currency and not old; else {}."""
    if not currency or not fy_end:
        return {}
    rows = conn.execute(
        """select line_item_code as c, value::float8 as v, period_end, fy_end, accession from company_ttm
           where company_id = %s and currency = %s and period_end > %s and period_end >= current_date - %s::int""",
        (company_id, currency, fy_end, MAX_AGE_DAYS)).fetchall()
    rows = [r for r in rows if _near(r["fy_end"], fy_end)]
    return {"values": {r["c"]: r["v"] for r in rows}, "end": rows[0]["period_end"], "accession": rows[0]["accession"]} if rows else {}


def apply(f: dict, ttm: dict) -> tuple[dict, dict[str, date]]:
    """Annual inputs with the earnings figures of the last four quarters put in: (inputs, metric code -> period end) for the
    metrics that now rest on them. Balance sheet, dividends and share count stay those of the fiscal year. Pure."""
    v = ttm.get("values") or {}
    g, on = dict(f), {}
    if v.get("eps_diluted") is not None:
        g["eps_diluted"] = v["eps_diluted"]
        for c in ("net_income_parent", "net_income"):
            if v.get(c) is not None:
                g[c] = v[c]
        on["pe"] = ttm["end"]
    if v.get("ebitda") is not None and f.get("ebitda") is not None:
        g["ebitda"] = v["ebitda"]
        on["ev_ebitda"] = ttm["end"]
    return g, on


def run(limit: int, slug: str | None = None) -> dict:
    from app.ingest_edgar import sec_get

    n = with_rows = failed = 0
    with connect() as conn:
        todo = conn.execute(
            """select m.company_id::text, m.cik, c.name from sec_company_meta m join companies c on c.id = m.company_id
               left join company_ttm_checked k on k.company_id = m.company_id
               where c.merged_into_id is null and m.cik is not null and (%(s)s::text is null or c.slug = %(s)s)
                 and (%(s)s::text is not null or (exists (select 1 from price_symbols p where p.company_id = c.id and p.status = 'ok')
                      and (k.checked_at is null or k.checked_at < now() - make_interval(days => %(d)s))))
               order by k.checked_at nulls first, m.revenue_rank nulls last limit %(n)s""",
            {"s": slug, "d": RECHECK_DAYS, "n": limit}).fetchall()
        conn.commit()
        for t in todo:
            try:
                r = sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{t['cik']}.json")
                got = store(conn, t["company_id"], r.json() if r.status_code == 200 else {})
                conn.commit()
                n += 1
                with_rows += bool(got)
            except Exception as e:  # noqa: BLE001 - one bad company must not stop the run
                conn.rollback()
                failed += 1
                print(f"  {t['name']}: {type(e).__name__}: {e}"[:200], flush=True)
    return {"companies": n, "with_ttm": with_rows, "failed": failed}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=500)
    ap.add_argument("--company")
    a = ap.parse_args()
    print(run(a.limit, a.company))
