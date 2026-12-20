"""Industry for every company, with provenance.

    .venv/bin/python -m app.industry

1. US filers: SEC SIC code + description (from `sec_company_meta`, filled by the EDGAR ingest).
2. Everyone still without an industry whose Wikidata item is known (companies.wikidata_id, set by app.indices and
   app.wikidata_dump): property P452 of that item, read from the item page (CC0). The query service is closed to bots by
   its robots.txt (/sparql), so companies are not looked up by LEI here. One page per 5 seconds, cached 30 days.
Never overwrites a value from a better source (SEC beats Wikidata).
"""
import sys
import time

from app import wikimedia as W
from app.db import connect


def from_sec(conn) -> int:
    rows = conn.execute(
        """update companies c set industry_label = initcap(lower(m.sic_description)), industry_code = m.sic,
                  industry_scheme = 'sic', industry_source = 'SEC EDGAR (SIC)', industry_ref = m.sic
           from sec_company_meta m
           where m.company_id = c.id and m.sic is not null and m.sic <> ''
             and (c.industry_source is null or c.industry_source <> 'SEC EDGAR (SIC)')
           returning c.id""").fetchall()
    return len(rows)


def first_industry(entity: dict | None) -> tuple[str, str, str] | None:
    """(label, industry QID, item QID): the first industry of the item that has an English label."""
    for v in W.truthy(entity, "P452"):
        if isinstance(v, dict) and v.get("label") and not (v["label"].startswith("Q") and v["label"][1:].isdigit()):
            return v["label"][:1].upper() + v["label"][1:], v["id"], entity["id"]
    return None


def from_wikidata_items(conn, minutes: float = 15, slug: str | None = None) -> int:
    """Industry of the stored Wikidata item for companies still without one; index members first."""
    todo = conn.execute(
        """select id::text as id, wikidata_id from companies c
           where wikidata_id ~ '^Q[0-9]+$' and industry_label is null and merged_into_id is null
             and (%s::text is null or slug = %s)
           order by exists (select 1 from index_members m where m.company_id = c.id) desc,
                    exists (select 1 from de_listed l where l.company_id = c.id) desc, name""", (slug, slug)).fetchall()
    conn.commit()
    done, deadline = 0, time.monotonic() + minutes * 60
    with W.new_client() as client:
        for r in todo:
            if time.monotonic() > deadline:
                print("  time budget reached; rerun to continue")
                break
            try:
                e = W.item(client, r["wikidata_id"])
            except W.Unavailable as ex:
                print(f"  {ex}; the rest on the next run")
                break
            hit = first_industry(e)
            if hit:
                conn.execute("set lock_timeout = '5s'")
                conn.execute(
                    """update companies set industry_label = %s, industry_code = %s, industry_scheme = 'wikidata',
                              industry_source = 'Wikidata (CC0)', industry_ref = %s, industry_as_of = %s
                       where id = %s and industry_label is null""", (*hit, e["read"], r["id"]))
                conn.commit()
                done += 1
    print(f"  wikidata items: {done} of {len(todo)} companies got an industry")
    return done


def main() -> None:
    with connect() as conn:
        n_sec = from_sec(conn)
        conn.commit()
        print(f"SEC SIC: {n_sec}")
        minutes = float(sys.argv[sys.argv.index("--max-minutes") + 1]) if "--max-minutes" in sys.argv else 15
        print(f"Wikidata items: {from_wikidata_items(conn, minutes, sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None)}")
        print(conn.execute("select count(*) filter (where industry_label is not null) as with_industry, count(*) as total from companies where merged_into_id is null").fetchone())


if __name__ == "__main__":
    main()
