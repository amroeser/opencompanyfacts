"""Procurement per company and across companies, from the stored awards (read side of app/procurement).

Years are calendar years of the award date (date signed / award decision). Amounts are summed per source and currency
as published; a total in another currency uses the ECB reference rate of the last day of the year (app.analysis.prices).
The share of revenue compares the awards of a calendar year with the revenue of the fiscal year with the same number:
indicative only (a multi-year contract counts fully in the year it was awarded; US amounts are obligations so far).
Years before a source's covered range are left out of the sums (the incremental feed also brings older awards).
"""
from __future__ import annotations

from datetime import date, timedelta

from app.analysis.prices import fx_factor
from app.i18n import pick, tl
from app.procurement import LICENCES, SOURCE_NAMES, SOURCES

METHODS = {
    "lei": ("Same LEI", "Gleiche LEI"),
    "gleif_parent": ("Ultimate parent in GLEIF", "Oberste Muttergesellschaft laut GLEIF"),
    "parent_name": ("Parent company named by the source", "Von der Quelle genannte Muttergesellschaft"),
    "name_country": ("Unique name in the same country", "Eindeutiger Name im selben Land"),
}
REASONS = {
    "several_companies": ("Several companies carry this name", "Mehrere Unternehmen tragen diesen Namen"),
    "several_parents": ("The source names several parent companies", "Die Quelle nennt mehrere Muttergesellschaften"),
    "other_country": ("Same name, but a company in another country", "Gleicher Name, aber ein Unternehmen in einem anderen Land"),
    "name_prefix": ("The name only begins with a company's name", "Der Name beginnt nur mit dem Namen eines Unternehmens"),
}
BASIS = {
    "obligated": ("Amount obligated so far (US)", "Bisher gebundener Betrag (USA)"),
    "notice_total": ("Value of the award notice", "Wert der Zuschlagsbekanntmachung"),
    "none": ("No value: not published, or shared by several winners", "Kein Wert: nicht veröffentlicht oder auf mehrere Zuschlagsempfänger verteilt"),
}
NOTE = ("Contracts awarded by public buyers, as published by USAspending (US federal contracts from USD 1 million) and "
        "TED (EU award notices since eForms, October 2023). A supplier counts for a company only when an unambiguous key "
        "links them; names that fit several companies are not counted. Award values are not revenue: a multi-year "
        "contract counts in the year it was awarded.",
        "Von öffentlichen Auftraggebern vergebene Aufträge, wie USAspending (US-Bundesaufträge ab 1 Mio. USD) und TED "
        "(EU-Zuschlagsbekanntmachungen seit eForms, Oktober 2023) sie veröffentlichen. Ein Lieferant zählt nur dann für ein "
        "Unternehmen, wenn ein eindeutiges Merkmal beide verbindet; Namen, die auf mehrere Unternehmen passen, werden nicht "
        "gezählt. Auftragswerte sind kein Umsatz: Ein mehrjähriger Auftrag zählt im Jahr seiner Vergabe.")


def coverage(conn) -> dict[str, dict]:
    rows = conn.execute("select source, covered_from, covered_to, last_run_at from procurement_state where source = any(%s)",
                        (list(SOURCES),)).fetchall()
    return {r["source"]: {"source": r["source"], "name": SOURCE_NAMES[r["source"]], "covered_from": r["covered_from"],
                          "covered_to": r["covered_to"], "last_run_at": r["last_run_at"], "licence": pick(LICENCES[r["source"]])}
            for r in rows}


def _covered_sql() -> str:
    """Awards inside their source's covered range (alias a)."""
    return """a.award_date >= coalesce((select st.covered_from from procurement_state st where st.source = a.source), '1900-01-01')"""


def _fx(conn, cache: dict, cur: str | None, to: str, on: date) -> float | None:
    if not cur:
        return None
    k = (cur, to, on)
    if k not in cache:
        f = fx_factor(conn, cur, to, on)
        cache[k] = f[0] if f else None
    return cache[k]


def _year_end(y: int) -> date:
    return min(date(y, 12, 31), date.today() - timedelta(days=1))


