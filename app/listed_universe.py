"""Companies whose shares are listed in Germany, from the public register (ESMA FIRDS) instead of an index list.

    python -m app.listed_universe              # read the register, match, create missing companies
    python -m app.listed_universe --dry-run    # the same, rolled back at the end: prints what would happen
    python -m app.listed_universe status

What "listed in Germany" means here: FIRDS holds a live record (status other than TERM, no end date in the past) of a
share (CFI ES or EP) with a German ISIN on the order book of a German regulated market (VENUES: the German MICs with
ISO 10383 market category RMKT, checked 2026-12-03). Left out on purpose:
  * open market (Freiverkehr: FRAB, XETB, MUNB, STUB, ...): not a regulated market;
  * second regulated markets (BERC, EQTB): the exchange itself includes shares there, also foreign ones;
  * Xetra Midpoint, off-book and Equiduct segments (XEMA, XETU, FRAU, EQTA): their records outlive a delisting
    (Covestro, HHLA, PSI and All for One had only XEMA left on 2026-12-03).
The register's "issuer asked for trading" flag is stored, not required: Stuttgart reports "no" for shares that its
issuers did have admitted (Wuestenrot & Wuerttembergische).

Per issuer (FIRDS issuer LEI; several share classes are one company), first hit wins:
  1. company with this LEI;
  2. company that holds one of its share ISINs (database, else the curated German index list);
  3. member of a German index under the same name whose own LEI is not a listed issuer (the index list named the
     operating subsidiary: MLP Banking AG for MLP SE). Kept as it is, flagged lei_conflict;
  4. company without LEI and the same normalised name, German or without a country;
  5. a new company with name and country from GLEIF. Funds are refused (GLEIF category FUND).
Nothing is deleted: a share that left the market becomes 'ended', and only after a run in which every venue answered.
Flags come from the sources only: "i.L."/"i.I." in the name, GLEIF insolvency or liquidation events, inactive entity,
lapsed LEI. Neither source marks shell companies.

Sources: ESMA FIRDS (reproduction with source named), GLEIF (CC0). One query per venue and CFI group, 5 s apart.
"""
from __future__ import annotations

import re
import sys
import time
import urllib.parse
from collections import Counter
from datetime import date

from app.db import connect
from app.instruments import FIRDS, _day, _get_json

VENUES = ("XETA", "FRAA", "STUA", "STUC", "STUE", "MUNA", "MUNC", "BERA", "DUSA", "DUSC", "HAMA", "HAMM", "HAMP", "HAMY",
          "HANA", "HANC", "XGRM", "TGAT")
CFI = ("ES", "EP")
PAGE = 500
MIN_SHARE = 0.8           # fewer live issuers than this part of the stored ones: the answer is not trusted
FIELDS = ("isin,lei,mic,status,gnr_full_name,gnr_cfi_code,mrkt_issr_trdng_rqst_flag,mrkt_trdng_start_date,"
          "mrkt_trdng_trmination_date,publication_date")
GLEIF = "https://api.gleif.org/api/v1/lei-records?page%5Bsize%5D=200&filter%5Blei%5D="
DE_INDICES = ["DAX", "MDAX", "SDAX", "TECDAX"]
EVENTS = {"LIQUIDATION": "liquidation", "VOLUNTARY_ARRANGEMENT": "insolvency", "INSOLVENCY": "insolvency", "BANKRUPTCY": "insolvency"}
NAME_FLAGS = ((re.compile(r"\bi\.\s?l\.|\bin liquidation\b|\bin abwicklung\b|\bi\.\s?a\.(?:\s|$)", re.I), "liquidation"),
              (re.compile(r"\bi\.\s?i\.|\bin insolvenz\b|insolvenzverfahren", re.I), "insolvency"))


# ---------------------------------------------------------------- pure
def firds_url(mic: str, cfi: str, start: int) -> str:
    """One filter per condition: a combined one, or an ISIN prefix, makes the register time out (504)."""
    return FIRDS + "?" + urllib.parse.urlencode([
        ("q", "*:*"), ("fq", f"mic:{mic}"), ("fq", f"gnr_cfi_code:{cfi}*"), ("fq", "latest_received_flag:1"), ("fl", FIELDS),
        ("sort", "id asc"), ("start", str(start)), ("rows", str(PAGE)), ("wt", "json")])


def live(d: dict, today: date) -> bool:
    end = _day(d.get("mrkt_trdng_trmination_date"))
    return d.get("status") != "TERM" and (end is None or end >= today)


