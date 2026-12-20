"""The whole analysis of one company as one JSON-ready dictionary. Reads the database, writes nothing, calls no AI."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date, timedelta

from app.qualitative import events as E
from app.qualitative import overlay as O
from app.qualitative import retrieve as R
from app.qualitative import rules as G
from app.qualitative.topics import ASPECTS, BY_KEY, CHAPTERS, RULES

LANG = {"de": "Deutsch", "en": "Englisch"}
GAPS = {"business": "eine Beschreibung des Geschäfts", "earning": "Angaben, woher die Erlöse kommen", "strategy": "Aussagen zur Strategie", "market": "Aussagen zu Markt und Wettbewerb",
        "swot": "Aussagen zu Stärken und Schwächen", "management": "Angaben zu Vorstand und Aufsicht", "ownership": "Angaben zu Eigentümern", "risks": "ein Risikobericht als Text",
        "regulation": "Aussagen zu Regeln und Aufsicht", "esg": "Angaben zu Umwelt und Beschäftigten", "events": "Meldungen der letzten zwölf Monate", "outlook": "ein Ausblick", "catalysts": "angekündigte Schritte"}
FLAG = {"altman_distress": "Die Altman-Kennzahl liegt zwei Jahre in Folge im kritischen Bereich. Für Banken, Versicherer und junge Firmen sagt sie wenig.", "auditor_change_8k": "Der Abschlussprüfer wurde gewechselt.", "auditor_change": "Der Abschlussprüfer wurde gewechselt.",
        "amended_annual_report": "Ein Jahresbericht wurde nachträglich geändert.", "non_reliance_8k": "Das Unternehmen meldete, dass frühere Abschlüsse nicht mehr verlässlich sind.", "late_annual_report": "Ein Jahresbericht kam verspätet.",
        "annual_report_overdue": "Der Jahresbericht ist überfällig.", "beneish_m": "Die Beneish-Kennzahl ist auffällig. Sie ist ein Hinweis, kein Beweis.", "going_concern": "Der Bericht nennt Zweifel am Fortbestand.", "restated_values": "Frühere Zahlen wurden angepasst.", "qc_flags": "Zahlen im Bericht passen rechnerisch nicht zusammen."}
METRIC = {"revenue": "Umsatz", "revenue_growth": "Umsatzwachstum", "ebit": "EBIT", "ebit_margin": "EBIT-Marge", "ebitda": "EBITDA", "ebitda_margin": "EBITDA-Marge", "net_income": "Gewinn", "eps": "Gewinn je Aktie", "adjusted_eps": "bereinigter Gewinn je Aktie",
          "capex": "Investitionen", "free_cash_flow": "freier Mittelzufluss", "adjusted_ebitda": "bereinigtes EBITDA", "dividend_per_share": "Dividende je Aktie", "gross_margin": "Bruttomarge", "tax_rate": "Steuerquote", "roe": "Eigenkapitalrendite"}
BODY = {"management_board": "Vorstand", "executive": "Geschäftsleitung", "supervisory_board": "Aufsichtsrat", "board_of_directors": "Board"}
ROLE = {"Chief Executive Officer": "Vorsitz (CEO)", "Chief Financial Officer": "Finanzen (CFO)", "Chief Operating Officer": "Betrieb (COO)", "Chief Technology Officer": "Technik (CTO)", "Chairperson": "Vorsitz", "Board member": "Mitglied", "Director": "Mitglied",
        "Member of the management board": "Mitglied", "Member of the supervisory board": "Mitglied", "President": "President", "Chief Legal Officer": "Recht", "Chief Accounting Officer": "Rechnungswesen"}
NOT_PERSON = re.compile(r"\b(?:AG|SE|GmbH|KGaA|Aktiengesellschaft|Inc|Corp|Ltd|LLC|LP|L\.P|Trust|Fund|Capital|Partners|Holdings?|Management|Gesellschaft|Group|Stiftung|Bank|plc|Company|Beteiligung\w*|Board|Committee|Vorstand|Aufsichtsrat|Group)\b|\d|[:;@/]", re.I)
DRIVER_WORDS = {"growth": "das Wachstum", "margin": "die Marge"}


def de(x: float, n: int = 1) -> str:
    return f"{x:,.{n}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


class Doc:
    def __init__(self) -> None:
        self.ev: list[dict] = []

    def add(self, kind: str, text: str, source: dict, **kw) -> str:
        i = f"E{len(self.ev) + 1}"
        self.ev.append({"id": i, "kind": kind, "text": " ".join(text.split()), "source": source, **kw})
        return i


def _fsource(d: dict, page: int | None = None) -> dict:
    return {"type": "filing", "filing_id": d["id"], "title": d["title"], "fiscal_year": d.get("fiscal_year"), "date": str(d["released"]) if d.get("released") else None, "page": page, "url": d.get("url")}


def _who(name: str) -> tuple[str, str]:
    w = [x for x in re.sub(r"\(.*?\)|\b(?:Dr|Prof|Jr|Sr|III|II)\b\.?", "", name).replace(",", " ").split() if len(x.strip(".")) > 1]
    return (w[-1].lower(), w[0][:3].lower()) if w else ("", "")


def people(conn, cid: str, D: Doc) -> list[str]:
    from app.people import people_of
    ids = []
    for g in people_of(conn, cid)["groups"]:
        if g["body"] not in BODY:
            continue
        names = []
        for p in g["people"]:
            kinds = {s["kind"] for s in p["sources"]}
            # a name read from a report by rule has to look like a person; a second source would be better
            if NOT_PERSON.search(p["name"]) or not 2 <= len(p["name"].replace("Dr.", "").replace("Prof.", "").split()) <= 5:
                continue
            if kinds == {"annual_report"} and min(s.get("confidence") or 0 for s in p["sources"]) < 0.6:
                continue
            role = next((ROLE[r] for r in p["roles"] if r in ROLE), None)
            names.append((role not in (None, "Mitglied"), p["name"] + (f" ({role})" if role and role != "Mitglied" else ""), kinds))
        names.sort(key=lambda x: (not x[0], -len(x[1])))
        seen: set[tuple[str, str]] = set()      # "Tim Cook" and "Timothy D Cook" are one person
        names = [x for x in names if not ((k := _who(x[1])) in seen or seen.add(k))]
        if names:
            kinds = set().union(*(k for *_, k in names))
            src = ", ".join(t for k, t in (("annual_report", "Jahresbericht (automatisch gelesen)"), ("sec_form345", "Meldungen an die US-Börsenaufsicht"), ("wikidata", "Wikidata")) if k in kinds)
            more = f" und {len(names) - 12} weitere" if len(names) > 12 else ""
            ids.append(D.add("fact", f"{BODY[g['body']]}: " + "; ".join(n for _, n, _ in names[:12]) + more + ".", {"type": "table", "title": f"Personen in Open Company Facts aus: {src}"}, lang="de"))
    return ids


def ownership(conn, cid: str, D: Doc, on: date) -> list[str]:
    ids = []
    rows = conn.execute("""select distinct on (holder_name) holder_name, threshold_date as d, coalesce(total_pct, voting_rights_pct)::float as p, source_url as url, regulator from major_holdings
                           where company_id = %s and threshold_date <= %s and threshold_date > %s and holder_name is not null and coalesce(total_pct, voting_rights_pct) is not null
                           order by holder_name, threshold_date desc""", (cid, on, on - timedelta(days=3 * 365))).fetchall()
    rows = sorted((r for r in rows if r["p"] >= 3), key=lambda r: -r["p"])[:6]
    for r in rows:
        ids.append(D.add("fact", f"{r['holder_name']}: zuletzt {de(r['p'], 2)} % der Stimmrechte gemeldet (Stichtag {r['d']:%d.%m.%Y}). Ob der Anteil heute noch gilt, ist nicht bekannt.",
                         {"type": "table", "title": f"Stimmrechtsmeldung ({r['regulator']})", "url": r["url"], "date": str(r["d"])}, lang="de"))
    h = conn.execute("select period_end, holders from holdings_13f_summary where company_id = %s and period_end <= %s order by period_end desc limit 1", (cid, on)).fetchone()
    if h and (on - h["period_end"]).days < 300:
        t = conn.execute("""select h.issuer_name, m.name, sum(h.shares)::float as s from holdings_13f h join managers_13f m on m.cik = h.manager_cik where h.company_id = %s and h.period_end = %s
                            and h.put_call is null and h.match_confidence >= 0.9 group by 1, 2 order by 3 desc limit 5""", (cid, h["period_end"])).fetchall()
        if t:
            ids.append(D.add("fact", f"Größte gemeldete US-Verwalter zum {h['period_end']:%d.%m.%Y}: {'; '.join(x['name'].title() for x in t)}. Die Liste enthält nur Verwalter, die in den USA melden müssen.",
                             {"type": "table", "title": "SEC Form 13F", "date": str(h["period_end"])}, lang="de"))
    ins = conn.execute("""select count(*) filter (where transaction_code = 'P') as buys, count(*) filter (where transaction_code = 'S') as sells, count(distinct person_name) as n, max(transaction_date) as d
                          from insider_transactions where company_id = %s and regulator = 'SEC' and transaction_date > %s and transaction_date <= %s and transaction_code in ('P', 'S') and not is_derivative""", (cid, on - timedelta(days=365), on)).fetchone()
    if ins and ins["n"]:
        ids.append(D.add("fact", f"Führungskräfte meldeten in zwölf Monaten {ins['buys']} Käufe und {ins['sells']} Verkäufe am Markt ({ins['n']} Personen, letzter am {ins['d']:%d.%m.%Y}). Verkäufe folgen oft festen Plänen.",
                         {"type": "table", "title": "SEC Form 4", "date": str(ins["d"])}, lang="de"))
    return ids


def supply(conn, cid: str, D: Doc) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in conn.execute("""select s.relation, s.sentence, s.page, s.fiscal_year, f.id::text, f.title, f.released_at::date as released, f.source_url as url from supply_chain_edges s join filings f on f.id = s.filing_id
                             where s.company_id = %s order by s.fiscal_year desc, s.id limit 4""", (cid,)).fetchall():
        s = " ".join((r["sentence"] or "").split())
        if 40 < len(s) < 420:
            out.setdefault("buyers" if r["relation"] == "customer" else "suppliers", []).append(D.add("quote", s, _fsource(r, r["page"]), lang=R.T.language(s), aspect=r["relation"]))
    return out


def unbullet(s: str) -> str:
    """"> " bullets of a report's text, run into one line ("plant wie folgt: > Umsatz: … > EBITDA: …"), as ": " and "; "."""
    return re.sub(r"\s+>\s+(?=[A-ZÄÖÜ])", "; ", re.sub(r":\s*>\s+(?=[A-ZÄÖÜ])", ": ", s))


