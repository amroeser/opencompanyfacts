"""What is missing for a company, why, and which job will fetch it. Checked every day for all listed German companies.

    python -m app.completeness                    # check all listed companies, store, queue loads for the incomplete ones
    python -m app.completeness --no-queue         # check and store only
    python -m app.completeness --company <slug>   # print one company

Read by GET /v1/data-status/listed (page Data > Data status) and by app.company_load (what could not be found).
Loads queued at night: at most NIGHTLY_LOADS per day, index members first, then the company loaded longest ago; a company
is loaded again only after RELOAD_DAYS. A company whose missing items no step can fetch is not queued.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import date, timedelta

from psycopg.types.json import Jsonb

from app.db import connect

NIGHTLY_LOADS = 10
RELOAD_DAYS = 14
PRICE_DAYS = 10
KEY_FIGURES = ("revenue", "net_income", "total_assets", "total_equity")

# key, label, what fetches it, when (UTC). ESSENTIAL: a report is worth little without them
ITEMS = (
    ("wikidata", "Wikidata entry", "wikidata", "daily 05:10"),
    ("website", "Website", "wikidata", "daily 05:10"),
    ("ticker", "Ticker", "identifiers", "hourly :35"),
    ("prices", "Share prices", "prices", "daily 22:30"),
    ("reports", "Annual report", "discover, ir", "nightly 01:40"),
    ("text", "Report text", "pdf", "after each ingest"),
    ("figures", "Key figures", "de_pipeline", "nightly 03:45"),
    ("shares", "Number of shares", "shares_pdf", "nightly 03:45"),
    ("class", "Industry class", "oics", "daily 05:10"),
    ("embeddings", "Search index of the text", "embed", "hourly"),
    ("guidance", "Outlook of the company", "guidance", "daily 09:10"),
    ("people", "Management and board", "people", "daily 08:50"),
    ("news", "News", "news", "every 6 hours"),
    ("instruments", "Securities list", "instruments", "daily 10:30"),
)
# German texts of ITEMS (label, when), for the API in German (localize)
ITEMS_DE = {
    "wikidata": ("Wikidata-Eintrag", "täglich 05:10"),
    "website": ("Website", "täglich 05:10"),
    "ticker": ("Börsenkürzel", "stündlich :35"),
    "prices": ("Aktienkurse", "täglich 22:30"),
    "reports": ("Geschäftsbericht", "nachts 01:40"),
    "text": ("Berichtstext", "nach jedem Einlesen"),
    "figures": ("Kennzahlen", "nachts 03:45"),
    "shares": ("Aktienanzahl", "nachts 03:45"),
    "class": ("Branchenklasse", "täglich 05:10"),
    "embeddings": ("Suchindex des Textes", "stündlich"),
    "guidance": ("Ausblick des Unternehmens", "täglich 09:10"),
    "people": ("Vorstand und Aufsichtsrat", "täglich 08:50"),
    "news": ("Nachrichten", "alle 6 Stunden"),
    "instruments": ("Wertpapierliste", "täglich 10:30"),
}
assert set(ITEMS_DE) == {i[0] for i in ITEMS}
ESSENTIAL = ("reports", "text", "figures", "prices", "class")
ADVISORY = ("wikidata", "embeddings", "guidance", "people", "news", "instruments")  # absent for many small companies: shown, not counted

SQL = """
select c.id::text as id, c.slug, c.name, c.lei, c.wikidata_id, c.homepage_url, c.oics_code, c.industry_label, c.fiscal_year_end_mmdd as mmdd,
  (select string_agg(distinct index_code, ',') from index_members m where m.company_id = c.id) as idx,
  exists (select 1 from de_listed l where l.company_id = c.id) as listed,
  (select array_agg(distinct f) from company_listings l, unnest(l.flags) f where l.company_id = c.id and l.status = 'active') as flags,
  (select array_agg(distinct f.fiscal_year order by f.fiscal_year) from filings f join filing_types t on t.id = f.filing_type_id and t.code = 'AR'
     where f.company_id = c.id and f.withdrawn_at is null) as years,
  (select count(*) from filings f join filing_texts x on x.filing_id = f.id and x.is_current where f.company_id = c.id) as texts,
  (select string_agg(distinct f.status_detail, '; ') from filings f where f.company_id = c.id and f.status = 'failed') as text_error,
  (select max(v.fiscal_year) from financial_values v where v.company_id = c.id and v.known_to is null and v.fiscal_period = 'FY') as last_fy,
  (select max(date) from price_bars b where b.company_id = c.id) as last_price,
  (select status from price_symbols s where s.company_id = c.id) as price_status,
  (select symbol from price_symbols s where s.company_id = c.id) as price_symbol,
  exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme = 'ticker') as ticker,
  (select result from identifier_lookups l where l.company_id = c.id) as ticker_result,
  exists (select 1 from financial_values v where v.company_id = c.id and v.known_to is null
          and v.line_item_code in ('shares_outstanding', 'shares_weighted_basic', 'shares_weighted_diluted')) as shares,
  exists (select 1 from filing_chunks k where k.company_id = c.id) as chunks,
  exists (select 1 from filing_chunks k where k.company_id = c.id and k.embedding is null) as chunks_open,
  exists (select 1 from guidance_statements g where g.company_id = c.id) as guidance,
  exists (select 1 from company_people p where p.company_id = c.id) as people,
  exists (select 1 from news_items n where n.company_id = c.id) as news,
  (select last_note from news_targets n where n.company_id = c.id) as news_note,
  exists (select 1 from instruments i where i.company_id = c.id) as instruments