def issuers(docs: list[dict], today: date) -> tuple[dict[str, list[dict]], dict[str, date], list[dict]]:
    """FIRDS records -> ({issuer LEI: [share, ...]} with the main share first, {ended ISIN: day}, rejected records).
    The issuer LEI of a share is the one on its most recently published live record."""
    by: dict[str, list[dict]] = {}
    rejects, seen = [], set()
    for d in docs:
        isin, cfi = (d.get("isin") or "").upper(), (d.get("gnr_cfi_code") or "").upper()
        why = ("not a German ISIN" if not isin.startswith("DE") else "not a share" if not cfi.startswith(CFI)
               else "venue not counted" if d.get("mic") not in VENUES else None)
        if why:
            if isin.startswith("DE") and isin not in seen:
                seen.add(isin)
                rejects.append({"isin": isin, "name": d.get("gnr_full_name"), "why": why})
            continue
        by.setdefault(isin, []).append(d)
    out: dict[str, list[dict]] = {}
    ended: dict[str, date] = {}
    for isin, recs in sorted(by.items()):
        act = sorted((r for r in recs if live(r, today)), key=lambda r: r.get("publication_date") or "")
        if not act:
            days = [x for r in recs if (x := _day(r.get("mrkt_trdng_trmination_date")))]
            if days:
                ended[isin] = max(days)
            continue
        r = act[-1]
        lei = next((x["lei"].strip() for x in reversed(act) if len((x.get("lei") or "").strip()) == 20), None)
        if not lei:
            rejects.append({"isin": isin, "name": r.get("gnr_full_name"), "why": "no issuer LEI in FIRDS"})
            continue
        starts = [x["mrkt_trdng_start_date"] for x in act if x.get("mrkt_trdng_start_date")]
        out.setdefault(lei, []).append(dict(
            isin=isin, lei=lei, full_name=r.get("gnr_full_name"), cfi=r.get("gnr_cfi_code"), venues=sorted({x["mic"] for x in act}),
            issuer_request=any(str(x.get("mrkt_issr_trdng_rqst_flag")).lower() in ("yes", "true", "1") for x in act),
            first_trade_date=_day(min(starts)) if starts else None))
    for shares in out.values():  # main share: ordinary before preference, widest trading, longest listed
        shares.sort(key=lambda s: (not s["cfi"].upper().startswith("ES"), -len(s["venues"]), str(s["first_trade_date"]), s["isin"]))
    return out, ended, rejects


def gleif_record(d: dict) -> dict:
    a = d.get("attributes") or {}
    e = a.get("entity") or {}
    events = [(v.get("type"), v.get("status")) for g in e.get("eventGroups") or [] for v in g.get("events") or []]
    flags = [EVENTS[t] for t, s in events if t in EVENTS and s != "WITHDRAWN_CANCELLED"]
    if e.get("status") == "INACTIVE":
        flags.append("entity_inactive")
    if (a.get("registration") or {}).get("status") == "LAPSED":
        flags.append("lei_lapsed")
    return {"lei": a.get("lei") or d.get("id"), "name": (e.get("legalName") or {}).get("name"),
            "country": (e.get("legalAddress") or {}).get("country"), "category": e.get("category"), "flags": flags,
            "city": (e.get("headquartersAddress") or {}).get("city") or (e.get("legalAddress") or {}).get("city")}


def all_flags(g: dict | None, shares: list[dict], *extra: str) -> list[str]:
    texts = [g["name"] or ""] if g else []
    texts += [s["full_name"] or "" for s in shares]
    out = set(g["flags"] if g else ()) | {x for x in extra if x}
    out |= {f for rx, f in NAME_FLAGS for t in texts if rx.search(t)}
    return sorted(out)


# ---------------------------------------------------------------- fetch
def fetch(get=None) -> tuple[list[dict], list[str]]:
    """(German-ISIN records of every venue, venues that failed)."""
    get = get or _get_json
    docs: list[dict] = []
    failed: list[str] = []
    for mic in VENUES:
        try:
            for cfi in CFI:
                start = 0
                while True:
                    resp = get(firds_url(mic, cfi, start))["response"]
                    docs += [d for d in resp.get("docs") or [] if (d.get("isin") or "").upper().startswith("DE")]
                    start += PAGE
                    if start >= resp.get("numFound", 0):
                        break
        except Exception as e:  # noqa: BLE001 - one venue down: the others still count, but nothing is ended
            failed.append(mic)
            print(f"  {mic}: {type(e).__name__}: {str(e)[:150]}", file=sys.stderr)
            if "Blocked" in type(e).__name__ or len(failed) >= 3:
                raise
    return docs, failed


def gleif_records(leis: list[str], get=None) -> dict[str, dict]:
    get = get or _get_json
    out = {}
    for i in range(0, len(leis), 100):
        for d in get(GLEIF + ",".join(leis[i:i + 100])).get("data") or []:
            g = gleif_record(d)
            out[g["lei"]] = g
    return out