def guidance(conn, cid: str, D: Doc, on: date) -> tuple[list[str], list[str], list[dict]]:
    """(current targets, track record, current raw). Track record only where the checker could compare."""
    from app.guidance.evaluate import check
    rows = conn.execute("""select g.*, f.title as ftitle from guidance_statements g left join filings f on f.id = g.filing_id where g.company_id = %s and g.published_at::date <= %s and g.confidence >= 0.8
                           and coalesce(g.scope, 'group') = 'group' and g.fiscal_period = 'FY' order by g.published_at desc limit 120""", (cid, on)).fetchall()
    done = conn.execute("select max(fiscal_year) as y from filings f join filing_types t on t.id = f.filing_type_id where f.company_id = %s and t.code = 'AR' and f.released_at::date <= %s and f.withdrawn_at is null", (cid, on)).fetchone()["y"]
    floor = max(on.year - 1, (done or 0) + 1)       # a year already reported is no outlook
    cur, past, raw, seen = [], [], [], set()
    tally = {"met": 0, "beat": 0, "missed": 0, "above": 0, "below": 0}
    for g in rows:
        s = " ".join((g["sentence"] or "").split())
        s = unbullet(s)
        src = {"type": "filing", "filing_id": str(g["filing_id"]) if g["filing_id"] else None, "title": g["ftitle"] or "Meldung des Unternehmens", "date": str(g["published_at"].date()), "page": g["page"], "url": g["source_url"], "fiscal_year": g["fiscal_year"]}
        if not g["fiscal_year"] or g["metric"] not in METRIC or not s[:1].isupper():       # a cut-off sentence cannot be quoted
            continue
        k = (g["metric"], g["fiscal_year"])
        if k in seen:
            continue
        try:
            c = check(conn, dict(g))
        except Exception:  # noqa: BLE001 - one odd row must not stop the report
            conn.rollback()
            continue
        if c["status"] in ("within", "above", "below"):
            seen.add(k)
            tally[c["label"]] = tally.get(c["label"], 0) + 1
            if len(past) < 5:
                word = {"met": "eingehalten", "beat": "übertroffen", "missed": "verfehlt", "above": "darüber", "below": "darunter"}[c["label"]]
                pct = g["unit"] in ("%", "pp")
                past.append(D.add("fact", f"Geschäftsjahr {g['fiscal_year']}, {METRIC[g['metric']]}: Ziel vom {g['published_at']:%d.%m.%Y} wurde {word}. Erreicht: {de(c['actual'], 1) + ' %' if pct else de(c['actual'] / 1e6, 0) + ' Mio. ' + (g['currency'] or '') if abs(c['actual']) > 1e6 else de(c['actual'], 2)}. Ziel im Wortlaut: „{s[:260]}“",
                                  src, lang="de", derived=True))
        elif c["status"] == "pending" and g["fiscal_year"] >= floor and g["kind"] in ("range", "point") and 30 < len(s) < 420 and len(cur) < 4:
            seen.add(k)
            if any(R.similar(s, D.ev[int(i[1:]) - 1]["text"]) for i in cur):
                continue
            cur.append(D.add("quote", s, src, lang=R.T.language(s), claim=True, aspect="guidance"))
            raw.append({"metric": g["metric"], "fiscal_year": g["fiscal_year"], "low": float(g["low"]) if g["low"] is not None else None, "high": float(g["high"]) if g["high"] is not None else None, "unit": g["unit"], "currency": g["currency"], "id": cur[-1]})
    n = sum(tally.values())
    if n:
        ok = tally["met"] + tally["beat"] + tally["above"]
        past.insert(0, D.add("fact", f"Von {n} prüfbaren Zielen wurden {ok} erreicht oder übertroffen, {n - ok} nicht. Prüfbar sind nur Ziele für ganze Jahre und unbereinigte Größen.", {"type": "table", "title": "Abgleich von Prognose und gemeldeten Zahlen, Open Company Facts"}, lang="de"))
    return cur, past, raw


