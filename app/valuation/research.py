"""Research report prefill: facts from this instance's data, each with a citation (filing id, page) or source.

Prefill gives material, not conclusions: SWOT, executive summary and the recommendation stay empty for the student
(an AI draft is optional and labelled). Section keys match app.valuation.report.SECTIONS.
"""
from __future__ import annotations

from app.analysis import cashflow as cf
from app.i18n import tl
from app.valuation import loaders, report

RATIOS = ["revenue", "ebit", "net_income", "operating_margin", "net_margin", "roe", "roa", "equity_ratio", "gearing",
          "net_debt_to_ebitda", "cash_conversion", "fcf_margin", "current_ratio", "interest_coverage", "quality_score"]


def _filings(conn, cid: str, codes: list[str], limit: int = 5) -> list[dict]:
    return conn.execute(
        """select f.id::text as filing_id, f.title, t.code as type, f.fiscal_year,
                  to_char(f.released_at, 'YYYY-MM-DD') as released
           from filings f join filing_types t on t.id = f.filing_type_id
           where f.company_id = %s and t.code = any(%s) and f.withdrawn_at is null
           order by f.released_at desc nulls last limit %s""", (cid, codes, limit)).fetchall()


def _passages(conn, cid: str, query: str, limit: int = 3) -> list[dict]:
    """Full-text passages (English stemming or exact words) from the company's filings, with page numbers."""
    from app import fts

    join, simple = fts.simple_sql(conn)  # stored vectors once ready, else the expression (its index)
    rows = conn.execute(
        f"""select ch.id::text as chunk_id, ch.filing_id::text, f.title as filing_title, ch.page_from, ch.page_to,
                  left(regexp_replace(ch.content, '<!-- page \\d+ -->', ' ', 'g'), 700) as text
           from filing_chunks ch {join} join filings f on f.id = ch.filing_id
           where ch.company_id = %(cid)s and (ch.tsv @@ websearch_to_tsquery('english', %(q)s)
                 or {simple} @@ websearch_to_tsquery('simple', %(q)s))
           order by f.released_at desc nulls last limit %(n)s""", {"cid": cid, "q": query, "n": limit}).fetchall()
    return [dict(r) for r in rows]


