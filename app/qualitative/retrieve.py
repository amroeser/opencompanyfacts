"""Which stored documents count, and the best sentences per question. Deterministic; the embedding only re-ranks."""
from __future__ import annotations

import re
from dataclasses import replace
from datetime import date

import numpy as np

from app.qualitative import text as T
from app.qualitative.topics import ASPECTS, NO_FIN, Aspect

MAX_AGE_YEARS = 2          # a report about a year before (this year - 2) is not used for passages
MIN_SCORE, MIN_GOV = 4.0, 3.2
_QUERIES: dict[str, np.ndarray] | None = None
LEGAL = re.compile(r"\b(?:ag|se|kgaa|co|inc|corp|corporation|plc|ltd|limited|nv|n v|sa|s a|holding|holdings|group|company|aktiengesellschaft|gmbh|the|de|cv|spa|asa|oyj|ab|llc|lp)\b\.?", re.I)


def documents(conn, cid: str, today: date) -> list[dict]:
    """Newest annual report with text (the longest of its year: a consolidated report beats a single-entity one) and the newest
    sustainability, governance and meeting papers. Older than MAX_AGE_YEARS: left out."""
    rows = conn.execute("""select f.id::text, t.code, f.title, f.fiscal_year, f.released_at::date as released, f.period_end, f.source_url as url, f.source_form as form,
                                  f.language_code as lang, x.char_count from filings f join filing_types t on t.id = f.filing_type_id
                           join filing_texts x on x.filing_id = f.id and x.is_current
                           where f.company_id = %s and f.withdrawn_at is null and t.code in ('AR', 'SR', 'CGS', 'AGM-INV')
                             and f.fiscal_year >= %s and x.char_count > 4000 order by f.fiscal_year desc, x.char_count desc""", (cid, today.year - MAX_AGE_YEARS)).fetchall()
    best: dict[str, dict] = {}
    rest: list[dict] = []
    for r in rows:
        if r["released"] and r["released"] > today:
            continue
        if r["code"] == "AR" and (r["form"] or "").endswith("/A") and "AR" not in best and any(x["code"] == "AR" and not (x["form"] or "").endswith("/A") for x in rows):
            continue        # an amendment usually holds one part only
        if r["code"] in best:
            rest.append(dict(r))
        best.setdefault(r["code"], dict(r))
    ar = best.get("AR")
    tried = 0
    while ar and interim(conn, ar["id"]) and tried < 3:       # an interim report stored as an annual one
        ar = next((x for x in rest if x["code"] == "AR"), None)
        rest = [x for x in rest if x is not ar]
        tried += 1
    if ar:
        best["AR"] = ar
    else:
        best.pop("AR", None)
    return [d for k, d in best.items() if k == "AR" or not ar or d["fiscal_year"] >= ar["fiscal_year"] - 1]


INTERIM = re.compile(r"first (?:nine|six|three) months|\b[369]M 20\d\d|(?:nine|six|three) months (?:of|ended)|half[- ]year (?:report|financial)|interim (?:report|financial)|Halbjahresfinanzbericht|Zwischenbericht|Quartalsmitteilung", re.I)


def interim(conn, filing_id: str) -> bool:
    head = conn.execute("select string_agg(content, ' ') as t from (select content from filing_chunks where filing_id = %s order by ordinal limit 12) x", (filing_id,)).fetchone()["t"] or ""
    return len(INTERIM.findall(head)) >= 10


def query_vectors() -> dict[str, list[float]] | None:
    """One vector per question, made once per process; None when the model is not there (ranking then works without)."""
    global _QUERIES
    if _QUERIES is None:
        try:
            from app.embed import embed_texts
            _QUERIES = {a.key: np.array(v, dtype=np.float32) for a, v in zip(ASPECTS, embed_texts([a.query for a in ASPECTS]))}
            _QUERIES["_noise"] = np.array(embed_texts(NOISE), dtype=np.float32)
        except Exception:  # noqa: BLE001
            _QUERIES = {}
    return _QUERIES or None


