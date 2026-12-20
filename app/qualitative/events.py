"""Event register of a company: filings, issuer news, guidance and voting-rights notices, deduplicated. Stored data only."""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import urlparse

DAYS = 365
MIN_MATCH = 0.85            # news found by a search service below this is left out

# type -> (German name, title pattern). First match wins; a headline without a match is not shown as an event.
TYPES: list[tuple[str, str, re.Pattern]] = [(k, n, re.compile(p, re.I)) for k, n, p in (
    ("notice", "Termin oder Hinweis", r"\b(?:to (?:present|participate|speak|host|webcast|attend|announce|report|release)|will (?:host|report|present|release|announce)|invitation|einladung|conference call|webcast|save the date|schedules|sets date|date for|announces (?:date|timing)|fireside|investor conference|lädt ein|vorabbekanntmachung\w*|finanzkalender|financial calendar)\b"),
    ("capital", "Dividende, Rückkauf, Finanzierung", r"\b(?:dividend\w*|dividende|buyback|repurchase|aktienrückkauf|share offering|public offering|senior notes|notes offering|capital increase|kapitalerhöhung|convertible|bond|anleihe|credit facility|refinanc\w*|rating|stock split)\b"),
    ("guidance", "Prognose", r"\b(?:guidance|outlook|forecast|prognose|ausblick|profit warning|gewinnwarnung|prognoseanpassung|financial targets?|(?:raises|lowers|cuts|reaffirms|confirms|updates)\b[^.]{0,30}(?:targets?|outlook|forecast))\b|mittelfristziel"),
    ("results", "Zahlen", r"\b(?:results|earnings|quarterly|first[- ]quarter|second[- ]quarter|third[- ]quarter|fourth[- ]quarter|half[- ]year|Q[1-4]\b|quartal\w*|halbjahr\w*|geschäftszahlen|jahreszahlen|ergebnis\w*|umsatz\w*|résultats|risultati|resultados)\b(?![^.]{0,30}(?:trial|study|phase|studie))"),
    ("deal", "Kauf, Verkauf, Zusammenschluss", r"\b(?:acqui(?:re[sd]?|ring|sition)|merger|merge[sd]?|divest\w*|takeover|tender offer|to sell|completes sale|(?:completes?|agrees?|agreement)\b[^.]{0,40}\b(?:sale|purchase) of|stake in|spin[- ]?off|übernimmt|übernahme|erwirbt|verkauft|veräußer\w*|beteiligt sich|fusion|abspaltung|acquisition|cession|joint venture)\b|verkauf (?:der|des|von|einer)"),
    ("leadership", "Führung", r"\b(?:appoint\w*|names?|elects?|promotes?|succe(?:ed|ssor)\w*|steps? down|retir\w+|resign\w*)\b[^.]{0,80}\b(?:CEO|CFO|COO|CTO|chief|president|chair\w*|board|director|vice president)|\b(?:CEO|CFO|chief \w+ officer|president|chair\w*|board)\b[^.]{0,60}\b(?:appoint\w*|retir\w+|resign\w*|steps? down|transition)|vorstand\w*\b[^.]{0,40}(?:wechsel|bestellt|berufen|verlässt|neu)|aufsichtsrat\w*\b[^.]{0,40}(?:wechsel|neu|bestellt|gewählt)"),
    ("legal", "Recht und Aufsicht", r"\b(?:lawsuit|settle(?:s|ment|d)?|court|litigation|verdict|investigation|antitrust|fine[ds]?|penalty|recall\w*|rückruf|klage|urteil|vergleich|ermittlung\w*|kartell\w*|data breach|cyber ?attack|subpoena)\b"),
    ("approval", "Zulassung", r"\b(?:FDA|EMA|CE mark\w*|510\(k\)|approv(?:al|ed|es)|clearance|zulassung|genehmigung|phase (?:1|2|3|I{1,3})\b|breakthrough designation|topline)\b"),
    ("restructuring", "Umbau", r"\b(?:restructur\w*|layoffs?|job cuts?|workforce reduction|plant closure|stellenabbau|restrukturierung\w*|sparprogramm|kostenprogramm|efficiency program\w*|closes? (?:plant|site|factory)|werksschließung|insolven\w*|bankruptcy|chapter 11)\b"),
    ("invest", "Investition", r"\b(?:invest(?:s|ment of|ing)\b[^.]{0,60}(?:plant|facility|factory|capacity|million|billion|site|werk|mio|mrd)|new (?:plant|factory|manufacturing (?:site|facility))|expands? (?:\w+ ){0,4}(?:capacity|manufacturing|production|facility|plant)|breaks ground|groundbreaking|neues werk|neue fabrik|spatenstich|baut\b[^.]{0,30}aus)\b"),
    ("contract", "Auftrag", r"\b(?:awarded|wins?|secures?|receives?)\b[^.]{0,60}\b(?:contract|order|deal|award from|program)\b|\b(?:contract|order)\b[^.]{0,30}\b(?:awarded|worth|valued|from)\b|erhält\b[^.]{0,40}auftrag|großauftrag|auftrag\b[^.]{0,30}(?:über|von|aus)"),
    ("product", "Produkt", r"\b(?:launch(?:es|ed)?|introduces?|unveils?|markteinführung|stellt vor|commerciali[sz]ation|start of production|serienstart)\b"))]