def prefill(conn, cid: str) -> dict:
    t = loaders.load_target(conn, cid)
    c, series = t["company"], t["series"]
    years = [y for y in cf.years_available(series) if cf.val(series, "revenue", y) is not None][-5:]
    facts: dict[str, dict] = {}

    facts["company_profile"] = {
        "items": [{"label": "Name", "value": c["name"]}, {"label": tl("Country", "Land"), "value": c.get("country_name") or c.get("country_code")},
                  {"label": tl("Industry", "Branche"), "value": c.get("industry_label")}, {"label": "OICS", "value": c.get("oics_code")},
                  {"label": "Website", "value": c.get("homepage_url")}, {"label": tl("Listing status", "Börsenstatus"), "value": c.get("listing_status")}],
        "description": c.get("description"),
        "filings": _filings(conn, cid, ["AR"], 3),
        "passages": _passages(conn, cid, "business model OR Geschäftsmodell OR \"our business\"", 2),
    }
    facts["management"] = {
        "filings": _filings(conn, cid, ["REM", "CGS", "AGM-INV"], 4),
        "passages": _passages(conn, cid, "\"executive board\" OR Vorstand OR \"chief executive officer\"", 3),
        "note": tl("No structured management data in this instance: use the remuneration report and the governance statement.",
                   "Keine strukturierten Daten zum Management in dieser Instanz: Vergütungsbericht und Erklärung zur "
                   "Unternehmensführung verwenden."),
    }
    esg = conn.execute(
        """select code, label, value, unit, fiscal_year, source_filing_id::text, source_page from esg_values
           where company_id = %s order by fiscal_year desc, code limit 12""", (cid,)).fetchall()
    facts["governance_csr"] = {
        "filings": _filings(conn, cid, ["CGS", "SR"], 4),
        "declaration_of_conformity": _passages(conn, cid, "Entsprechenserklärung OR \"declaration of conformity\" OR "
                                                          "\"Corporate Governance Kodex\" OR \"Corporate Governance Code\"", 3),
        "esg_values": [dict(r) for r in esg],
    }
    holders = conn.execute(
        """select m.name as manager, h.period_end::text, sum(h.value_usd) as value_usd, sum(h.shares) as shares
           from holdings_13f h join managers_13f m on m.cik = h.manager_cik where h.company_id = %s
             and h.period_end = (select max(period_end) from holdings_13f where company_id = %s)
           group by 1, 2 order by 3 desc nulls last limit 10""", (cid, cid)).fetchall() if _has(conn, "managers_13f") else []
    insiders = conn.execute(
        """select person_name, relationship, transaction_date::text, transaction_code, shares, price from insider_transactions
           where company_id = %s order by transaction_date desc nulls last limit 8""", (cid,)).fetchall()
    facts["shareholders"] = {"institutional_13f": [dict(r) for r in holders], "insiders": [dict(r) for r in insiders],
                             "filings": _filings(conn, cid, ["MAJ", "DIRS"], 6),
                             "passages": _passages(conn, cid, "shareholder structure OR Aktionärsstruktur OR \"major shareholders\"", 2)}
    news = conn.execute("""select title, url, source_name, to_char(published_at, 'YYYY-MM-DD') as date from news_items
                           where company_id = %s order by published_at desc nulls last limit 8""", (cid,)).fetchall()
    peers, basis = loaders.peer_candidates(conn, cid, c, limit=8)
    facts["market_competition"] = {"peer_basis": basis,
                                   "peers": [{"name": p["name"], "slug": p["slug"], "country_code": p["country_code"],
                                              "revenue": p["revenue"], "ebit_margin": p["ebit_margin"], "growth": p["growth"]} for p in peers],
                                   "news": [dict(r) for r in news],
                                   "passages": _passages(conn, cid, "\"market share\" OR Marktanteil OR competitors OR Wettbewerber", 3)}
    ratios = {}
    for r in conn.execute("""select code, fiscal_year, value from company_metrics where company_id = %s and code = any(%s)
                             and fiscal_year = any(%s)""", (cid, RATIOS, years)).fetchall():
        ratios.setdefault(r["code"], {})[r["fiscal_year"]] = r["value"]
    scores = conn.execute("""select score, value, zone, fiscal_year from company_scores where company_id = %s
                             and fiscal_year = (select max(fiscal_year) from company_scores where company_id = %s)""", (cid, cid)).fetchall()
    facts["fundamentals_forecast"] = {
        "years": years, "ratios": ratios, "scores": [dict(s) for s in scores],
        "sources": {y: cf.src(series, "revenue", y) for y in years},
        "off_balance_sheet": _passages(conn, cid, "contingent liabilities OR Eventualverbindlichkeiten OR guarantees", 2),
    }
    sources = sorted({f"{f['title']} ({f['released']})" for k in facts.values() for f in (k.get("filings") or []) if f.get("title")})
    return {"company": {"id": c["id"], "slug": c["slug"], "name": c["name"]}, "currency": t["currency"], "facts": facts,
            "sections": report.sections(), "product_types": report.product_types(), "default_disclaimer": report.default_disclaimer(),
            "suggested_sources": sources,
            "note": tl("Facts and passages are material for your own text. SWOT, summary and recommendation are yours to write.",
                       "Fakten und Textstellen sind Material für den eigenen Text. SWOT, Zusammenfassung und Empfehlung "
                       "schreibt der Autor selbst.")}


def _has(conn, table: str) -> bool:
    return bool(conn.execute("select to_regclass(%s) is not null as ok", (f"public.{table}",)).fetchone()["ok"])
