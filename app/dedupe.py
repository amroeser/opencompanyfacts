"""Merge duplicate companies that come from different sources (e.g. SEC 20-F filer + ESEF issuer).

    .venv/bin/python -m app.dedupe            # dry run: print proposed merges
    .venv/bin/python -m app.dedupe --apply    # apply

Rule (conservative): same normalised name (legal forms and punctuation removed) and exactly one candidate
on each side; the canonical company is the one with an LEI (GLEIF-verified), the duplicate the one without.
Filings, values, facts, chunks and identifiers move to the canonical company; the duplicate keeps a
`merged_into_id` pointer so old links still resolve. Ambiguous names are reported, never merged.
"""
import re
import sys
import unicodedata
from collections import defaultdict

import httpx

from app import sec_throttle
from app.db import connect

# EDGAR state/country codes -> ISO alpha-2 (European issuers; unknown codes are never merged)
EDGAR_COUNTRY = {"X0": "GB", "P7": "NL", "I0": "FR", "2M": "DE", "L6": "IT", "U3": "ES", "V8": "CH", "H9": "FI",
                 "G7": "DK", "V7": "SE", "P8": "NO", "L2": "IE", "N4": "LU", "C9": "BE", "C4": "AT", "P1": "PT",
                 "J3": "GR", "Y9": "JE", "Y7": "GG", "Y8": "IM"}


def sec_user_agent() -> str:
    from app.core.source_keys import get_key
    ua = get_key("SEC_USER_AGENT")  # Settings › Data sources, else env / .env
    if not ua:
        sys.exit("SEC_USER_AGENT missing")
    return ua


def sec_countries(client: httpx.Client, cik: str, by_name: dict[str, str]) -> set[str]:
    """ISO countries of the SEC entity from its business/mailing address and incorporation.
    (EDGAR's isForeignLocation flag is unreliable — 0 for ASML in Veldhoven — so codes and names are used.)"""
    sec_throttle.wait()
    r = client.get(f"https://data.sec.gov/submissions/CIK{cik.zfill(10)}.json")
    if r.status_code != 200:
        return set()
    j = r.json()
    out = set()
    places = [(j.get("stateOfIncorporation"), j.get("stateOfIncorporationDescription"))]
    places += [(a.get("stateOrCountry"), a.get("stateOrCountryDescription")) for a in (j.get("addresses") or {}).values() if a]
    for code, desc in places:
        if code in EDGAR_COUNTRY:
            out.add(EDGAR_COUNTRY[code])
        if desc and desc.strip().lower() in by_name:
            out.add(by_name[desc.strip().lower()])
    return out


LEGAL = r"\b(n ?v|nv|s ?a|sa|s ?p ?a|spa|se|ag|a ?s|as|asa|oyj|abp|ab|plc|corp(oration)?|inc|ltd|limited|co|company|group|holding(s)?|kgaa|gmbh|aktiengesellschaft|societe europeenne|the|publ|tbk|sab de cv|nyrt|bhd)\b"


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = re.sub(LEGAL, " ", s)
    return re.sub(r"\s+", " ", s).strip()


MOVE = [
    ("filings", "company_id"), ("financial_values", "company_id"), ("xbrl_facts", "company_id"),
    ("filing_chunks", "company_id"), ("company_identifiers", "company_id"), ("dividends", "company_id"),
    ("watchlists", "company_id"), ("missing_filing_reports", "company_id"), ("universe_members", "company_id"),
]


def same_foreign_name(canon: str, dup: str, country: str | None) -> bool:
    """The SEC lists some foreign banks with a US address only (Deutsche Bank AG). The same full name with a German
    legal form no US company has is the same company; "Merck & Co., Inc." and "Merck" are not. Pure."""
    return country == "DE" and canon.strip().lower() == dup.strip().lower() and bool(
        re.search(r"\b(aktiengesellschaft|ag|kgaa)$", canon.strip().lower()))


def retire_colliding_values(conn, canon: str, dup: str) -> None:
    """Both records hold a current value for the same item and period (Deutsche Bank: PDF report and SEC filing).
    Only one may stay current. The home report of a European issuer beats its SEC filing (app.basis); otherwise a tagged
    (XBRL) value in the same currency beats a PDF value, else the canonical one."""
    from app.basis import HOME_COUNTRIES, IS_SEC

    home = conn.execute("select 1 from companies where id::text = %s and country_code = any(%s)", (str(canon), HOME_COUNTRIES)).fetchone()
    same = """a.line_item_code = b.line_item_code and a.fiscal_year = b.fiscal_year and a.fiscal_period = b.fiscal_period
              and a.consolidation = b.consolidation and a.known_to is null and b.known_to is null"""
    if home:
        for x, y in ((canon, dup), (dup, canon)):
            conn.execute(f"""update financial_values a set known_to = now() from financial_values b
                             where a.company_id = %s and b.company_id = %s and {same}
                               and {IS_SEC.format(a="a")} and not {IS_SEC.format(a="b")}""", (x, y))
    conn.execute(f"""update financial_values a set known_to = now() from financial_values b
                     where a.company_id = %s and b.company_id = %s and {same}
                       and a.method = 'pdf_table' and b.method like 'xbrl%%' and a.currency = b.currency""", (canon, dup))
    conn.execute(f"""update financial_values a set known_to = now() from financial_values b
                     where a.company_id = %s and b.company_id = %s and {same}""", (dup, canon))