from companies c where c.id = %s"""


def _maps(conn, cid: str) -> list[str]:
    """Reasons why the statement pages of this company's reports were rejected."""
    from pathlib import Path

    from app.financials_pdf import pagemaps
    pages = pagemaps.load()
    rows = conn.execute("""select f.fiscal_year as fy, d.storage_key as k from filings f join filing_documents d on d.filing_id = f.id and d.role = 'main'
                           join filing_types t on t.id = f.filing_type_id and t.code = 'AR' where f.company_id = %s order by f.fiscal_year desc""", (cid,)).fetchall()
    out = []
    for r in rows:
        m = pages.get(Path(r["k"]).name[:12])
        if m and m.get("rejected"):
            out.append(f"{r['fy']}: {m['rejected']}")
        elif not m:
            out.append(f"{r['fy']}: statement pages not found")
    return out[:3]


def items(r: dict, figures: set[str], miss: dict | None, docs: int, today: date, maps: list[str]) -> list[dict]:
    """The checks for one company row (pure). docs: report addresses found; miss: what the report search noted.
    Each reason is written in English (why) and German (why_de); localize() shows the one of the request's language."""
    from app.discover_reports import wanted_years
    pe = f"2000-{r['mmdd'][:2]}-{r['mmdd'][-2:]}" if r.get("mmdd") else None
    latest = wanted_years(set(), pe, today)[0]
    years = [y for y in r["years"] or [] if y]
    why: dict[str, tuple[str, str] | None] = {}

    def same(text: str) -> tuple[str, str]:  # a note written by another job (data): the same in both languages
        return (text, text)
    why["wikidata"] = None if r["wikidata_id"] else ("no Wikidata entry proven by LEI or ISIN", "kein über LEI oder ISIN belegter Wikidata-Eintrag")
    why["website"] = None if r["homepage_url"] else ("Wikidata and Wikipedia name no website", "Wikidata und Wikipedia nennen keine Website")
    why["ticker"] = None if r["ticker"] else same(r["ticker_result"]) if r["ticker_result"] else ("not looked up yet", "noch nicht gesucht")
    if r["last_price"] and r["last_price"] >= today - timedelta(days=PRICE_DAYS):
        why["prices"] = None
    elif r["last_price"]:
        why["prices"] = (f"last price {r['last_price']}", f"letzter Kurs {r['last_price']}")
    elif r["price_status"] == "no_data":
        why["prices"] = (f"the price source has no data for {r['price_symbol']}", f"die Kursquelle hat keine Daten für {r['price_symbol']}")
    else:
        why["prices"] = ("no ticker", "kein Börsenkürzel") if not r["ticker"] else ("not fetched yet", "noch nicht abgerufen")
    if years and max(years) >= latest:
        why["reports"] = None
    elif docs and not years:
        why["reports"] = ("report address found, not read in yet", "Adresse des Berichts gefunden, noch nicht eingelesen")
    else:
        head = ((f"{latest} not found, searched {miss['tried']}", f"{latest} nicht gefunden, gesucht am {miss['tried']}") if miss else
                (f"{latest} not searched yet", f"{latest} noch nicht gesucht") if r["lei"] else
                ("no LEI: reports cannot be filed", "kein LEI: Berichte lassen sich nicht zuordnen"))
        newest = (f"; newest stored: {max(years)}", f"; neuester gespeicherter: {max(years)}") if years else ("", "")
        site = ("", "") if r["homepage_url"] else ("; no website to search", "; keine Website zum Durchsuchen")
        why["reports"] = (head[0] + newest[0] + site[0], head[1] + newest[1] + site[1])
    why["text"] = None if r["texts"] else same(r["text_error"]) if r["text_error"] else (
        ("no report", "kein Bericht") if not years else ("not converted yet", "noch nicht umgewandelt"))
    lack = [k for k in KEY_FIGURES if k not in figures]
    if not lack and (r["last_fy"] or 0) >= latest - 1:
        why["figures"] = None
    elif not r["texts"]:
        why["figures"] = ("no report text", "kein Berichtstext")
    else:
        head = (f"newest year {r['last_fy']}", f"neuestes Jahr {r['last_fy']}") if not lack else (
            "not read: " + ", ".join(lack), "nicht gelesen: " + ", ".join(lack))
        tail = "; " + "; ".join(maps) if maps else ""
        why["figures"] = (head[0] + tail, head[1] + tail)
    why["shares"] = None if r["shares"] else ("no report text", "kein Berichtstext") if not r["texts"] else (
        "the report text states no usable share count", "der Berichtstext nennt keine verwendbare Aktienanzahl")
    why["class"] = None if r["oics_code"] else (
        (f"industry '{r['industry_label']}' has no class", f"die Branche '{r['industry_label']}' hat keine Klasse") if r["industry_label"] else
        ("no industry source and no report text", "keine Branchenquelle und kein Berichtstext") if not r["texts"] else
        ("the report text fits no class clearly enough", "der Berichtstext passt zu keiner Klasse eindeutig genug"))
    why["embeddings"] = None if r["chunks"] and not r["chunks_open"] else ("no text", "kein Text") if not r["chunks"] else (
        "waiting for the hourly run", "wartet auf den stündlichen Lauf")
    why["guidance"] = None if r["guidance"] else ("no report text", "kein Berichtstext") if not r["texts"] else (
        "no outlook statement recognised", "keine Ausblicksaussage erkannt")
    why["people"] = None if r["people"] else ("none named in report, Wikidata or Wikipedia", "weder im Bericht noch in Wikidata oder Wikipedia genannt")
    why["news"] = None if r["news"] else same(r["news_note"]) if r["news_note"] else ("not read yet", "noch nicht gelesen")
    why["instruments"] = None if r["instruments"] else ("not looked up yet, or none in the register", "noch nicht gesucht oder keine im Register")
    return [{"key": k, "label": label, "ok": why[k] is None, "why": why[k] and why[k][0], "why_de": why[k] and why[k][1],
             "job": job, "when": when, "advisory": k in ADVISORY}
            for k, label, job, when in ITEMS]