def name_rx(name: str) -> re.Pattern | None:
    words = [w for w in re.split(r"[^\wäöüÄÖÜß]+", LEGAL.sub(" ", name)) if len(w) > 2]
    return re.compile(r"\b" + re.escape(words[0]) + (r"\b" if len(words[0]) < 5 else ""), re.I) if words else None


OTHERS = re.compile(r"\b(?:competitor|the (?:customer|supplier|lessee|tenant|borrower|acquirer|seller|buyer|plaintiff)|der (?:Kunde|Verkäufer|Käufer))\b", re.I)
PROCESS = re.compile(r"responsib|verantwortlich|zuständig|polic(?:y|ies)\b|richtlinie|monitor|überwach|\bprocess(?:es)?\b|prozess|procedure|verfahren zur|framework|rahmenwerk|ensure|sicherstell|gewährleist|guideline|leitlinie|is committed|we must|obliged|verpflicht|defined as|definiert als|means that|describes|beschreib|is the risk|ist das risiko|refers to|in this context|we identify|identifizier|methodolog|methodik|management system|managementsystem|stakeholder|complaint|awareness|employee survey|training|schulung|\bdefin(?:ed|es|ition)\b|Nachhaltigkeitsbericht|Wesentlichkeitsanalyse|materiality|workshop|double|is presented|werden dargestellt|\bIRO", re.I)


DEFAULT_BAD = frozenset({"sustain", "notes", "audit", "pay", "gov"})
GOV_BAD = frozenset({"notes", "audit", "pay", "sustain"})
BAD_ZONES = {"esg": frozenset({"notes", "audit", "pay", "gov"}), "management": GOV_BAD, "ownership": GOV_BAD}


# questions whose passages were wrong too often in reports without fixed sections (read by hand, 60 companies): not shown there
UNSURE = frozenset({"products", "segments", "independence", "risk_overall", "risk_legal", "opportunities", "social", "what", "strategy", "outlook_risk", "substitutes", "code", "climate", "outlook",
                    "customers", "suppliers", "regulation", "risk_cyber", "risk_operations", "demand", "holders", "board_change", "weakness", "barriers", "capital", "risk_financial", "strength", "revenue", "pending", "targets", "risk_market"})