def main(apply: bool) -> None:
    with connect() as conn:
        tables = {r["table_name"] for r in conn.execute(
            """select c.table_name from information_schema.columns c join information_schema.tables t
                 on t.table_name = c.table_name and t.table_schema = c.table_schema
               where c.column_name = 'company_id' and c.table_schema = 'public' and t.table_type = 'BASE TABLE'""").fetchall()}
        rows = conn.execute("select id::text, name, lei, cik, country_code from companies where merged_into_id is null").fetchall()
        groups: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            k = norm(r["name"])
            if len(k) >= 3:
                groups[k].append(r)
        if "--rehome" in sys.argv:
            done = conn.execute("select id::text, merged_into_id::text as canon from companies where merged_into_id is not null").fetchall()
            for d in done:
                for table in tables - {"companies"}:
                    conn.execute("savepoint mv")
                    try:
                        conn.execute(f"update {table} set company_id = %s where company_id = %s", (d["canon"], d["id"]))
                        conn.execute("release savepoint mv")
                    except Exception:
                        conn.execute("rollback to savepoint mv")
                        conn.execute(f"delete from {table} where company_id = %s", (d["id"],)) if table in ("company_identifiers", "watchlists", "universe_members") else None
            conn.commit()
            print(f"re-homed data of {len(done)} merged companies")
            return
        merges, ambiguous = [], []
        for k, g in groups.items():
            with_lei = [r for r in g if r["lei"]]
            without = [r for r in g if not r["lei"] and r["cik"]]
            if not without or not with_lei:
                continue
            if len(with_lei) == 1 and len(without) == 1:
                merges.append((with_lei[0], without[0]))
            else:
                ambiguous.append((k, [r["name"] for r in g]))
        # country guard: the SEC entity must be incorporated or located in the canonical company's country
        checked, rejected = [], []
        by_name = {r["name"].lower(): r["alpha_2"] for r in conn.execute("select alpha_2, name from countries").fetchall()}
        by_name.update({"united kingdom": "GB", "england": "GB", "korea, republic of": "KR"})
        with httpx.Client(headers={"User-Agent": sec_user_agent()}, timeout=30) as client:
            for canon, dup in merges:
                countries = sec_countries(client, dup["cik"], by_name)
                same = (canon["country_code"] and canon["country_code"] in countries) or same_foreign_name(
                    canon["name"], dup["name"], canon["country_code"])
                (checked if same else rejected).append((canon, dup, countries))
        for canon, dup, cs in rejected:
            print(f"  not merged (country {sorted(cs) or 'unknown/US'} vs {canon['country_code']}): {dup['name']} / {canon['name']}")
        merges = [(c, d) for c, d, _ in checked]
        print(f"{len(merges)} merges, {len(rejected)} rejected by country guard, {len(ambiguous)} ambiguous groups (not merged)")
        for canon, dup in merges[:30]:
            print(f"  {dup['name']} (CIK {dup['cik']})  ->  {canon['name']} (LEI {canon['lei']})")
        if not apply:
            return
        for canon, dup in merges:
            for table, col in MOVE:
                if table not in tables:
                    continue
                if table in ("company_identifiers", "watchlists", "universe_members"):
                    # unique constraints: drop rows that would collide, move the rest
                    conn.execute(f"delete from {table} d using {table} c where d.{col} = %s and c.{col} = %s and "
                                 + ("d.scheme = c.scheme and d.value = c.value" if table == "company_identifiers" else
                                    "d.user_id = c.user_id" if table == "watchlists" else "d.universe_id = c.universe_id"),
                                 (dup["id"], canon["id"]))
                if table == "financial_values":
                    retire_colliding_values(conn, canon["id"], dup["id"])
                conn.execute(f"update {table} set {col} = %s where {col} = %s", (canon["id"], dup["id"]))
            # other tables created by later migrations that reference companies
            for t in tables - {t for t, _ in MOVE} - {"companies"}:
                conn.execute("savepoint mv")
                try:
                    conn.execute(f"update {t} set company_id = %s where company_id = %s", (canon["id"], dup["id"]))
                    conn.execute("release savepoint mv")
                except Exception as e:  # unique collisions in derived tables: undo only this table
                    conn.execute("rollback to savepoint mv")
                    print(f"    {t}: {e.__class__.__name__}, left as is")
            cik = dup["cik"]
            conn.execute("update companies set cik = null, merged_into_id = %s where id = %s", (canon["id"], dup["id"]))
            conn.execute("update companies set cik = coalesce(cik, %s) where id = %s", (cik, canon["id"]))
            from app import basis
            basis.apply(conn, canon["id"])  # one accounting basis per year after the merge
            conn.commit()
        print(f"applied {len(merges)} merges")


if __name__ == "__main__":
    main("--apply" in sys.argv)