def company(conn, cid: str, recent: int = 50) -> dict:
    cov = coverage(conn)
    c = conn.execute("select id::text, slug, name, country_code, fiscal_year_end_mmdd from companies where id = %s", (cid,)).fetchone()
    sup = conn.execute(
        """select s.id, s.source, s.name, s.country_code, s.match_method, s.match_basis, count(a.id) as awards
           from procurement_suppliers s left join procurement_awards a on a.supplier_id = s.id
           where s.company_id = %s group by s.id order by count(a.id) desc, s.name limit 100""", (cid,)).fetchall()
    sids = [s["id"] for s in sup]
    cov_sql = _covered_sql()
    years = conn.execute(
        f"""select extract(year from a.award_date)::int as year, a.source, a.currency, sum(a.amount)::float8 as amount,
                   count(*) as awards, count(*) filter (where a.amount is null) as unvalued
            from procurement_awards a where a.supplier_id = any(%s) and {cov_sql} group by 1, 2, 3 order by 1, 2, 3""",
        (sids,)).fetchall()
    agencies = conn.execute(
        f"""select a.source, a.agency, a.buyer_country, a.currency, sum(a.amount)::float8 as amount, count(*) as awards
            from procurement_awards a where a.supplier_id = any(%s) and {cov_sql}
            group by 1, 2, 3, 4 order by sum(a.amount) desc nulls last, count(*) desc limit 15""", (sids,)).fetchall()
    cats = conn.execute(
        f"""select a.source, a.category_scheme, a.category_code, max(a.category_label) as category_label, a.currency,
                   sum(a.amount)::float8 as amount, count(*) as awards
            from procurement_awards a where a.supplier_id = any(%s) and {cov_sql} and a.category_code is not null
            group by 1, 2, 3, 5 order by sum(a.amount) desc nulls last, count(*) desc limit 15""", (sids,)).fetchall()
    awards = conn.execute(
        """select a.source, a.award_ref, a.title, a.buyer_name, a.buyer_country, a.agency, a.award_date, a.end_date,
                  a.amount::float8 as amount, a.currency, a.amount_basis, a.notice_amount::float8 as notice_amount, a.winners,
                  a.category_scheme, a.category_code, a.category_label, a.source_url, s.name as supplier_name,
                  s.country_code as supplier_country, s.match_method
           from procurement_awards a join procurement_suppliers s on s.id = a.supplier_id
           where a.supplier_id = any(%s) order by a.award_date desc, a.amount desc nulls last limit %s""", (sids, recent)).fetchall()
    review = conn.execute(
        """select count(*) as n from procurement_suppliers where match_status = 'ambiguous'
             and candidates @> jsonb_build_array(jsonb_build_object('id', %s::text))""", (cid,)).fetchone()["n"]
    revenue = {r["fiscal_year"]: (r["value"], r["currency"]) for r in conn.execute(
        "select fiscal_year, value, currency from company_metrics where company_id = %s and code = 'revenue' and kind = 'line_item'",
        (cid,)).fetchall()}
    fy_end = c["fiscal_year_end_mmdd"]
    fx: dict = {}
    by_year = []
    for y in sorted({r["year"] for r in years}):
        rows = [r for r in years if r["year"] == y]
        rev = revenue.get(y)
        to = rev[1] if rev and rev[1] else "EUR"
        total, complete = 0.0, True
        for r in rows:
            if r["amount"] is None:
                continue
            f = _fx(conn, fx, r["currency"], to, _year_end(y))
            if f is None:
                complete = False
            else:
                total += r["amount"] * f
        share = total / rev[0] if rev and rev[0] and complete and total else None
        note = None
        if share is not None and fy_end and fy_end != "1231":
            note = tl(f"Calendar year {y} compared with fiscal year {y} (ends {fy_end[:2]}-{fy_end[2:]}).",
                      f"Kalenderjahr {y} verglichen mit dem Geschäftsjahr {y} (Ende {fy_end[2:]}.{fy_end[:2]}.).")
        by_year.append({"year": y, "parts": [{k: r[k] for k in ("source", "currency", "amount", "awards", "unvalued")} for r in rows],
                        "awards": sum(r["awards"] for r in rows), "total": round(total, 2) if total else None,
                        "total_currency": to, "total_complete": complete, "revenue": rev[0] if rev else None,
                        "revenue_currency": rev[1] if rev else None, "share_of_revenue": share, "note": note})
    sources = sorted({s["source"] for s in sup})
    return {
        "company": {k: c[k] for k in ("id", "slug", "name", "country_code")},
        "suppliers": [{**{k: s[k] for k in ("source", "name", "country_code", "match_method", "match_basis", "awards")},
                       "method_label": pick(METHODS.get(s["match_method"]))} for s in sup],
        "by_year": by_year,
        "by_agency": [dict(r) for r in agencies],
        "by_category": [dict(r) for r in cats],
        "awards": [{**dict(r), "basis_label": pick(BASIS.get(r["amount_basis"]))} for r in awards],
        "review_candidates": review,
        "coverage": [cov[s] for s in SOURCES if s in cov],
        "licences": {s: pick(LICENCES[s]) for s in (sources or SOURCES)},
        "note": pick(NOTE),
    }


