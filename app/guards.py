"""Nightly data invariants: what the reading test of the reports (app.report_pdf.audit) traced back to stored data.

    python -m app.guards [--no-repair]   # safe repairs first (profiles, implausible names); exit code 1 when one is still broken

Each check names the flaw it guards against. The database itself refuses the worst of them (migration 0071); these
also cover what a check constraint cannot see: sums over rows, rows of other tables, rules kept in files.
Review lists (classes the business text disputes) are printed and never fail the run."""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from typing import Callable

from app.db import connect


@dataclass(frozen=True)
class Check:
    name: str
    why: str
    sql: str                                   # returns rows of the breach, at most a few for the log
    repair: Callable | None = None


def _refresh_profiles(conn) -> str:
    from app.valuation import profiles
    return f"profiles refreshed: {profiles.refresh(conn)}"


def _drop_implausible_people(conn) -> str:
    from app.people import plausible_name
    rows = conn.execute("select id, person_name from company_people where source_kind = 'annual_report'").fetchall()
    bad = [r["id"] for r in rows if not plausible_name(r["person_name"])]
    if bad:
        conn.execute("delete from company_people where id = any(%s)", (bad,))
    return f"{len(bad)} implausible names removed"


def _fund_names(conn) -> str:
    n = conn.execute("""update funds set name = registrant where upper(trim(name)) in ('N/A', 'NA', 'NONE', 'NULL', 'NAN', '-', '0', '')
                        and registrant is not null""").rowcount
    return f"{n} placeholder names replaced by the registrant's"


def _fund_latest(conn) -> str:
    from app.funds.lookthrough import mark_latest
    mark_latest(conn)
    return "newest filing per fund marked again"


def _13f_units(conn) -> str:
    from app.holdings.load import repair_value_units
    return f"{repair_value_units(conn)} 13F filings sent in thousands scaled to dollars"


def _13f_unit_sql() -> str:
    from app.holdings.load import MIN_PEERS, THOUSANDS_HIGH, THOUSANDS_LOW, VALUE_UNIT_SQL
    return VALUE_UNIT_SQL % (MIN_PEERS, THOUSANDS_LOW, THOUSANDS_HIGH)


def _bank_names(conn) -> str:
    from app.banks import repair_names
    return repair_names(conn)


def _people_rows(conn) -> list[dict]:
    from app.people import plausible_name
    rows = conn.execute("""select c.slug, p.person_name from company_people p join companies c on c.id = p.company_id
                           where p.source_kind = 'annual_report'""").fetchall()
    return [dict(r) for r in rows if not plausible_name(r["person_name"])]


CHECKS = [
    Check("future_fiscal_year", "a maturity column read as a year (Dermapharm '2035')",
          """select c.slug, v.line_item_code, v.fiscal_year from financial_values v join companies c on c.id = v.company_id
             where v.known_to is null and v.fiscal_year > extract(year from current_date)::int + 1"""),
    Check("fund_holdings_complete", "a fund's stored holdings must add up to its matched share (iShares S&P 500 had none)",
          """with h as (select fund_id, sum(pct_of_nav) as s from fund_holdings group by 1)
             select f.name, round(p.matched_pct::numeric, 2) as matched, round(coalesce(h.s, 0)::numeric, 2) as stored
             from fund_profiles p join funds f on f.id = p.fund_id left join h on h.fund_id = p.fund_id
             where abs(coalesce(h.s, 0) - p.matched_pct) > 1"""),
    Check("fund_date_future", "the fiscal year end taken for the portfolio date",
          "select name, report_date from funds where report_date > current_date"),
    Check("fund_name_placeholder", "a fund named by the placeholder it filed ('N/A' for the SPDR trusts, 'None')",
          "select name, registrant, report_date from funds where upper(trim(name)) in ('N/A', 'NA', 'NONE', 'NULL', 'NAN', '-', '0', '')", _fund_names),
    Check("fund_one_latest", "a fund shown twice in the list (QQQ filed with and without series id)",
          "select series_id, count(*) as latest from funds where is_latest and series_id is not null group by 1 having count(*) > 1", _fund_latest),
    Check("fund_latest_complete", "the newest filing of a fund without its portfolio, weights or returns table rows",
          """select f.name, f.report_date from funds f where f.is_latest and f.report_date >= current_date - 400
               and (not exists (select 1 from fund_profiles p where p.fund_id = f.id) or not exists (select 1 from fund_weights w where w.fund_id = f.id))"""),
    Check("fund_fee_range", "a cost figure outside what a fund can charge (a misread decimal)",
          "select class_id, ticker, expense_ratio, management_fee from fund_classes where expense_ratio < 0 or expense_ratio > 25 or management_fee < 0 or management_fee > 10"),
    Check("fund_return_possible", "a monthly loss of more than everything (below -100 %): a misread figure",
          "select fund_id, class_id, month, return_pct from fund_returns where return_pct < -100"),
    Check("holdings_13f_value_unit", "a 13F filing sent in thousands shown as dollars (Baupost's $5 bn book as $5.4 m)",
          _13f_unit_sql(), _13f_units),
    Check("bank_names", "a masked bank ('XXXXXXXXXXXXXXXXXXXX', EUR 695 bn) or a garbled name ('CoÃ¶peratieve Rabobank U.A.(1)')",
          "", _bank_names),
    Check("oics_code_known", "a class the taxonomy does not have",
          """select slug, oics_code from companies c where oics_code is not null
             and not exists (select 1 from oics_nodes n where n.code = c.oics_code)"""),
    Check("profiles_current", "a company with embedded report text but no business profile has no text peers",
          """select c.slug, count(*) as chunks from filing_chunks ch join companies c on c.id = ch.company_id
             where ch.embedding is not null and not exists (select 1 from company_profiles p where p.company_id = ch.company_id)
             group by 1 having count(*) >= 20""", _refresh_profiles),
    Check("titles_without_none", "'Annual report None' in a source line",
          r"select title from filings where title ~ '\mNone\M'"),
    Check("people_names", "a table heading stored as a person ('Mandate Mandate')", "", _drop_implausible_people),
]


