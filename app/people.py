"""People and governing bodies of a company, from public mandatory disclosures and Wikidata.

    .venv/bin/python -m app.people [--company SLUG,...] [--limit N] [--recent-days N] [--skip-wikidata] [--skip-reports]

The nightly worker job reads only annual-report texts converted in the last 14 days (--recent-days 14).

Sources (each row keeps its source):
- SEC Forms 3/4/5 (insider_transactions): reporting owners who are directors or officers, with the title they report.
  Dates are the first and the last filing seen, not appointment dates.
- Annual-report text: members of the management board / supervisory board / executive board named next to their
  role ("Dr. Jane Doe, Chief Financial Officer"; "Max Mustermann (Vorsitzender des Aufsichtsrats)"). Rule-based,
  confidence 0.6, with page and character offset of the passage.
- Wikidata (CC0): chief executive officer (P169), chairperson (P488) and board members (P3320) with start and end
  qualifiers, for companies with a Wikidata id.

Personal data: names of officers and board members are published by the companies under legal obligations. The
operator processes them under legitimate interest; see docs/self-hosting.md, "Personal data in the filings", for
objection and erasure. The table is not part of the public bulk export.
"""
from __future__ import annotations

import re
import sys
import time
import unicodedata
from datetime import date

from app.db import connect
from app.i18n import pick, tl

BODY_LABELS = {"management_board": ("Management board", "Vorstand"), "supervisory_board": ("Supervisory board", "Aufsichtsrat"),
               "board_of_directors": ("Board of directors", "Board of Directors (Verwaltungsrat)"),
               "executive": ("Executive officers", "Geschäftsleitung (Executive Officers)"), "officer": ("Officers", "Leitende Angestellte (Officers)")}

# the notes stored with each row (written below in English), in both languages for the response
DATES_NOTES = {"first and last Form 3/4/5 filed": "erstes und letztes eingereichtes Form 3/4/5",
               "named in the annual report published on this date": "genannt im an diesem Tag veröffentlichten Geschäftsbericht",
               "start and end as recorded in Wikidata": "Beginn und Ende laut Wikidata"}

# ───────────────────────── names ─────────────────────────

NAME_STOP = {"der", "die", "das", "des", "und", "the", "and", "of", "group", "board", "company", "gmbh", "ag", "se", "inc",
             "plc", "llc", "corp", "januar", "februar", "march", "april", "mai", "june", "juli", "august", "september",
             "oktober", "october", "november", "dezember", "december", "chief", "officer", "member", "mitglied", "vorstand",
             "aufsichtsrat", "report", "bericht", "total", "gesamt", "summe", "since", "seit", "until", "bis", "former",
             "vice", "president", "senior", "executive", "director", "manager", "head", "global", "financial", "operating",
             "chair", "chairman", "chairwoman", "deputy", "nationality", "with", "mit", "german", "stock", "corporation", "act",
             "gesetz", "aktiengesetz", "swedish", "american", "british", "french", "dutch", "swiss", "danish", "born", "geboren",
             "appointed", "bestellt", "term", "amtszeit", "age", "alter", "independent", "unabhängig", "employee", "arbeitnehmer",
             "representative", "vertreter", "shareholder", "aktionär", "annual", "general", "meeting", "hauptversammlung",
             "dear", "liebe", "sehr", "geehrte", "letter", "brief", "interview", "statement", "erklärung", "message",
             "management", "human", "resources", "personal", "finance", "finanzen", "legal", "recht", "technology", "operations",
             "sales", "vertrieb", "marketing", "strategy", "strategie", "digital", "integrity", "compliance", "region", "division",
             # column headings of a board table ("Mandate Mandate", Schott Pharma 2025)
             "mandate", "mandat", "mandates", "mandats", "position", "positions", "funktion", "function", "ressort", "committee",
             "ausschuss", "ausschüsse", "membership", "mitgliedschaft", "other", "weitere", "external", "externe", "name"}