def esg(conn, cid: str, D: Doc) -> list[str]:
    from app.report_pdf.data import esg as rows
    ids = []
    for r in rows(conn, cid)[:6]:
        v, u = float(r["value"]), r["unit"] or ""
        ids.append(D.add("fact", f"{r['label']} {r['fiscal_year']}: {de(v, 0) if abs(v) >= 100 else de(v, 1)} {u}".strip() + ".", {"type": "filing", "filing_id": r["filing_id"], "title": r["title"] or "Bericht", "page": r["page"], "fiscal_year": r["fiscal_year"]}, lang="de"))
    return ids


def build(conn, key: str, on: date | None = None, use_vectors: bool = True) -> dict:
    on = on or date.today()
    c = conn.execute("select id::text, slug, name, country_code, oics_code, description from companies where slug = %s or id::text = %s", (key, key)).fetchone()
    if not c:
        raise LookupError(f"no company '{key}'")
    cid, D = c["id"], Doc()
    docs, got, sents = R.passages(conn, cid, c["name"], on, use_vectors)
    by: dict[str, dict[str, list[str]]] = {k: {} for k, _ in CHAPTERS}
    for k, hits in got.items():
        a = BY_KEY[k]
        for d, s, x in hits:
            by[a.chapter].setdefault(k, []).append(D.add("quote", s.text, _fsource(d, s.page), lang=s.lang, aspect=k, claim=a.claim, score=round(x, 1), issuer=True))
    for k, ids in supply(conn, cid, D).items():
        have = {D.ev[int(i[1:]) - 1]["text"] for i in by["market"].get(k, [])}
        by["market"].setdefault(k, []).extend(i for i in ids if D.ev[int(i[1:]) - 1]["text"] not in have)
    p = people(conn, cid, D)
    if p:
        by["management"] = {"people": p, **by["management"]}
    o = ownership(conn, cid, D, on)
    if o:
        by["ownership"] = {"reported": o, **by["ownership"]}
    cur, past, raw = guidance(conn, cid, D, on)
    if cur:
        by["outlook"] = {"guidance": cur, **by["outlook"]}
    if past:
        by["outlook"]["record"] = past
    e = esg(conn, cid, D)
    if e:
        by["esg"] = {"figures": e, **by["esg"]}
    flags = []
    for f in conn.execute("select flag, fiscal_year, severity, rule from red_flags where company_id = %s order by fiscal_year desc nulls last limit 12", (cid,)).fetchall():
        if f["flag"] in FLAG and (f["fiscal_year"] or on.year) >= on.year - 2 and not any(D.ev[int(i[1:]) - 1].get("flag") == f["flag"] for i in flags):
            flags.append(D.add("fact", FLAG[f["flag"]] + (f" (Jahr {f['fiscal_year']})" if f["fiscal_year"] else ""), {"type": "table", "title": "Warnzeichen, Open Company Facts (feste Regeln)"}, lang="de", flag=f["flag"], regel=f["rule"]))
    if flags:
        by["swot"]["flags"] = flags
    # opportunities and threats point at what the risk chapter already quotes
    opp, thr = by["risks"].get("opportunities", [])[:2], [i for k in ("risk_market", "risk_operations", "risk_financial", "risk_legal") for i in by["risks"].get(k, [])[:1]]
    if opp:
        by["swot"]["opportunity"] = opp
    if thr:
        by["swot"]["threat"] = thr
    reg = E.register(conn, cid, c["name"], on)
    top = E.top(reg)
    for x in top:
        x["evidence"] = D.add("event", x["title"], {"type": "news" if x["origin"] == "news" else "filing", "title": x["source"], "url": x["url"], "date": str(x["date"]), "filing_id": x.get("filing_id"), "page": x.get("page")},
                              lang=x["lang"], event_type=x["type_name"], match=x["match"], issuer=x["match"] == "sicher")
        by["events"].setdefault(x["type"], []).append(x["evidence"])
    rules = G.match(conn, c, sents, on)
    for r in rules:
        q = r["evidence"]
        r["own_id"] = D.add("quote", q["text"], {"type": "filing", "filing_id": q["filing_id"], "title": q["title"], "fiscal_year": q["fiscal_year"], "page": q["page"], "url": q["url"]}, lang=q["lang"], aspect="rule", issuer=True)
        for it in r["items"]:
            it["evidence"] = D.add("rule", f"{it['title']} ({it['stage']}" + (f", wirksam ab {it['effective']}" if it["effective"] else "") + ")", {"type": "regulation", "title": it["source"], "url": it["url"], "date": str(it["date"])}, lang=None)
    effects = O.transmission(top, rules)
    cal = conn.execute("select report_kind, expected_date as d, method from reporting_calendar where company_id = %s and expected_date between %s and %s order by expected_date limit 3", (cid, on, on + timedelta(days=240))).fetchall()
    if cal:
        kind = {"annual": "Jahresbericht", "interim": "Halbjahresbericht", "quarterly": "Quartalsbericht"}
        by["catalysts"]["dates"] = [D.add("fact", f"{kind.get(x['report_kind'], 'Bericht')}: erwartet um den {x['d']:%d.%m.%Y}. Der Termin ist aus früheren Veröffentlichungen geschätzt, nicht angekündigt.", {"type": "table", "title": "Berichtskalender, Open Company Facts"}, lang="de") for x in cal]
    cond = conditions(raw, by, D)
    if cond:
        by["catalysts"]["conditions"] = cond
    ch = [chapter(k, t, by[k], D, docs, reg, on) for k, t in CHAPTERS if k != "questions"]
    ch.append({"key": "questions", "title": "Offene Fragen", "blocks": [{"key": "open", "label": "Was vor einem Urteil zu klären ist", "items": [], "texts": questions(ch, by, D, docs, reg, rules, on)}], "gaps": [], "evidence": 0})
    out = {"rules": RULES, "company": {k: c[k] for k in ("id", "slug", "name", "country_code", "oics_code")}, "as_of": on.isoformat(), "documents": [{"id": d["id"], "code": d["code"], "title": d["title"], "fiscal_year": d["fiscal_year"], "released": str(d["released"]) if d["released"] else None,
           "url": d["url"], "sentences": d.get("sentences")} for d in docs], "chapters": ch, "evidence": D.ev, "checks": checks(docs, D, reg, past, on),
           "events": [{k: (str(v) if isinstance(v, date) else v) for k, v in x.items()} for x in top], "events_total": len(reg["events"]), "news_seen": reg["news_seen"], "news_unclassified": reg["unclassified"],
           "newest_news": str(reg["newest_news"]) if reg["newest_news"] else None, "rules_matched": [{**r, "items": [{**i, "date": str(i["date"])} for i in r["items"]]} for r in rules],
           "effects": [{**x, "date": str(x["date"])} for x in effects], "regulation_stock": {k: str(v) if isinstance(v, date) else v for k, v in G.coverage(conn, on).items()}}
    out["coverage"] = {x["key"]: x["evidence"] for x in ch}
    out["hash"] = evidence_hash(out)
    return out