NAMES = {k: n for k, n, _ in TYPES} | {"holding": "Stimmrechte", "filing": "Pflichtmeldung", "auditor": "Abschlussprüfer"}

ITEMS = {"1.01": ("deal", "Abschluss eines wesentlichen Vertrags"), "1.02": ("deal", "Ende eines wesentlichen Vertrags"), "1.03": ("restructuring", "Insolvenz oder Zwangsverwaltung"),
         "1.05": ("legal", "Wesentlicher Cybervorfall"), "2.01": ("deal", "Abschluss eines Kaufs oder Verkaufs"), "2.02": ("results", "Veröffentlichung von Zahlen"), "2.03": ("capital", "Neue wesentliche Finanzierung"),
         "2.04": ("capital", "Fälligstellung einer Verpflichtung"), "2.05": ("restructuring", "Kosten für Stilllegung oder Umbau"), "2.06": ("results", "Wesentliche Wertminderung"),
         "3.01": ("legal", "Hinweis zur Börsenzulassung"), "3.02": ("capital", "Ausgabe nicht registrierter Aktien"), "3.03": ("capital", "Änderung von Rechten der Wertpapierinhaber"),
         "4.01": ("auditor", "Wechsel des Abschlussprüfers"), "4.02": ("auditor", "Frühere Abschlüsse nicht mehr verlässlich"), "5.01": ("deal", "Wechsel der Kontrolle"),
         "5.02": ("leadership", "Wechsel in Vorstand oder Board"), "5.07": ("leadership", "Abstimmung der Aktionäre")}
# English for the English report, chosen when rendered; the stored register keeps the German texts
NAMES_EN = {"notice": "Date or notice", "capital": "Dividend, buyback, financing", "guidance": "Guidance", "results": "Results", "deal": "Purchase, sale, merger", "leadership": "Leadership",
            "legal": "Law and supervision", "approval": "Approval", "restructuring": "Restructuring", "invest": "Investment", "contract": "Order", "product": "Product",
            "holding": "Voting rights", "filing": "Mandatory filing", "auditor": "Auditor"}
ITEMS_EN = {"1.01": "Entry into a material agreement", "1.02": "Termination of a material agreement", "1.03": "Bankruptcy or receivership", "1.05": "Material cybersecurity incident",
            "2.01": "Completion of an acquisition or disposition", "2.02": "Results of operations", "2.03": "New material financing", "2.04": "Acceleration of an obligation",
            "2.05": "Costs of exit or restructuring", "2.06": "Material impairment", "3.01": "Notice about the stock listing", "3.02": "Sale of unregistered shares",
            "3.03": "Change in the rights of security holders", "4.01": "Change of auditor", "4.02": "Earlier financial statements no longer reliable", "5.01": "Change in control",
            "5.02": "Change in the board or management", "5.07": "Shareholder vote"}
MATCH_EN = {"sicher": "certain", "wahrscheinlich": "likely"}
WHY_EN = {"Meldung von der Internetseite des Unternehmens selbst": "news from the company's own website", "Meldung unter der Registernummer des Unternehmens": "filing under the company's register number",
          "Satz aus einer Meldung des Unternehmens": "sentence from a release of the company", "Meldung mit der Kennung des Unternehmens": "notice carrying the company's identifier"}
SOURCE_EN = {"Pflichtveröffentlichung": "Mandatory publication", "Bericht oder Zahlenmeldung des Unternehmens": "Report or results release of the company"}


def _is_sec(url: str | None) -> bool:
    """A filing served by SEC EDGAR: the host is sec.gov or one of its subdomains (not a URL that merely contains it)."""
    host = (urlparse(url or "").hostname or "").lower()
    return host == "sec.gov" or host.endswith(".sec.gov")


def why_en(text: str) -> str:
    """The reason of a match in English; an unknown text is returned as it is."""
    m = re.fullmatch(r"Nachrichtensuche, Trefferquote ([\d.]+)", text or "")
    return f"news search, match score {m.group(1)}" if m else WHY_EN.get(text, text)


def source_en(text: str) -> str:
    m = re.fullmatch(r"Stimmrechtsmeldung \((.*)\)", text or "")
    return f"Voting rights notification ({m.group(1)})" if m else SOURCE_EN.get(text, text)