def person_key(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(dr|prof|mr|mrs|ms|jr|sr|phd|h\.?\s?c)\b\.?", " ", s)
    return " ".join(sorted(re.findall(r"[a-z]{2,}", s)))


def display_from_sec(name: str) -> str:
    """SEC reporting-owner names are 'LAST FIRST MIDDLE'. Pure function (tested)."""
    parts = name.replace(",", " ").split()
    if len(parts) < 2:
        return name.title()
    out = parts[1:] + parts[:1]
    return " ".join(p if len(p) == 1 else p.title() for p in out)


def plausible_name(name: str) -> bool:
    toks = [t for t in re.split(r"\s+", name.strip()) if t]
    core = [t for t in toks if t.rstrip(".").lower() not in ("dr", "prof", "h.c", "ing", "dipl")]
    if not 2 <= len(core) <= 4:
        return False
    if any(t.lower().strip(".,") in NAME_STOP or ROLE_WORD.search(t) for t in core):
        return False
    return all(re.match(r"^[A-ZÄÖÜ][a-zäöüßéèáàóòíìñç'’\-]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*\.?$", t) or re.match(r"^[A-Z]\.$", t) for t in core)


# ───────────────────────── SEC Forms 3/4/5 ─────────────────────────

def sec_roles(relationship: str | None) -> list[tuple[str, str]]:
    """'Director,Officer (Chief Executive Officer)' -> [('Director','board_of_directors'), ('Chief Executive Officer','executive')]."""
    out = []
    for part in re.split(r",(?![^()]*\))", relationship or ""):
        part = part.strip()
        if part == "Director":
            out.append(("Director", "board_of_directors"))
        elif part.startswith("Officer"):
            m = re.search(r"\((.+)\)", part)
            title = (m.group(1).strip() if m else "Officer") or "Officer"
            if title.lower() in ("see remarks", "see remarks below", "none"):
                title = "Officer"
            out.append((title[:120], "executive" if re.search(r"chief|ceo|cfo|coo|president|chair", title, re.I) else "officer"))
    return out


def from_sec(conn, company_ids: list[str] | None) -> int:
    rows = conn.execute(
        """select company_id::text, person_name, relationship, min(filed_on) as first, max(filed_on) as last,
                  (array_agg(accession order by filed_on desc))[1] as accession
           from insider_transactions
           where person_name is not null and relationship ~ '(Director|Officer)' and issuer_cik is not null  -- SEC rows only (EU MAR rows have none)
             and (%(ids)s::uuid[] is null or company_id = any(%(ids)s::uuid[]))
           group by company_id, person_name, relationship""", {"ids": company_ids}).fetchall()
    batch = []
    for r in rows:
        for role, body in sec_roles(r["relationship"]):
            batch.append((r["company_id"], person_key(r["person_name"]), r["person_name"], display_from_sec(r["person_name"]),
                          role, body, r["first"], r["last"], "first and last Form 3/4/5 filed", "sec_form345", None, None,
                          None, r["accession"], 1.0))
    _upsert(conn, batch)
    return len(batch)


# ───────────────────────── annual reports ─────────────────────────

ROLE_PATTERNS: list[tuple[str, str, str]] = [  # regex, normalised role, body
    (r"vorsitzende[rn]? des vorstands|vorstandsvorsitzende[rn]?|chief executive officer|ceo|chairman of the (?:board of management|executive board)|"
     r"chair(?:man|woman|person)? of the (?:board of management|executive board)", "Chief Executive Officer", "management_board"),
    (r"finanzvorstand|finanzvorständin|chief financial officer|cfo", "Chief Financial Officer", "management_board"),
    (r"mitglied des vorstands|vorstandsmitglied|member of the (?:board of management|executive board|management board)",
     "Member of the management board", "management_board"),
    (r"vorsitzende[rn]? des aufsichtsrats|aufsichtsratsvorsitzende[rn]?|chair(?:man|woman|person)? of the supervisory board",
     "Chair of the supervisory board", "supervisory_board"),
    (r"stellvertretende[rn]? vorsitzende[rn]? des aufsichtsrats|deputy chair(?:man|woman|person)? of the supervisory board",
     "Deputy chair of the supervisory board", "supervisory_board"),
    (r"mitglied des aufsichtsrats|aufsichtsratsmitglied|member of the supervisory board", "Member of the supervisory board",
     "supervisory_board"),
]
NAME = r"(?P<name>(?:(?:Dr|Prof)\.\s?(?:-Ing\.\s?|h\.\s?c\.\s?)?)*[A-ZÄÖÜ][a-zäöüßéèáóíñ'’\-]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*(?:\s(?:[A-Z]\.|[A-ZÄÖÜ][a-zäöüßéèáóíñ'’\-]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*)){1,3})"
# a word of a job title inside a name: the name of the line above ran into it
ROLE_WORD = re.compile(r"(?i)vorsitz|vorstand|aufsichtsrat|mitglied|officer|chief|chair|geschäftsführ|director")
# the name keeps its capitalisation rules; only the role is matched case-insensitively
REPORT_RX = [(re.compile(rf"{NAME}\s*(?:,|\(|–|-|:)\s*(?:(?i:{rx}))\b"), role, body) for rx, role, body in ROLE_PATTERNS]
# four words on such a line are two people side by side
LINE_NAME = NAME.replace("{1,3}", "{1,2}")
# signature blocks and board lists: the name alone on its line, the role on the next one
REPORT_RX += [(re.compile(rf"(?m)^[ \t•]*{LINE_NAME}[ \t]*\n+[ \t]*(?i:{rx})\b"), role, body) for rx, role, body in ROLE_PATTERNS]


def people_in_text(text: str, max_hits: int = 400) -> list[dict]:
    """(name, role, body, char) from an annual report text. Pure function (tested)."""
    out: dict[tuple[str, str], dict] = {}
    for rx, role, body in REPORT_RX:
        for m in rx.finditer(text):
            toks = re.sub(r"\s+", " ", m.group("name")).strip().split(" ")
            while toks and toks[0].lower().strip(".,") in NAME_STOP:
                toks = toks[1:]  # "Management Tim Scharwath": a heading word run into the name
            name = " ".join(toks)
            if not plausible_name(name):
                continue
            k = (person_key(name), role)
            if k not in out:
                out[k] = {"name": name, "role": role, "body": body, "char": m.start()}
            if len(out) >= max_hits:
                return list(out.values())
    return list(out.values())


def from_reports(conn, company_ids: list[str] | None, limit: int, recent_days: int | None = None) -> int:
    from app.sections import Pages, text_of

    rows = conn.execute(
        """select distinct on (f.company_id) f.id::text as id, f.company_id::text as company_id, f.released_at,
                  ft.storage_key, ft.id::text as text_id
           from filings f join filing_types t on t.id = f.filing_type_id
           join filing_texts ft on ft.filing_id = f.id and ft.is_current
           where t.code = 'AR' and (%(ids)s::uuid[] is null or f.company_id = any(%(ids)s::uuid[]))
             and (%(days)s::int is null or ft.created_at > now() - make_interval(days => %(days)s::int))
           order by f.company_id, f.released_at desc""", {"ids": company_ids, "days": recent_days}).fetchall()[:limit]
    n = 0
    for r in rows:
        text, complete = text_of({"storage_key": r["storage_key"]}, [])
        if not complete:
            continue
        pages = Pages(text)
        hits = people_in_text(text)
        batch = [(r["company_id"], person_key(h["name"]), h["name"], h["name"], h["role"], h["body"], None,
                  r["released_at"].date() if r["released_at"] else None, "named in the annual report published on this date",
                  "annual_report", r["id"], pages.at(h["char"]), h["char"], None, 0.6) for h in hits]
        _upsert(conn, batch)
        n += len(batch)
    return n


# ───────────────────────── Wikidata ─────────────────────────

WD_PROPS = {"P169": ("Chief Executive Officer", "executive"), "P488": ("Chairperson", "board_of_directors"),
            "P3320": ("Board member", "board_of_directors")}


COMPANY_WORDS = re.compile(r"\b(ag|se|gmbh|inc|corp|corporation|ltd|limited|plc|llc|kgaa|group|holding|company|bank|fund|trust|foundation|stiftung)\b", re.I)


def wikidata_people(entity: dict | None) -> list[tuple]:
    """[(person item, name, role, body, start, end)] of an item page; organisations in these fields are left out."""
    from app.wikimedia import wd_date
    out = []
    for prop, (role, body) in WD_PROPS.items():
        for c in (entity or {}).get("claims", {}).get(prop, []):
            v = c["mainsnak"]["datavalue"]["value"]
            name = v.get("label") if isinstance(v, dict) else None
            if c["rank"] == "deprecated" or not name or re.match(r"^Q\d+$", name) or COMPANY_WORDS.search(name):
                continue
            q = lambda p: wd_date(next((x["datavalue"]["value"] for x in c["qualifiers"].get(p, [])), None))  # noqa: B023, E731
            out.append((v["id"], name, role, body, q("P580"), q("P582")))
    return out


def from_wikidata(conn, company_ids: list[str] | None, limit: int, minutes: float = 20) -> int:
    """Item pages, one per 5 seconds, cached 30 days; what does not fit into the time budget is read on the next nights."""
    from app import wikimedia as W

    rows = conn.execute(
        """select id::text, wikidata_id, country_code from companies c where wikidata_id is not null
             and (%(ids)s::uuid[] is null or id = any(%(ids)s::uuid[]))
           order by exists (select 1 from index_members m where m.company_id = c.id) desc,
                    exists (select 1 from de_listed l where l.company_id = c.id) desc, id limit %(limit)s""",
        {"ids": company_ids, "limit": limit}).fetchall()
    conn.commit()
    n, deadline = 0, time.monotonic() + minutes * 60
    with W.new_client() as client:
        for r in rows:
            try:
                e = W.item(client, r["wikidata_id"], cached_only=time.monotonic() > deadline)
            except W.Unavailable as ex:
                print(f"  Wikidata: {ex}")
                deadline = 0
                continue
            batch = [(r["id"], person_key(name), name, name, role, body, start, end, "start and end as recorded in Wikidata",
                      "wikidata", None, None, None, pq, 0.9) for pq, name, role, body, start, end in wikidata_people(e)]
            if batch:
                _upsert(conn, batch)
                conn.commit()
            n += len(batch)
    return n


# ───────────────────────── storage and query ─────────────────────────

def _upsert(conn, batch: list[tuple]) -> None:
    if not batch:
        return
    erased = {(r["person_key"], r["company_id"]) for r in conn.execute(
        "select person_key, company_id::text from people_erasures").fetchall()}
    batch = [b for b in batch if (b[1], None) not in erased and (b[1], b[0]) not in erased]
    if not batch:
        return
    conn.cursor().executemany(
        """insert into company_people (company_id, person_key, person_name, display_name, role, body, from_date, to_date,
                                       dates_note, source_kind, source_filing_id, source_page, source_char, source_ref, confidence)
           values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
           on conflict (company_id, source_kind, person_key, role) do update set
             person_name = excluded.person_name, display_name = excluded.display_name, body = excluded.body,
             from_date = least(company_people.from_date, excluded.from_date),
             to_date = case when excluded.source_kind = 'wikidata' then excluded.to_date
                            else greatest(company_people.to_date, excluded.to_date) end,
             source_filing_id = coalesce(excluded.source_filing_id, company_people.source_filing_id),
             source_page = coalesce(excluded.source_page, company_people.source_page),
             source_char = coalesce(excluded.source_char, company_people.source_char),
             source_ref = coalesce(excluded.source_ref, company_people.source_ref), last_seen = now()""", batch)
    conn.commit()


BODY_RANK = {b: i for i, b in enumerate(BODY_LABELS)}  # a person is listed once, under the highest body any source names


CEO, CFO = "Chief Executive Officer", "Chief Financial Officer"
FILED = ("sec_form345", "annual_report")      # what the company or the person reported itself; Wikidata is written by anybody
OFFICE = r"(?:(?:(?:executive |senior |group )*(?:vice |co-|deputy )?(?:chair(?:man|woman|person)?(?: of the (?:board|management board|executive board|board of management)(?: of directors)?)?|president|director|founder|treasurer|secretary|principal accounting officer|controller)|evp|svp|co-?founder|group|and|&|,|/|;|-|\s|the|interim )*)"
TOP_RX = ((CEO, re.compile(rf"^{OFFICE}(?:co-?)?(?:chief executive officer|chief executive|CEO){OFFICE}$", re.I)), (CFO, re.compile(rf"^{OFFICE}(?:chief financial officer|CFO){OFFICE}$", re.I)))
NO_NAME = re.compile(r"\b(?:committee|officer|board|company|group|team|department|council|office|ausschuss|gesellschaft|director|Co)\b\.?$", re.I)


def top_role(role: str) -> str | None:
    """Chief executive or chief financial officer of the whole company; None for anything else, also for the head of a part
    ("CEO Worldwide Stores") and for interim or former ones. Pure."""
    return next((name for name, rx in TOP_RX if rx.match((role or "").strip())), None)


def settle(people: dict[str, dict]) -> None:
    """Removes top roles that the sources do not agree on; changes `people` (key -> {roles: [(role, kind, last)]}). Pure.

    1. A person with two different top roles keeps the one a filing names; when filings name both or none, neither.
    2. A top role with several holders stays with those whom filings name, when that is one person or the filings say Co-; with Wikidata
       only, or with several filers, nobody keeps it, except the one person two kinds of sources agree on."""
    for p in people.values():
        # Wikidata alone does not give a top role: anybody can write there and old entries stay
        p["roles"] = [x for x in p["roles"] if not (x[1] == "wikidata" and (top_role(x[0]) or re.search(r"chief (?:executive|financial)|\bC[EF]O\b", x[0], re.I))
                                                    and not any(y[1] in FILED and top_role(y[0]) == top_role(x[0]) for y in p["roles"]))]
        if NO_NAME.search(p.get("name") or "") or any(len(w.strip(".")) < 3 and not w.endswith(".") and w[-1:].islower() and len(w) == 2 for w in (p.get("name") or "").split()[-1:]):
            p["roles"] = [x for x in p["roles"] if not top_role(x[0])]      # not a person's name
        tops: dict[str, set[str]] = {}
        for role, kind, _ in p["roles"]:
            t = top_role(role)
            if t:
                tops.setdefault(t, set()).add(kind)
        if len(tops) > 1:
            filed = [t for t, kinds in tops.items() if kinds & set(FILED)]
            keep = filed[0] if len(filed) == 1 else None
            p["roles"] = [x for x in p["roles"] if top_role(x[0]) in (None, keep)]
    for name in (CEO, CFO):
        holders = {k: {kind for role, kind, _ in p["roles"] if top_role(role) == name} for k, p in people.items()}
        holders = {k: kinds for k, kinds in holders.items() if kinds}
        if len(holders) < 2:
            continue
        if all(any("co-" in role.lower() for role, _, _ in people[k]["roles"]) for k in holders):
            continue
        filed = [k for k, kinds in holders.items() if kinds & set(FILED)]
        sec = [k for k, kinds in holders.items() if "sec_form345" in kinds]
        both = [k for k, kinds in holders.items() if len(kinds) > 1]
        keep = filed[0] if len(filed) == 1 else both[0] if len(both) == 1 else sec[0] if len(sec) == 1 else None
        for k in holders:
            if k != keep:
                people[k]["roles"] = [x for x in people[k]["roles"] if top_role(x[0]) != name]


def people_of(conn, company_id: str, include_former: bool = False) -> dict:
    """People grouped by body; one entry per person, with every role and every source that names them."""
    rows = conn.execute(
        """select p.*, f.title as filing_title, f.released_at::date as filing_date,
                  (select max(a.released_at)::date from filings a join filing_types t on t.id = a.filing_type_id where a.company_id = p.company_id and t.code = 'AR') as newest_report
           from company_people p left join filings f on f.id = p.source_filing_id
           where p.company_id = %s order by p.confidence desc, p.source_kind""", (company_id,)).fetchall()
    today = date.today()
    people: dict[str, dict] = {}
    for r in rows:
        # SEC owners who have not filed for two years and Wikidata entries with an end date count as former
        former = (r["source_kind"] == "wikidata" and r["to_date"] is not None and r["to_date"] < today) or \
                 (r["source_kind"] == "sec_form345" and r["to_date"] is not None and (today - r["to_date"]).days > 730)
        p = people.setdefault(r["person_key"], {"name": r["display_name"], "roles": [], "body": r["body"], "former": True,
                                                "from": None, "to": None, "sources": []})
        if BODY_RANK[r["body"]] < BODY_RANK[p["body"]]:
            p["body"] = r["body"]
        if len(r["display_name"]) > len(p["name"]):
            p["name"] = r["display_name"]  # "Arthur D. Levinson" over "Arthur D Levinson"
        # a report names the people of its time: an older report than the newest one says nothing about today
        old = r["source_kind"] == "annual_report" and r["filing_date"] is not None and ((today - r["filing_date"]).days > 550 or (r["newest_report"] is not None and (r["newest_report"] - r["filing_date"]).days > 200))
        if include_former or not (former or (old and top_role(r["role"]))):      # a role that its source says has ended is not a role of today
            p["roles"].append((r["role"], r["source_kind"], r["to_date"]))
        p["former"] = p["former"] and former
        if r["from_date"] and (p["from"] is None or r["from_date"].isoformat() < p["from"]):
            p["from"] = r["from_date"].isoformat()
        if r["to_date"] and (p["to"] is None or r["to_date"].isoformat() > p["to"]):
            p["to"] = r["to_date"].isoformat()
        src = {"kind": r["source_kind"], "role": r["role"], "dates_note": pick((r["dates_note"], DATES_NOTES[r["dates_note"]])) if r["dates_note"] in DATES_NOTES else r["dates_note"], "confidence": r["confidence"]}
        if r["source_kind"] == "wikipedia" and r["source_ref"]:
            src.update(label="Wikipedia (CC BY-SA 4.0)", url=f"https://de.wikipedia.org/wiki/{r['source_ref'].replace(' ', '_')}")
        if r["source_kind"] == "wikidata" and r["source_ref"]:
            src.update(label="Wikidata (CC0)", url=f"https://www.wikidata.org/wiki/{r['source_ref']}")
        elif r["source_kind"] == "sec_form345":
            src.update(label="SEC Form 3/4/5", accession=r["source_ref"])
        else:
            src.update(label=tl("Annual report", "Geschäftsbericht"), filing_id=str(r["source_filing_id"]) if r["source_filing_id"] else None,
                       filing_title=r["filing_title"], page=r["source_page"], offset=r["source_char"])
        ident = (src["kind"], src.get("url"), src.get("accession"), src.get("filing_id"))
        if ident not in {(x["kind"], x.get("url"), x.get("accession"), x.get("filing_id")) for x in p["sources"]}:
            p["sources"].append(src)  # one entry per source document, even when it names several roles
    items = [p for p in people.values() if include_former or not p["former"]]
    if not include_former:
        settle({k: p for k, p in people.items() if not p["former"]})
    for p in items:
        names: list[str] = []
        for role, _, _ in p["roles"]:
            if not any(x.lower().replace(" ", "") == role.lower().replace(" ", "") for x in names):
                names.append(role)
        p["roles"] = names
        p["role"] = " · ".join(p["roles"][:3])
    groups = []
    for body, label in BODY_LABELS.items():
        members = sorted([p for p in items if p["body"] == body], key=lambda p: (p["former"], p["name"]))
        if members:
            groups.append({"body": body, "label": pick(label), "people": members})
    return {"company_id": company_id, "groups": groups, "count": len(items),
            "note": tl("Names come from public mandatory disclosures (SEC Forms 3/4/5, annual reports) and from Wikidata (CC0) and Wikipedia (CC BY-SA 4.0). "
                       "Dates mean what each source says, not necessarily appointment dates.",
                       "Die Namen stammen aus öffentlichen Pflichtveröffentlichungen (SEC Forms 3/4/5, Geschäftsberichte) sowie aus Wikidata (CC0) "
                       "und Wikipedia (CC BY-SA 4.0). Die Daten bedeuten, was die jeweilige Quelle angibt, nicht unbedingt Bestellungsdaten.")}


def main() -> None:
    slug = sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 100000
    recent = int(sys.argv[sys.argv.index("--recent-days") + 1]) if "--recent-days" in sys.argv else None
    with connect() as conn:
        ids = None
        if slug:
            ids = [r["id"] for r in conn.execute("select id::text from companies where slug = any(%s)", (slug.split(","),)).fetchall()]
        print(f"  SEC Forms 3/4/5: {from_sec(conn, ids)} rows")
        if "--skip-reports" not in sys.argv:
            print(f"  annual reports: {from_reports(conn, ids, limit, recent)} rows")
        if "--skip-wikidata" not in sys.argv:
            print(f"  Wikidata: {from_wikidata(conn, ids, limit)} rows")


if __name__ == "__main__":
    main()