SURE = {"independence": re.compile(r"(?:all|alle|majority|mehrheit|\d+ ?%)\b[^.]{0,60}(?:independent|unabhängig)", re.I), "code": re.compile(r"(?:complied|complies|entspricht|entsprochen|entsprechen)\b[^.]{0,60}(?:all|allen|sämtlichen|with the exception|mit ausnahme)|with the exception|mit ausnahme", re.I),
        "climate": re.compile(r"(?:net[- ]zero|netto-?null|klimaneutral|climate[- ]neutral|carbon[- ]neutral)[^.]*\b20[3-5]\d|\b20[3-5]\d[^.]*(?:net[- ]zero|netto-?null|klimaneutral|climate[- ]neutral|carbon[- ]neutral)|(?:reduced|reduziert|gesenkt|reduce)[^.]*\d ?%", re.I),
        "outlook": re.compile(r"(?:expects?|erwarte[tn]?|rechne[tn]?|prognostizier\w*|anticipates?|forecasts?|is expected|are expected|gehen[^.]{0,20}aus)\b[^.]*\d[\d.,]* ?(?:%|percent|prozent|million|billion|mio|mrd|€)", re.I),
        "risk_overall": re.compile(r"(?:no|not|none|keine?[nr]?|nicht)\b[^.]{0,120}(?:going concern|continued existence|bestand|fortbestand|bestandsgefährd|jeopardi|endanger|gefährd)|(?:bestand|fortbestand)[^.]{0,80}(?:nicht|keine)", re.I),
        "segments": re.compile(r"\b(?:two|three|four|five|six|seven|zwei|drei|vier|fünf|sechs|sieben|[2-7])\b[^.]{0,50}(?:segment|division|geschäfts(?:feld|bereich))", re.I),
        "demand": re.compile(r"\b(?:the (?:[\w-]+ ){0,4}market|market for|demand (?:for|in)|\w*markt|nachfrage nach|branche)\b[^.]{0,120}(?:grew|grow|declin|fell|rose|increas|decreas|wuchs|wachs|gewachsen|stieg|sank|rückläufig|zurück)[^.]*\d[\d.,]* ?(?:%|percent|prozent|billion|mrd)", re.I),
        "holders": re.compile(r"free float|streubesitz|(?:hält|halten|hielt|holds?|held|owns?)\b[^.]{0,60}\d[\d.,]* ?(?:%|percent|prozent)[^.]{0,60}(?:aktien|shares|stimmrecht|voting|share capital|grundkapital|issued capital)|(?:größte\w* (?:anteilseigner|aktionär)|largest shareholder|majority shareholder|controlling shareholder)", re.I),
        "board_change": re.compile(r"(?:chief|CEO|CFO|COO|vorstandsvorsitz\w*|finanzvorstand|vorstand\w*|executive board|management board|managing directors|aufsichtsrat\w*|supervisory board)\b[^.]{0,140}(?:bestellt|berufen|ernannt|ausgeschieden|niedergelegt|gewählt|appointed|resigned|stepped down|succeeded|elected)|(?:appointed|resigned|stepped down|succeeded|elected|bestellt|berufen|ernannt|gewählt)\b[^.]{0,120}(?:chief|CEO|CFO|COO|board|vorstand|aufsichtsrat)", re.I),
        "weakness": re.compile(r"(?:revenues?|sales|earnings|margins?|ebit\w*|profit|orders?|order intake|umsatz\w*|ergebnis|marge|auftragseingang|gewinn)\b[^.]{0,50}(?:decreased|declined|fell|dropped|sank|gesunken|ging\b[^.]{0,20}zurück|verringert\w*|reduzierte)[^.]*\d", re.I),
        "revenue": re.compile(r"(?:\d[\d.,]* ?(?:%|percent|prozent)[^.]{0,60}(?:revenue|sales|umsatz|erlös)|(?:revenue|sales|umsatz\w*|erlöse)[^.]{0,60}\d[\d.,]* ?(?:%|percent|prozent)|recurring|wiederkehrend|primarily|mainly|fees|gebühren)", re.I),
        "risk_financial": re.compile(r"(?:exposed to|ausgesetzt|ausgesetzten)\b|(?:zins|währungs|wechselkurs|liquiditäts|kredit|ausfall)\w*[^.]{0,60}(?:ausgesetzt|ergeben sich|resultier\w*)|(?:currency|interest rate|credit|liquidity) risks?\b[^.]{0,60}(?:result|arise|exposed)", re.I),
        "targets": re.compile(r"\b20(?:2[7-9]|3\d)\b[^.]*\d[\d.,]* ?(?:%|percent|prozent|billion|million|mrd|mio|€)|\d[\d.,]* ?(?:%|percent|prozent|billion|million|mrd|mio)[^.]*\b20(?:2[7-9]|3\d)\b", re.I),
        "risk_market": re.compile(r"(?:tariff|zöll|zoll|geopolit|conflict|konflikt|krieg|war in|recession|rezession|konjunktur|economic downturn|trade)\w*[^.]*(?:customer|kunde|demand|nachfrage|sales|umsatz|cost|kosten|supply|liefer|revenue|investition|invest)", re.I),
        "capital": re.compile(r"(?:acqui|übernahm|erw[oae]rb|veräußer|divest|verkauf|buyback|rückkauf)\w*[^.]*(?:completed|abgeschlossen|closed|vollzogen|programme?\b|programm\b)", re.I),
        "pending": re.compile(r"\b20(?:2[6-9]|3\d)\b|quarter of|quartal", re.I),
        "suppliers": re.compile(r"(?:sole|single|small number|limited number|few|einzel\w*|wenige\w*)[^.]{0,40}(?:supplier|source|lieferant)", re.I),
        "regulation": re.compile(r"(?:subject to|unterlieg\w*)\b[^.]{0,90}(?:regulat|law|capital requirement|supervis|anforderung|aufsicht|gesetz|vorschrift|zulassung|approval)", re.I),
        "strategy": re.compile(r"(?:our|unsere|the company.s|group.s)?\s*(?:strategy|strategie)\b[^.]{0,60}(?:focus|aims|zielt|fokussiert|consists|based|basiert)", re.I)}