def title_en(e: dict) -> str:
    """Titles this module wrote itself, in English. Headlines and sentences of the sources stay as they are."""
    t = e.get("title") or ""
    if e.get("origin") == "filing":
        if m := re.fullmatch(r"(.*) \(Pflichtmeldung (.*), Punkt ([\d.]+)\)", t):
            return f"{ITEMS_EN.get(m.group(3), m.group(1))} (mandatory filing {m.group(2)}, item {m.group(3)})"
        for de, en in (("Zwischenbericht: ", "Interim report: "), ("Zahlen: ", "Results: "), ("Geschäftsbericht: ", "Annual report: ")):
            if t.startswith(de):
                return en + t[len(de):]
    if e.get("origin") == "holding" and (m := re.fullmatch(r"(.*): ([\d,]+) % der Stimmrechte gemeldet", t)):
        return f"{m.group(1)}: {m.group(2).replace(',', '.')}% of voting rights notified"
    return t


RANK = ["4.02", "1.03", "5.01", "4.01", "2.01", "2.06", "2.05", "1.05", "2.04", "3.01", "1.01", "1.02", "5.02", "2.02", "2.03", "3.02", "3.03", "5.07"]

UP = re.compile(r"\b(?:raises?|raised|increases?|lifts?|upgrade[sd]?|beats?|record|strong|grows?|growth|erhöht|hebt|angehoben|steigert|rekord\w*|wächst|above)\b", re.I)
DOWN = re.compile(r"\b(?:lowers?|lowered|cuts?|reduces?|withdraws?|warns?|warning|miss(?:es|ed)?|declin\w+|falls?|weak\w*|senkt|gesenkt|kürzt|reduziert|warnung|rückgang|below|loss)\b", re.I)
AMOUNT = re.compile(r"(?:(?:EUR|USD|US\$|\$|€|£|GBP|CHF)\s?\d[\d.,]*\s?(?:billion|million|bn|mn|m|b|Mrd\.?|Mio\.?|Milliarden|Millionen)?|\d[\d.,]*\s?(?:billion|million|bn|mn|Mrd\.?|Mio\.?|Milliarden|Millionen)\s?(?:EUR|USD|€|\$|Euro|Dollar|euros|dollars)?|\d[\d.,]*\s?%)", re.I)


def classify(title: str) -> tuple[str, str] | None:
    for k, n, p in TYPES:
        if p.search(title):
            return k, n
    return None


def _norm(t: str) -> set[str]:
    return set(re.findall(r"[a-zäöü0-9]{4,}", t.lower()))


def dedupe(items: list[dict]) -> list[dict]:
    """The same event from several sources: same type within three days and alike titles, or a results filing beside the results news."""
    out: list[dict] = []
    for e in sorted(items, key=lambda x: (x["date"], x["rank"]), reverse=True):
        for o in out:
            if abs((o["date"] - e["date"]).days) > 3:
                continue
            a, b = _norm(o["title"]), _norm(e["title"])
            if a and b and len(a & b) / min(len(a), len(b)) > 0.6 or o["type"] == e["type"] and o["origin"] != e["origin"] and e["type"] in ("results", "leadership", "guidance") and abs((o["date"] - e["date"]).days) <= 1:
                o["also"].append({"title": e["title"], "url": e["url"], "source": e["source"]})
                break
        else:
            out.append({**e, "also": []})
    return out