def conditions(raw: list[dict], by: dict, D: Doc) -> list[str]:
    """What would have to be true: from the company's own stated targets. Nothing is forecast here."""
    ids = []
    for g in raw[:3]:
        if g["low"] is None and g["high"] is None:
            continue
        pct = g["unit"] in ("%", "pp")
        f = lambda x: f"{de(x, 1)} %" if pct else (f"{de(x / 1e6, 0)} Mio. {g['currency'] or ''}" if abs(x) >= 1e6 else f"{de(x, 2)} {g['currency'] or ''}")  # noqa: E731, B023
        goal = f"mindestens {f(g['low'])}" if g["low"] is not None else f"höchstens {f(g['high'])}"
        ids.append(D.add("fact", f"Damit das Ziel des Unternehmens stimmt, muss im Geschäftsjahr {g['fiscal_year']} gelten: {METRIC[g['metric']]} {goal}.", D.ev[int(g["id"][1:]) - 1]["source"], lang="de", derived=True, based_on=[g["id"]]))
    return ids


EXTRA = {"people": "Personen", "reported": "Gemeldete Eigentümer und Geschäfte", "guidance": "Ziele des Unternehmens", "record": "Hat das Unternehmen frühere Ziele erreicht?", "figures": "Gemeldete Kennzahlen", "flags": "Warnzeichen aus festen Regeln",
         "opportunity": "Chancen (aus dem Bericht)", "threat": "Risiken (aus dem Bericht)", "dates": "Nächste Termine", "conditions": "Was dafür eintreten muss"}