# ---------------------------------------------------------------- match
class Finder:
    """Finds the stored company of a listed issuer (steps 1 to 4 of the module text)."""

    def __init__(self, conn, listed: set[str]):
        from app.indices import Matcher, de_hints, name_key
        self.conn, self.m, self.key = conn, Matcher(conn), name_key
        self.curated = {h["isin"]: h["lei"] for h in de_hints().values() if h.get("isin") and h.get("lei")}
        self.members: dict[str, set[str]] = {}
        for r in conn.execute(
                """select c.id::text as id, c.lei, m.name_as_listed from index_members m join companies c on c.id = m.company_id
                   where m.index_code = any(%s) and c.merged_into_id is null""", (DE_INDICES,)).fetchall():
            if r["lei"] not in listed:
                self.members.setdefault(name_key(r["name_as_listed"]), set()).add(r["id"])

    def lei_of(self, cid: str) -> str | None:
        return self.conn.execute("select lei from companies where id = %s", (cid,)).fetchone()["lei"]

    def empty(self, cid: str) -> bool:
        return self.conn.execute(
            """select not exists (select 1 from filings where company_id = %(c)s)
                  and not exists (select 1 from financial_values where company_id = %(c)s)
                  and not exists (select 1 from index_members where company_id = %(c)s) as e""", {"c": cid}).fetchone()["e"]

    def find(self, lei: str, names: list[str], isins: list[str]) -> tuple[str | None, str]:
        if (cid := self.m.by_lei(lei)):
            return cid, "lei"
        for isin in isins:
            cid = self.m.by_isin(isin)
            if not cid:
                r = self.conn.execute("select company_id::text as id from company_listings where isin = %s", (isin,)).fetchone()
                cid = self.m._live(r["id"]) if r else None
            if not cid and self.curated.get(isin):
                cid = self.m.by_lei(self.curated[isin])
            if cid and (self.lei_of(cid) is None or not self.empty(cid)):  # an empty shell of another entity is no match
                return cid, "isin"
        keys = {self.key(n) for n in names if n} - {""}
        for k in keys:
            if len(self.members.get(k, ())) == 1:
                return next(iter(self.members[k])), "index name"
        from app.dedupe import same_foreign_name
        cands = {r["id"]: r for k in keys for r in self.m.by_name.get(k, []) if not r["lei"]}
        hits = [c for c in cands.values() if c["country_code"] == "DE" or (c["country_code"] is None and not c["cik"])
                or any(same_foreign_name(n, c["name"], "DE") for n in names if n)]
        return (hits[0]["id"], "name") if len(hits) == 1 else (None, "")

    def same_name(self, lei: str, names: list[str]) -> list[str]:
        """Other companies under this name (another entity of the group, a merged predecessor): reported, not merged."""
        return sorted({f"{r['name']} ({r['lei'] or 'no LEI'})" for n in names if n for r in self.m.by_name.get(self.key(n), [])
                       if r["lei"] != lei})