def register(conn, cid: str, name: str, on: date) -> dict:
    """{events, unclassified, newest, checked}. Nothing dated after "on"."""
    since = on - timedelta(days=DAYS)
    ev: list[dict] = []
    news = conn.execute("""select title, url, source_key, source_name, published_at::date as d, language, match_confidence::float as mc, description from news_items
                           where company_id = %s and published_at::date between %s and %s order by published_at desc limit 400""", (cid, since, on)).fetchall()
    other = 0
    for n in news:
        own = n["source_key"] in ("issuer_press", "issuer_rss")
        if not own and (n["mc"] or 0) < MIN_MATCH:
            continue
        t = classify(n["title"])
        if not t or t[0] == "notice":
            other += 1
            continue
        ev.append({"date": n["d"], "type": t[0], "type_name": t[1], "title": " ".join(n["title"].split())[:240], "url": n["url"], "source": n["source_name"], "origin": "news", "rank": 1,
                   "lang": (n["language"] or "")[:2] or None, "match": "sicher" if own else "wahrscheinlich",
                   "match_why": "Meldung von der Internetseite des Unternehmens selbst" if own else f"Nachrichtensuche, Trefferquote {n['mc']:.2f}", "filing_id": None})
    for f in conn.execute("""select f.id::text, f.title, f.fiscal_year, f.source_url as url, f.released_at::date as d, t.code, f.source_form as form, m.items from filings f
                             join filing_types t on t.id = f.filing_type_id left join sec_filing_meta m on m.filing_id = f.id
                             where f.company_id = %s and f.withdrawn_at is null and t.code in ('CR', 'ER', 'IR', 'AR', 'MAJ') and f.released_at::date between %s and %s
                             order by f.released_at desc limit 300""", (cid, since, on)).fetchall():
        items = [i.strip() for i in (f["items"] or "").split(",")]
        best = next((i for i in RANK if i in items), None)
        base = {"date": f["d"], "url": f["url"], "source": "SEC EDGAR" if _is_sec(f["url"]) else "Pflichtveröffentlichung", "origin": "filing", "lang": None, "match": "sicher",
                "match_why": "Meldung unter der Registernummer des Unternehmens", "filing_id": f["id"]}
        if best:
            ev.append({**base, "type": ITEMS[best][0], "type_name": NAMES[ITEMS[best][0]], "title": f"{ITEMS[best][1]} (Pflichtmeldung {f['form']}, Punkt {best})", "rank": 2})
        elif f["code"] in ("ER", "IR"):
            ev.append({**base, "type": "results", "type_name": "Zahlen", "title": f"Zwischenbericht: {f['title']}"[:200] if f["code"] == "IR" else f"Zahlen: {f['title']}"[:200], "rank": 0})
        elif f["code"] == "AR" and (f["fiscal_year"] or 0) >= f["d"].year - 1:      # an old report stored late is no news
            ev.append({**base, "type": "results", "type_name": "Zahlen", "title": f"Geschäftsbericht: {f['title']}"[:200], "rank": 3})
        elif f["code"] == "CR" and not f["form"]:
            t = classify(f["title"])
            if t:
                ev.append({**base, "type": t[0], "type_name": t[1], "title": f["title"][:200], "rank": 2})
    for g in conn.execute("""select distinct on (published_at::date) published_at::date as d, sentence, source_url as url, filing_id::text as filing_id, page from guidance_statements
                             where company_id = %s and published_at::date between %s and %s and confidence >= 0.8 and coalesce(scope, 'group') = 'group' and kind in ('range', 'point')
                             order by published_at::date, confidence desc""", (cid, since, on)).fetchall():
        s = " ".join((g["sentence"] or "").split())
        if 30 < len(s) < 400:
            ev.append({"date": g["d"], "type": "guidance", "type_name": "Prognose", "title": s, "url": g["url"], "source": "Bericht oder Zahlenmeldung des Unternehmens", "origin": "guidance", "rank": 2, "lang": None,
                       "match": "sicher", "match_why": "Satz aus einer Meldung des Unternehmens", "filing_id": g["filing_id"], "page": g["page"]})
    for h in conn.execute("""select holder_name, threshold_date as d, voting_rights_pct::float as v, total_pct::float as t, source_url as url, regulator from major_holdings
                             where company_id = %s and threshold_date between %s and %s and holder_name is not null order by threshold_date desc limit 8""", (cid, since, on)).fetchall():
        p = h["t"] if h["t"] is not None else h["v"]
        if p is not None:
            ev.append({"date": h["d"], "type": "holding", "type_name": "Stimmrechte", "title": f"{h['holder_name']}: {f'{p:.2f}'.replace('.', ',')} % der Stimmrechte gemeldet", "url": h["url"], "source": f"Stimmrechtsmeldung ({h['regulator']})",
                       "origin": "holding", "rank": 2, "lang": "de", "match": "sicher", "match_why": "Meldung mit der Kennung des Unternehmens", "filing_id": None})
    ev = dedupe(ev)
    for i, e in enumerate(ev, 1):
        e["id"] = f"N{i}"
    # what matters first: rare and weighty types before results, inside a type the newest
    return {"events": ev, "unclassified": other, "news_seen": len(news), "newest": max([e["date"] for e in ev], default=None),
            "newest_news": news[0]["d"] if news else None, "since": since, "on": on}


WEIGHT = {"guidance": 0, "deal": 1, "restructuring": 1, "auditor": 1, "legal": 2, "approval": 2, "leadership": 3, "results": 3, "capital": 4, "invest": 3, "contract": 4, "holding": 5, "product": 6}


def top(reg: dict, n: int = 12, days: int = 180) -> list[dict]:
    """The weightiest recent events, at most three of a type."""
    recent = [e for e in reg["events"] if (reg["on"] - e["date"]).days <= days]
    cnt: dict[str, int] = {}
    out = []
    for e in sorted(recent, key=lambda e: (WEIGHT.get(e["type"], 7) + (reg["on"] - e["date"]).days / 60, e["id"])):
        if cnt.get(e["type"], 0) < 3:
            cnt[e["type"]] = cnt.get(e["type"], 0) + 1
            out.append(e)
    return sorted(out[:n], key=lambda e: e["date"], reverse=True)