def localize(item: dict) -> dict:
    """A stored or fresh check item with label, reason and time in the request's language (app.i18n), without why_de.
    Items stored before why_de existed keep their English reason."""
    from app.i18n import lang
    out = {k: v for k, v in item.items() if k != "why_de"}
    if lang() == "de":
        de = ITEMS_DE.get(item.get("key"))
        if de:
            out["label"] = de[0]
            if "when" in out:
                out["when"] = de[1]
        if item.get("why_de"):
            out["why"] = item["why_de"]
    return out


def check(conn, cid: str, disc: dict | None = None, today: date | None = None) -> dict:
    """{id, slug, name, idx, listed, items}. Only reads."""
    from app import discover_reports as dr
    disc = dr.load_json(dr.DISCOVERED) if disc is None else disc
    today = today or date.today()
    r = conn.execute(SQL, (cid,)).fetchone()
    figures = {x["c"] for x in conn.execute(
        """select distinct line_item_code as c from financial_values where company_id = %s and known_to is null and fiscal_period = 'FY'
           and fiscal_year = %s and line_item_code = any(%s)""", (cid, r["last_fy"], list(KEY_FIGURES))).fetchall()}
    docs = sum(1 for d in disc.get("documents", []) if d.get("lei") and d.get("lei") == r["lei"])
    miss = (disc.get("misses") or {}).get(r["lei"])
    need_maps = r["texts"] and len(figures) < len(KEY_FIGURES)
    return {"id": r["id"], "slug": r["slug"], "name": r["name"], "idx": r["idx"], "listed": r["listed"], "flags": r["flags"] or [], "lei": r["lei"],
            "items": items(r, figures, miss, docs, today, _maps(conn, cid) if need_maps else [])}