GLUE = re.compile(r"^[A-ZÄÖÜ][^.:]{3,60}: |\d\d, \d\d |Vergütungssystem|conducted preparatory|looked ahead|Kontrollwechsel|gemeinsame Vereinbarung|begrenzt|Konzern mehr als")


def score(a: Aspect, s: T.Sentence, doc: dict, has: frozenset[str], company: re.Pattern | None, total: int) -> float | None:
    """None: not an answer. Else how good an answer. Pure."""
    t = s.text
    if s.zone in BAD_ZONES.get(a.chapter, DEFAULT_BAD) and not s.section & a.sections & frozenset({"business", "risk_factors", "outlook"}):
        return None
    if s.section & a.avoid and not s.section & a.sections:
        return None
    if a.only and has & a.only and not s.section & a.only and doc["code"] == "AR":
        return None
    boiler, accounting, hedged, dangling, voice = T.traits(t)
    if boiler or dangling or accounting and a.key != "revenue" or hedged and not a.hedge:
        return None
    voice = voice or bool(company and company.search(t))
    if a.own and not voice:
        return None
    if not a.must.search(t) or (a.ban and a.ban.search(t)) or (a.need and not a.need.search(t)):
        return None
    if a.key == "outlook" and doc.get("fiscal_year") and not re.search(rf"\b{doc['fiscal_year'] + 1}\b|current (?:fiscal )?year|laufende\w* (?:geschäfts)?jahr|coming year|kommende\w* (?:geschäfts)?jahr|next (?:fiscal )?year", t, re.I):
        return None         # only what is said about the year after the report
    if (doc["code"] != "AR" or "business" not in has) and (a.key in UNSURE and not (a.key in SURE and SURE[a.key].search(t)) or GLUE.search(t)):
        return None
    if a.front < 1 and not has & a.only and s.order > a.front * total:
        return None
    x = 1.0 + 0.5 * min(2, len(a.must.findall(t)) - 1)
    if a.plus:
        x += 0.45 * min(3, len({m.group(0).lower() for m in a.plus.finditer(t)}))
    x += 0.7 * bool(s.section & a.sections) + 0.4 * voice
    if s.zone == "gov" and a.chapter in ("management", "ownership"):
        x += 0.6
    if a.chapter == "risks" and "risk_factors" not in has and not re.search(r"ris[ik]|chanc|opportunit|risk", s.heading, re.I):
        x -= 0.8
    if 90 <= len(t) <= 330:
        x += 0.4
    elif len(t) > 420:
        x -= 0.5
    if a.early:
        x += 1.2 * (1 - s.order / max(1, total))
        x += 0.6 * (s.order < 0.12 * total)
    if PROCESS.search(t) and a.chapter not in ("management", "ownership"):
        if a.chapter in ("risks", "regulation", "market", "business"):
            return None
        x -= 1.6
    if a.plus and not a.plus.search(t):
        x -= 0.4
    if s.heading and a.must.search(s.heading):
        x += 0.5
    if re.search(r"\b20(?:0\d|1\d|2[0-2])\b", t) and not re.search(r"\b20(?:2[3-9]|[3-9]\d)\b", t):
        return None       # only years long past are named
    return x