# ── English for the English report. The stored document stays German; these are chosen when it is rendered, by key or by the fixed wording.
EXTRA_EN = {"people": "People", "reported": "Reported owners and trades", "guidance": "Targets of the company", "record": "Did the company meet earlier targets?", "figures": "Reported figures",
            "flags": "Warning signs from fixed rules", "opportunity": "Opportunities (from the report)", "threat": "Risks (from the report)", "dates": "Next dates",
            "conditions": "What has to happen for it", "open": "What to clarify before a judgement"}
GAPS_EN = {"business": "a description of the business", "earning": "information on where revenue comes from", "strategy": "statements on strategy", "market": "statements on market and competition",
           "swot": "statements on strengths and weaknesses", "management": "information on management and supervision", "ownership": "information on owners", "risks": "a risk report as text",
           "regulation": "statements on rules and supervision", "esg": "information on environment and employees", "events": "news of the last twelve months", "outlook": "an outlook",
           "catalysts": "announced steps"}
FIXED_EN = {
    "Im gespeicherten Berichtstext fehlen die Ziffern (Lesefehler). Er wird deshalb nicht verwendet.": "The stored report text lacks its digits (a reading error). It is therefore not used.",
    "Zu diesem Unternehmen ist kein Berichtstext aus den letzten zwei Jahren gespeichert.": "No report text from the last two years is stored for this company.",
    "Ein Bericht ist gespeichert, aber die Auswahl fand darin keine Sätze. Sie liest nur Deutsch und Englisch.": "A report is stored, but the selection found no sentences in it. It reads only German and English.",
    "Keine einordenbare Meldung in den letzten 180 Tagen gespeichert.": "No classifiable news stored for the last 180 days.",
    "Keine einordenbare Meldung in den letzten 180 Tagen gespeichert. Für dieses Unternehmen werden keine Nachrichten gesammelt oder es gab keine.":
        "No classifiable news stored for the last 180 days. No news is collected for this company, or there was none.",
    # checks
    "Die Zitate stammen vom Unternehmen selbst. Eine unabhängige Quelle bestätigt sie hier nicht.": "The quotes come from the company itself. No independent source confirms them here.",
    "Keine einordenbare Meldung in zwölf Monaten.": "No classifiable news in twelve months.",
    "Frühere Ziele sind mit den gemeldeten Zahlen verglichen.": "Earlier targets are compared with the reported figures.",
    "Frühere Ziele ließen sich nicht mit Zahlen vergleichen.": "Earlier targets could not be compared with figures.",
    # open questions
    "Wie verdient das Unternehmen sein Geld? Dazu ist kein Berichtstext gespeichert.": "How does the company make its money? No report text is stored on this.",
    "Wie groß ist der Marktanteil, und wer sagt das außer dem Unternehmen?": "How large is the market share, and who says so apart from the company?",
    "Wie stark hängt der Umsatz an wenigen Kunden?": "How much does revenue depend on a few customers?",
    "Gibt es Lieferanten, die sich nicht ersetzen lassen?": "Are there suppliers that cannot be replaced?",
    "Was hält neue Wettbewerber ab?": "What keeps new competitors out?",
    "Welche neue Technik könnte die Produkte ersetzen?": "Which new technology could replace the products?",
    "Stützen Zahlen von Wettbewerbern, was das Unternehmen über seine Stärke sagt?": "Do competitors' figures support what the company says about its strength?",
    "Welche Kosten schwanken am stärksten, und kann das Unternehmen sie weitergeben?": "Which costs vary most, and can the company pass them on?",
    "Warum wurde der Abschlussprüfer gewechselt oder ein Abschluss zurückgezogen?": "Why was the auditor changed or a financial statement withdrawn?",
    "Welche Ziele nennt das Unternehmen für das laufende Jahr?": "Which targets does the company state for the current year?",
    "Hat das Unternehmen frühere Ziele erreicht?": "Did the company meet earlier targets?",
    "Wer führt das Unternehmen, und wer beaufsichtigt es?": "Who runs the company, and who supervises it?",
    "Wem gehört das Unternehmen?": "Who owns the company?",
    "Was ist in den letzten zwölf Monaten geschehen? Es ist keine Meldung gespeichert.": "What happened in the last twelve months? No news is stored.",
}
SOURCE_EN = {"Warnzeichen, Open Company Facts (feste Regeln)": "Warning signs, Open Company Facts (fixed rules)", "Berichtskalender, Open Company Facts": "Reporting calendar, Open Company Facts",
             "Abgleich von Prognose und gemeldeten Zahlen, Open Company Facts": "Guidance compared with reported figures, Open Company Facts", "Meldung des Unternehmens": "Release of the company",
             "Bericht": "Report"}