def top(conn, year: int | None, source: str | None, limit: int = 25) -> dict:
    if year:
        start, end = date(year, 1, 1), date(year, 12, 31)
    else:
        end = date.today()
        start = end - timedelta(days=365)
    params: list = [start, end]
    src_sql = ""
    if source:
        src_sql = " and a.source = %s"
        params.append(source)
    rows = conn.execute(
        f"""select s.company_id::text as company_id, a.source, a.currency, sum(a.amount)::float8 as amount, count(*) as awards
            from procurement_awards a join procurement_suppliers s on s.id = a.supplier_id
            where s.company_id is not null and a.award_date between %s and %s{src_sql} and {_covered_sql()}
            group by 1, 2, 3""", params).fetchall()
    fx: dict = {}
    on = min(end, date.today() - timedelta(days=1))
    by: dict[str, dict] = {}
    for r in rows:
        e = by.setdefault(r["company_id"], {"amount_eur": 0.0, "awards": 0, "parts": [], "complete": True})
        e["awards"] += r["awards"]
        e["parts"].append({k: r[k] for k in ("source", "currency", "amount", "awards")})
        if r["amount"] is not None:
            f = _fx(conn, fx, r["currency"], "EUR", on)
            if f is None:
                e["complete"] = False
            else:
                e["amount_eur"] += r["amount"] * f
    ranked = sorted(by.items(), key=lambda kv: (-kv[1]["amount_eur"], -kv[1]["awards"]))[:limit]
    info = {r["id"]: dict(r) for r in conn.execute(
        "select id::text, slug, name, country_code from companies where id = any(%s::uuid[])", ([k for k, _ in ranked],)).fetchall()}
    items = [{"company": info.get(k), "amount_eur": round(v["amount_eur"], 2), "eur_complete": v["complete"], "awards": v["awards"],
              "parts": v["parts"]} for k, v in ranked if k in info]
    return {"period": {"from": start, "to": end}, "source": source, "items": items, "coverage": list(coverage(conn).values()),
            "note": pick(NOTE)}


def review(conn, source: str | None, reason: str | None, limit: int = 50, offset: int = 0) -> dict:
    where, params = ["s.match_status = 'ambiguous'"], []
    if source:
        where.append("s.source = %s")
        params.append(source)
    if reason:
        where.append("s.match_reason = %s")
        params.append(reason)
    w = " and ".join(where)
    total = conn.execute(f"select count(*) as n from procurement_suppliers s where {w}", params).fetchone()["n"]
    rows = conn.execute(
        f"""select s.source, s.name, s.country_code, s.uei, s.parent_name, s.match_reason, s.match_basis, s.candidates,
                   (select count(*) from procurement_awards a where a.supplier_id = s.id) as awards,
                   (select sum(a.amount)::float8 from procurement_awards a where a.supplier_id = s.id) as amount
            from procurement_suppliers s where {w}
            order by (select count(*) from procurement_awards a where a.supplier_id = s.id) desc, s.name limit %s offset %s""",
        [*params, limit, offset]).fetchall()
    return {"total": total, "items": [{**dict(r), "reason_label": pick(REASONS.get(r["match_reason"]))} for r in rows],
            "reasons": {k: pick(v) for k, v in REASONS.items()}}