def pick(doc_sents: list[tuple[dict, list[T.Sentence], list[list[float] | None], frozenset[str]]], name: str, vectors: dict | None) -> dict[str, list[tuple[dict, T.Sentence, float]]]:
    """Best passages per question; a sentence is used once, near-duplicates are dropped."""
    company = name_rx(name)
    used: set[tuple[str, int]] = set()
    out: dict[str, list] = {}
    # next year's outlook first, so that it is not taken for a mid-term target
    for a in sorted(ASPECTS, key=lambda x: x.key != "outlook"):
        cand = []
        for doc, sents, embs, has in doc_sents:
            if doc["code"] not in a.docs:
                continue
            for s in sents:
                x = score(a, s, doc, has, company, len(sents))
                if x is None:
                    continue
                v = (vectors or {}).get(a.key)
                e = embs[s.chunk] if v is not None and s.chunk < len(embs) else None
                if e is not None:
                    x += 1.2 * float(v @ e)
                if doc["code"] != "AR":
                    x += 0.3 if a.chapter in ("esg",) and doc["code"] == "SR" else 0.0
                cand.append((x, doc, s))
        cand = rerank(a, cand, vectors)
        cand.sort(key=lambda c: (-c[0], c[2].order))
        got: list[tuple[dict, T.Sentence, float]] = []
        floor = (cand[0][0] - 1.6) if cand else 0
        for x, doc, s in cand:
            if len(got) >= a.n or x < max(MIN_GOV if a.chapter in ("management", "ownership") else MIN_SCORE, a.floor, floor):
                break
            if (doc["id"], s.order) in used or any(similar(s.text, g[1].text) for g in got) or any(similar(s.text, g[1].text) for k in out.values() for g in k):
                continue
            if a.chapter not in ("esg", "management", "ownership") and doc["code"] == "AR" and s.zone == "sustain":
                continue
            got.append((doc, extend(a, s, doc_sents, doc), x))
            used.add((doc["id"], s.order))
        if not got and a.key == "what":
            got = _first_description(a, doc_sents, company, used)
        if got:
            out[a.key] = got
    return out


HARD_BAN = re.compile(r"risk|risik|adverse|nachteilig|\b(?:could|may|might|könnte)\b|subject to|defendant|beklagt|lawsuit|klage|\btax|steuer|accounting|bilanz|"
                      r"subsidiar|tochter|parent company of|muttergesellschaft|investee|member of|mitglied|customer is|lessee|obligor|refer to|bezeichnet|"
                      r"board|vorstand|aufsichtsrat|training|schulung|dialog|employee|mitarbeiter|shareholder|aktionär", re.I)


SUBJECT = re.compile(r"(?:we|wir|the (?:company|group|bank|firm|corporation)|our (?:company|group)|(?:der|die|das) (?:konzern|gesellschaft|gruppe|unternehmen|bank))\b", re.I)
SECONDARY = re.compile(r"^\S+(?:\s+\S+){0,3}\s+(?:also|auch|additionally|zudem|außerdem)\b", re.I)


def _first_description(a: Aspect, doc_sents: list, company: re.Pattern | None, used: set) -> list:
    """Fallback for 'what the company does': the first sentence of the business part that says what the company is, when the strict
    search found nothing. Large issuers describe themselves with words the strict search bans ("leadership positions"); only hard
    noise (risk, law, tax, accounting, subsidiaries) is left out here. Marked as the company's own claim like every answer to it."""
    for doc, sents, _embs, has in doc_sents:
        if doc["code"] not in a.docs:
            continue
        pool = [s for s in sents if "business" in s.section] if "business" in has else [s for s in sents if s.order < a.front * len(sents)]
        for s in pool[:120]:
            if (doc["id"], s.order) in used or not (40 <= len(s.text) <= 400) or HARD_BAN.search(s.text):
                continue
            m = company.search(s.text) if company is not None else None      # some names give no pattern
            starts = (m is not None and m.start() <= 4) or SUBJECT.match(s.text)
            if starts and not SECONDARY.match(s.text) and a.must.search(s.text):     # "need" fails on "Corp. is": the start says it
                used.add((doc["id"], s.order))
                return [(doc, s, MIN_SCORE)]
    return []