def text_en(key: str, text: str, rule_names: dict[str, str] | None = None, day=None) -> str:
    """A gap, check or open question of the stored document in English; a text this module did not write is returned as it is.
    key: the chapter key of a gap, or the check key; rule_names: German rule name -> English; day: formats a date dd.mm.yyyy."""
    if text in FIXED_EN:
        return FIXED_EN[text]
    if text.startswith("In den gespeicherten Quellen fand sich "):
        return f"Not found in the stored sources: {GAPS_EN[key]}." if key in GAPS_EN else "Nothing on this was found in the stored sources."
    if text.startswith("Nicht gefunden: ") and text.endswith("."):
        from app.qualitative.topics import ASPECTS, LABELS_EN
        by_label = {a.label: LABELS_EN.get(a.key, a.label) for a in ASPECTS}
        return "Not found: " + "; ".join(by_label.get(x, x) for x in text[16:-1].split("; ")) + "."
    if m := re.fullmatch(r"Der Jahresbericht (\S+) ist (?:(unter einen Monat alt)|(einen Monat alt)|(\d+) Monate alt|(ohne Datum gespeichert))\.", text):
        age = "less than a month old" if m.group(2) else "one month old" if m.group(3) else f"{m.group(4)} months old" if m.group(4) else "stored without a date"
        return f"The annual report {m.group(1)} is {age}."
    if m := re.fullmatch(r"(\d+) wörtliche Zitate, davon (\d+) auf Englisch\. Zitate stehen in der Sprache der Quelle\.", text):
        return f"{m.group(1)} verbatim quotes, {m.group(2)} of them in English. Quotes are given in the language of the source."
    if m := re.fullmatch(r"Letzte einordenbare Meldung: (\d\d\.\d\d\.\d{4})\.", text):
        return f"Latest classifiable news: {day(m.group(1)) if day else m.group(1)}."
    if m := re.fullmatch(r"Was kostet oder bringt die Regel „(.*)“ konkret\? Der Bericht nennt dazu hier keinen Betrag\.", text):
        return f"What exactly does the rule “{(rule_names or {}).get(m.group(1), m.group(1))}” cost or bring? The report states no amount for it here."
    return text