def breaches(conn, check: Check) -> list[dict]:
    if check.name == "people_names":
        return _people_rows(conn)
    if check.name == "bank_names":
        from app.banks import bad_names
        return bad_names(conn)
    return [dict(r) for r in conn.execute(check.sql).fetchall()]


def review(conn, limit: int = 40) -> list[dict]:
    """Classified companies whose nearest business profiles agree on another sector: listed in the log of the nightly
    run, never changed here (no hand-kept exception list: a class is fixed by a better rule or signal). The neighbours were right for CDW and Danaher, wrong for Cushman & Wakefield."""
    from app.oics.__main__ import NEIGHBOUR_SIM, NEIGHBOURS, REVIEW_VOTES, vote
    if not conn.execute("select to_regclass('company_profiles') as t").fetchone()["t"]:
        return []
    out = []
    for r in conn.execute("""select c.id::text, c.slug, c.oics_code, c.oics_method from companies c join company_profiles p on p.company_id = c.id
                             where c.oics_code is not null""").fetchall():
        nb = [x["oics_code"] for x in conn.execute(
            """select c.oics_code from company_profiles p join companies c on c.id = p.company_id, company_profiles me
               where me.company_id = %s and p.company_id <> me.company_id and c.oics_code is not null
                 and 1 - (p.embedding <=> me.embedding) >= %s order by p.embedding <=> me.embedding limit %s""",
            (r["id"], NEIGHBOUR_SIM, NEIGHBOURS)).fetchall()]
        sector = vote([c.split(".")[0] for c in nb], REVIEW_VOTES)
        if sector and sector != r["oics_code"].split(".")[0]:
            out.append({"slug": r["slug"], "class": r["oics_code"], "method": r["oics_method"], "neighbours_say": vote(nb, REVIEW_VOTES) or sector})
    return out[:limit]


def fund_review(conn, limit: int = 20) -> list[dict]:
    """Long-only funds without leverage whose weights do not add up to about 100 % of net assets: a part of the portfolio may
    be lost on the way. Listed, never failed: a new fund holding only cash or a frozen Russia fund is right with 5 or 0 %."""
    return [dict(r) for r in conn.execute(
        """with s as (select f.name, f.report_date, p.positions, (select sum(v::float) from jsonb_each_text(p.asset_mix) x(k, v)) as tot,
                             f.total_assets / nullif(f.total_net_assets, 0) as lev
                      from funds f join fund_profiles p on p.fund_id = f.id
                      where f.is_latest and not exists (select 1 from jsonb_each_text(p.asset_mix) x(k, v) where v::float < 0 or k ~ '^D|^RA$'))
           select name, report_date::text, positions, round(tot::numeric, 1) as weights_pct from s
           where (tot < 50 or tot > 150) and coalesce(lev, 1) < 1.3 and positions >= 10 order by abs(tot - 100) desc limit %s""", (limit,)).fetchall()] + [
        {**dict(r), "why": "monthly return above +300 %: real for leveraged funds (two 2x Intel ETFs agreed on +320 % in April 2026)"}
        for r in conn.execute("""select f.name, r.month::text, round(r.return_pct::numeric, 1) as return_pct from fund_returns r join funds f on f.id = r.fund_id
                                 where r.return_pct > 300 and f.is_latest order by r.return_pct desc limit %s""", (limit,)).fetchall()]


def run(repair: bool = False) -> dict:
    result = {"broken": {}, "repaired": {}, "review": [], "fund_review": []}
    with connect() as conn:
        for c in CHECKS:
            rows = breaches(conn, c)
            if rows and repair and c.repair:
                result["repaired"][c.name] = c.repair(conn)
                conn.commit()
                rows = breaches(conn, c)
            if rows:
                result["broken"][c.name] = {"why": c.why, "count": len(rows), "examples": rows[:5]}
        result["review"] = review(conn)
        result["fund_review"] = fund_review(conn)
    return result


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.guards")
    p.add_argument("--no-repair", action="store_true", help="only report; by default safe repairs run first")
    a = p.parse_args(argv)
    r = run(repair=not a.no_repair)
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    return 1 if r["broken"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