RERANK = 12         # best candidates per question whose sentence is compared with the question itself
WEIGHT, NEAR = 3.0, 0.32
NEARER = {"what": 0.38, "products": 0.36, "customers": 0.36, "regulation": 0.36, "code": 0.36}
NOISE = ["how risks are identified, measured, monitored and managed; risk management system, process and responsibilities; Risikomanagementsystem und Prozess",
         "definition of a term, calculation method, model and assumptions; Definition, Berechnungsmethode, Modellannahmen",
         "accounting policy, recognition and measurement in the financial statements; Bilanzierung und Bewertung, Pensionen, Planvermögen",
         "structure of this report, reporting standards, materiality analysis; Aufbau des Berichts, Berichtsstandards, Wesentlichkeitsanalyse",
         "internal policies, code of conduct, employee training; interne Richtlinien, Verhaltenskodex, Schulungen",
         "remuneration of board members, bonus and targets; Vergütung des Vorstands"]
OTHER_MARGIN = 0.14     # a sentence clearly nearer to a question of another chapter belongs there


def rerank(a: Aspect, cand: list, vectors: dict | None) -> list:
    """The sentence's own meaning decides among the best candidates; one far from the question is dropped."""
    cand.sort(key=lambda c: (-c[0], c[2].order))
    if not vectors or not cand:
        return cand
    from app.embed import embed_texts
    top = cand[:RERANK]
    m = np.array(embed_texts([c[2].text for c in top]), dtype=np.float32)
    sims, noise = m @ vectors[a.key], (m @ vectors["_noise"].T).max(axis=1)
    rest = [b.key for b in ASPECTS if b.chapter != a.chapter and not {a.chapter, b.chapter} <= {"swot", "market", "outlook", "strategy", "catalysts", "earning", "business"}]
    other = (m @ np.stack([vectors[k] for k in rest]).T).max(axis=1)
    gov = a.chapter in ("management", "ownership", "esg")
    return [(x + WEIGHT * float(v) - 0.6, d, s) for (x, d, s), v, z, o in zip(top, sims, noise, other) if v >= NEARER.get(a.key, NEAR) and (gov or z < v + 0.04) and o < v + OTHER_MARGIN]


def extend(a: Aspect, s: T.Sentence, docs: list, doc: dict) -> T.Sentence:
    """A short passage takes its next sentence along when that one stays on the topic."""
    if len(s.text) > 170:
        return s
    sents = next(x[1] for x in docs if x[0]["id"] == doc["id"])
    i = s.order + 1
    if i < len(sents):
        n = sents[i]
        if n.page == s.page and n.heading == s.heading and n.offset - s.offset <= len(s.text) + 4 and len(s.text) + len(n.text) < 400 \
                and (a.must.search(n.text) or a.plus and a.plus.search(n.text)) and not (a.ban and a.ban.search(n.text)) and not T.BOILER.search(n.text) and not T.ACCOUNTING.search(n.text):
            return replace(s, text=f"{s.text} {n.text}")
    return s


def _words(t: str) -> set[str]:
    return set(re.findall(r"\w{4,}", t.lower()))


def similar(a: str, b: str) -> bool:
    x, y = _words(a), _words(b)
    return bool(x and y) and len(x & y) / min(len(x), len(y)) > 0.6


def passages(conn, cid: str, name: str, today: date, use_vectors: bool = True) -> tuple[list[dict], dict, list]:
    docs = documents(conn, cid, today)
    prepared = []
    for d in docs:
        chunks, secs = T.load(conn, d["id"])
        if not chunks:
            continue
        embs = [np.array(c["emb"][1:-1].split(","), dtype=np.float32) if use_vectors and c["emb"] else None for c in chunks]
        if T.digits_lost(chunks):       # a text whose figures were lost in conversion: every number in it would be wrong or missing
            d["broken"] = "digits"
            continue
        sents = T.sentences(chunks, secs)
        d["sentences"], d["other"] = len(sents), not sents
        prepared.append((d, sents, embs, frozenset(s["std_key"] for s in secs)))
    return docs, pick(prepared, name, query_vectors() if use_vectors and prepared else None), [(d, s) for d, s, *_ in prepared]


__all__ = ["documents", "passages", "pick", "score", "query_vectors", "NO_FIN"]