def missing(c: dict, keys: tuple[str, ...] | None = None) -> list[dict]:
    return [{k: i.get(k) for k in ("key", "label", "why", "why_de")} for i in c["items"] if not i["ok"] and (i["key"] in keys if keys else not i["advisory"])]


def run(queue: bool = True) -> dict:
    from app import discover_reports as dr
    from app.company_load import enqueue
    disc, t0 = dr.load_json(dr.DISCOVERED), time.monotonic()
    stats = {"checked": 0, "complete": 0, "queued": 0}
    todo = []
    with connect() as conn:
        ids = [r["id"] for r in conn.execute(
            """select distinct c.id::text as id from companies c left join index_members m on m.company_id = c.id and m.index_code = any(%s)
               where c.merged_into_id is null and (m.company_id is not null or exists (select 1 from de_listed l where l.company_id = c.id))""",
            (list(dr.DE_INDICES),)).fetchall()]
        conn.commit()
        for cid in ids:
            c = check(conn, cid, disc)
            lack = missing(c)
            conn.execute("""insert into company_completeness (company_id, complete, items) values (%s, %s, %s)
                            on conflict (company_id) do update set checked_at = now(), complete = excluded.complete, items = excluded.items""",
                         (cid, not lack, Jsonb(c["items"])))
            conn.commit()
            stats["checked"] += 1
            stats["complete"] += not lack
            if missing(c, ESSENTIAL):
                todo.append((not c["idx"], c))
        conn.execute("delete from company_completeness where not (company_id = any(%s::uuid[]))", (ids,))
        conn.commit()
        if queue and todo:
            last = {r["id"]: r["at"] for r in conn.execute("select company_id::text as id, max(created_at) as at from company_loads group by 1").fetchall()}
            old = conn.execute("select now() - make_interval(days => %s) as t", (RELOAD_DAYS,)).fetchone()["t"]
            todo = [x for x in todo if last.get(x[1]["id"]) is None or last[x[1]["id"]] < old]
            todo.sort(key=lambda x: (x[0], last.get(x[1]["id"]) is not None, str(last.get(x[1]["id"]) or ""), bool(x[1]["flags"]), x[1]["name"]))
            for _, c in todo[:NIGHTLY_LOADS]:
                stats["queued"] += enqueue(conn, c["id"], "nightly")["status"] == "queued"
            stats["waiting"] = max(0, len(todo) - NIGHTLY_LOADS)
    stats["seconds"] = round(time.monotonic() - t0)
    return stats


def main(argv: list[str]) -> int:
    if "--company" in argv:
        with connect() as conn:
            cid = conn.execute("select id::text from companies where slug = %s", (argv[argv.index("--company") + 1],)).fetchone()["id"]
            print(json.dumps(check(conn, cid), indent=1, ensure_ascii=False, default=str))
        return 0
    print(run("--no-queue" not in argv))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