# ---------------------------------------------------------------- store
def store(conn, found: dict[str, list[dict]], ended: dict[str, date], gleif: dict[str, dict], complete: bool, log=print) -> dict:
    from app.indices import add_identifiers, create_company
    stats: Counter = Counter()
    f = Finder(conn, set(found))
    touched: set[str] = set()
    for lei, shares in sorted(found.items(), key=lambda kv: kv[1][0]["full_name"] or ""):
        g = gleif.get(lei)
        if g and g["category"] == "FUND":
            stats["rejected"] += 1
            log(f"  - rejected {g['name']} ({lei}): GLEIF category FUND")
            continue
        names = [g["name"]] if g else []
        cid, how = f.find(lei, names, [s["isin"] for s in shares])
        extra = ""
        if cid is None:
            if not g or not g["name"]:
                stats["rejected"] += 1
                log(f"  - rejected {shares[0]['full_name']} ({lei}): no GLEIF record")
                continue
            twins = f.same_name(lei, names)
            cid, how = create_company(conn, g["name"], g["country"], lei=lei, legal_name=g["name"], city=g["city"], matcher=f.m), "created"
            log(f"  + created {g['name']} ({lei}, {g['country']}, {shares[0]['isin']})" + (f"; same name: {', '.join(twins)}" if twins else ""))
        else:
            own = f.lei_of(cid)
            if own is None:
                conn.execute("update companies set lei = %s, country_code = coalesce(country_code, %s) where id = %s and lei is null",
                             (lei, g["country"] if g else None, cid))
                log(f"  = {names[0] if names else lei}: LEI {lei} set on a stored company (matched by {how})")
            elif own != lei:
                extra = "lei_conflict"
                stats["lei_conflict"] += 1
                name = conn.execute("select name from companies where id = %s", (cid,)).fetchone()["name"]
                log(f"  ! {names[0] if names else lei} ({lei}) is stored as {name} ({own}), matched by {how}; LEI left as it is")
        stats[how] += 1
        touched.add(cid)
        prior = {r["isin"]: r["match_method"] for r in conn.execute(
            "select isin, match_method from company_listings where company_id = %s", (cid,)).fetchall()}
        flags = all_flags(g, shares, extra)
        if flags:
            log(f"  ~ {names[0] if names else lei}: {', '.join(flags)}")
        for s in shares:
            add_identifiers(conn, cid, s["isin"], None, None)
            conn.execute(
                """insert into company_listings (isin, company_id, lei, full_name, cfi, venues, status, issuer_request, flags, match_method,
                                                 first_trade_date)
                   values (%(isin)s, %(cid)s, %(lei)s, %(full_name)s, %(cfi)s, %(venues)s, 'active', %(issuer_request)s, %(flags)s, %(how)s,
                           %(first_trade_date)s)
                   on conflict (isin) do update set company_id = excluded.company_id, lei = excluded.lei, full_name = excluded.full_name,
                     cfi = excluded.cfi, venues = excluded.venues, status = 'active', issuer_request = excluded.issuer_request,
                     flags = excluded.flags, match_method = excluded.match_method, first_trade_date = excluded.first_trade_date,
                     ended_on = null, last_seen = now()""",
                {**s, "cid": cid, "flags": flags, "how": prior.get(s["isin"], how)})
        if shares[0]["isin"] and not conn.execute(
                "select 1 from company_identifiers where company_id = %s and scheme = 'isin' and is_primary", (cid,)).fetchone():
            conn.execute("update company_identifiers set is_primary = true where company_id = %s and scheme = 'isin' and value = %s",
                         (cid, shares[0]["isin"]))
    stats["share_classes"] = sum(len(s) for s in found.values())
    stored = conn.execute("select count(distinct lei) as n from company_listings where status = 'active'").fetchone()["n"]
    if not complete or len(found) < MIN_SHARE * stored:
        log("  nothing ended: a venue failed or the register returned far fewer issuers than are stored")
    else:
        now_listed = [s["isin"] for shares in found.values() for s in shares]
        for r in conn.execute("""select isin, company_id::text as cid, full_name from company_listings
                                 where status = 'active' and not (isin = any(%s))""", (now_listed,)).fetchall():
            conn.execute("update company_listings set status = 'ended', venues = '{}', ended_on = %s where isin = %s",
                         (ended.get(r["isin"], date.today()), r["isin"]))
            stats["ended"] += 1
            touched.add(r["cid"])
            log(f"  x {r['full_name']} ({r['isin']}): left the regulated market")
    update_status(conn, touched)
    return dict(stats)


def update_status(conn, cids: set[str]) -> None:
    """Listing status by the rules of app.listing; SEC registrants are left to app.listing (it reads the SEC list)."""
    from app.listing import DEREG_FORMS, PERIODIC, SQL, derive
    for cid in cids:
        c = conn.execute("select slug, cik from companies where id = %s", (cid,)).fetchone()
        if c["cik"]:
            continue
        for r in conn.execute(SQL, {"periodic": list(PERIODIC), "dereg": list(DEREG_FORMS), "slug": c["slug"]}).fetchall():
            s, basis = derive(r, None, date.today())
            conn.execute("""update companies set listing_status = %s, listing_basis = %s, listing_checked_at = now()
                            where id = %s and (listing_status, coalesce(listing_basis, '')) is distinct from (%s, %s)""", (s, basis, cid, s, basis))


def status(conn) -> dict:
    return conn.execute(
        """select count(distinct company_id) filter (where status = 'active') as companies, count(*) filter (where status = 'active') as shares,
                  count(distinct company_id) filter (where status = 'active' and flags <> '{}') as flagged,
                  count(*) filter (where status = 'ended') as ended, max(last_seen)::text as last_seen from company_listings""").fetchone()


def main(argv: list[str]) -> int:
    if argv[:1] == ["status"]:
        with connect() as conn:
            print(status(conn))
        return 0
    started, today = time.monotonic(), date.today()
    docs, failed = fetch()
    found, ended, rejects = issuers(docs, today)
    print(f"FIRDS: {len(docs)} records with a German ISIN, {len(found)} listed issuers, {len(ended)} ended shares"
          + (f"; failed venues: {', '.join(failed)}" if failed else ""))
    for r in rejects:
        print(f"  - rejected {r['name']} ({r['isin']}): {r['why']}")
    if not found:
        print("the register returned no listed issuer: nothing stored", file=sys.stderr)
        return 1
    gleif = gleif_records(sorted(found))
    with connect() as conn:  # network first, then one short transaction
        conn.execute("set local lock_timeout = '10s'")
        stats = store(conn, found, ended, gleif, complete=not failed)
        print(f"{stats}; {status(conn)}; {time.monotonic() - started:.0f} s")
        if "--dry-run" in argv:
            conn.rollback()
            print("dry run: rolled back")
        else:
            conn.commit()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
