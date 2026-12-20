"""python -m app.issuer_notices: see app/issuer_notices/__init__.py."""
import sys
import time

from app.core.budget import run_minutes
from app.db import connect
from app.issuer_notices import afm, ir

BASE_MINUTES, MINUTES_PER_NEW_SITE, MAX_MINUTES = 45.0, 0.6, 150.0  # 6 sites are read in parallel


def eu_indices(conn) -> list[str]:
    """Every loaded index outside the US (MAR applies to EU/EEA issuers; UK and Swiss issuers publish alike)."""
    return [r["code"] for r in conn.execute("select code from indices where region <> 'US' order by sort_order, code").fetchall()]


def never_read(conn, index: list[str] | None, listed: bool = False) -> int:
    """Members (and, with listed, companies listed in Germany) with a homepage whose website was never read: the backlog that sets the run's budget."""
    return conn.execute(
        """select count(distinct c.id) as n from companies c left join index_members m on m.company_id = c.id
           where c.merged_into_id is null and c.homepage_url is not null and ((%(idx)s::text[] is null and m.index_code is not null) or m.index_code = any(%(idx)s::text[])
                 or (%(l)s and exists (select 1 from de_listed l where l.company_id = c.id)))
             and not exists (select 1 from issuer_notice_sites s where s.company_id = c.id)""", {"idx": index, "l": listed}).fetchone()["n"]


def arg(name: str, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main() -> None:
    sources = arg("--source", "ir,afm").split(",")
    index = arg("--index", "eu")
    slug = arg("--company")
    started = time.monotonic()
    listed = index == "eu"  # the scheduled run also reads companies listed in Germany that are in no index
    with connect() as conn:
        index = None if index in ("", "all") else eu_indices(conn) if index == "eu" else index.split(",")
        backlog = never_read(conn, index, listed)
        conn.commit()
        # default budget grows with the sites never read (new index constituents), back to 45 min once they are done
        max_minutes = float(arg("--max-minutes") or run_minutes(BASE_MINUTES, backlog, MINUTES_PER_NEW_SITE, MAX_MINUTES))
        print(f"indices: {','.join(index or ['all'])}; {backlog} websites never read; budget {max_minutes:.0f} min", flush=True)
        if "afm" in sources:
            share = max_minutes / 3 if "ir" in sources else max_minutes
            print("AFM registers:", afm.run(conn, share, int(arg("--afm-details", "400"))), flush=True)
        if "ir" in sources:
            left = max(1.0, max_minutes - (time.monotonic() - started) / 60)
            stats = ir.run(conn, index, slug, left, docs_per_page=int(arg("--docs-per-page", "15")),
                           rediscover_days=int(arg("--rediscover-days", "30")), listed=listed)
            print(f"issuer websites: {stats}", flush=True)
        n = conn.execute("""select count(*) filter (where regulator = 'MAR') as dd, count(distinct company_id) filter (where regulator = 'MAR') as c
                            from insider_transactions""").fetchone()
        h = conn.execute("select count(*) as n, count(distinct company_id) as c from major_holdings").fetchone()
    print(f"insider_transactions (MAR): {n['dd']} rows / {n['c']} companies; major_holdings: {h['n']} rows / {h['c']} companies")


if __name__ == "__main__":
    main()