def chapter(key: str, title: str, parts: dict, D: Doc, docs: list[dict], reg: dict, on: date) -> dict:
    blocks = []
    order = list(EXTRA) if key in ("swot",) else []
    for k, ids in sorted(parts.items(), key=lambda x: order.index(x[0]) if x[0] in order else -1):
        label = EXTRA.get(k) or E.NAMES.get(k) or (BY_KEY[k].label if k in BY_KEY else k)
        if ids:
            blocks.append({"key": k, "label": label, "items": ids})
    asked = [a for a in ASPECTS if a.chapter == key]
    missing = [a.label for a in asked if a.key not in parts]
    gaps = []
    if any(d.get("broken") for d in docs) and asked and not blocks:
        gaps.append("Im gespeicherten Berichtstext fehlen die Ziffern (Lesefehler). Er wird deshalb nicht verwendet.")
    elif not docs and key not in ("management", "ownership", "events"):
        gaps.append("Zu diesem Unternehmen ist kein Berichtstext aus den letzten zwei Jahren gespeichert.")
    elif asked and docs and not any(e["kind"] == "quote" and e.get("aspect") in BY_KEY for e in D.ev):
        gaps.append("Ein Bericht ist gespeichert, aber die Auswahl fand darin keine Sätze. Sie liest nur Deutsch und Englisch.")
    elif not blocks:
        gaps.append(f"In den gespeicherten Quellen fand sich {GAPS.get(key, 'nichts dazu')}" + (" nicht." if key in GAPS else "."))
    elif missing:
        gaps.append("Nicht gefunden: " + "; ".join(missing) + ".")
    if key == "events" and not blocks:
        gaps = ["Keine einordenbare Meldung in den letzten 180 Tagen gespeichert." + ("" if reg["news_seen"] else " Für dieses Unternehmen werden keine Nachrichten gesammelt oder es gab keine.")]
    return {"key": key, "title": title, "blocks": blocks, "gaps": gaps, "evidence": sum(len(b["items"]) for b in blocks)}


def checks(docs: list[dict], D: Doc, reg: dict, past: list[str], on: date) -> list[dict]:
    out = []
    ar = next((d for d in docs if d["code"] == "AR"), None)
    if ar:
        age = (on - ar["released"]).days if ar["released"] else None
        out.append({"key": "age", "ok": age is not None and age < 430, "text": f"Der Jahresbericht {ar['fiscal_year']} ist " + (("unter einen Monat alt." if age < 30 else "einen Monat alt." if age < 60 else f"{age // 30} Monate alt.") if age is not None else "ohne Datum gespeichert.")})
    quotes = [e for e in D.ev if e["kind"] == "quote"]
    if quotes:
        en = sum(e.get("lang") == "en" for e in quotes)
        out.append({"key": "language", "ok": True, "text": f"{len(quotes)} wörtliche Zitate, davon {en} auf Englisch. Zitate stehen in der Sprache der Quelle."})
        out.append({"key": "source", "ok": False, "text": "Die Zitate stammen vom Unternehmen selbst. Eine unabhängige Quelle bestätigt sie hier nicht."})
    out.append({"key": "news", "ok": bool(reg["newest"]) and (on - reg["newest"]).days < 120, "text": f"Letzte einordenbare Meldung: {reg['newest']:%d.%m.%Y}." if reg["newest"] else "Keine einordenbare Meldung in zwölf Monaten."})
    out.append({"key": "guidance", "ok": bool(past), "text": "Frühere Ziele sind mit den gemeldeten Zahlen verglichen." if past else "Frühere Ziele ließen sich nicht mit Zahlen vergleichen."})
    return out


def questions(ch: list[dict], by: dict, D: Doc, docs: list[dict], reg: dict, rules: list[dict], on: date) -> list[str]:
    q = []
    m = by["market"]
    if not docs:
        q.append("Wie verdient das Unternehmen sein Geld? Dazu ist kein Berichtstext gespeichert.")
    else:
        for k, t in (("position", "Wie groß ist der Marktanteil, und wer sagt das außer dem Unternehmen?"), ("buyers", "Wie stark hängt der Umsatz an wenigen Kunden?"), ("suppliers", "Gibt es Lieferanten, die sich nicht ersetzen lassen?"),
                     ("barriers", "Was hält neue Wettbewerber ab?"), ("substitutes", "Welche neue Technik könnte die Produkte ersetzen?")):
            if k not in m:
                q.append(t)
        if m.get("position") or by["swot"].get("strength"):
            q.append("Stützen Zahlen von Wettbewerbern, was das Unternehmen über seine Stärke sagt?")
        if "costs" not in by["earning"]:
            q.append("Welche Kosten schwanken am stärksten, und kann das Unternehmen sie weitergeben?")
    if any(D.ev[int(i[1:]) - 1].get("flag") in ("auditor_change", "auditor_change_8k", "non_reliance_8k") for i in by["swot"].get("flags", [])):
        q.append("Warum wurde der Abschlussprüfer gewechselt oder ein Abschluss zurückgezogen?")
    if "guidance" not in by["outlook"] and "outlook" not in by["outlook"]:
        q.append("Welche Ziele nennt das Unternehmen für das laufende Jahr?")
    if "record" not in by["outlook"]:
        q.append("Hat das Unternehmen frühere Ziele erreicht?")
    if not by["management"]:
        q.append("Wer führt das Unternehmen, und wer beaufsichtigt es?")
    if not by["ownership"]:
        q.append("Wem gehört das Unternehmen?")
    if not reg["events"]:
        q.append("Was ist in den letzten zwölf Monaten geschehen? Es ist keine Meldung gespeichert.")
    for r in rules[:2]:
        q.append(f"Was kostet oder bringt die Regel „{r['name']}“ konkret? Der Bericht nennt dazu hier keinen Betrag.")
    return q[:10]


def evidence_hash(doc: dict) -> str:
    """Same evidence, same rules: same hash. The day of the run is not part of it."""
    ev = [{k: e.get(k) for k in ("kind", "text", "aspect", "claim", "flag")} | {"s": {k: e["source"].get(k) for k in ("filing_id", "page", "url", "date")}} for e in doc["evidence"]]
    blob = json.dumps({"rules": doc["rules"], "ev": ev, "ch": [[c["key"], c["blocks"], c["gaps"]] for c in doc["chapters"]], "fx": doc["effects"], "r": doc["rules_matched"]}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:32]
