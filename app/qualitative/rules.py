"""Which stored regulatory publications matter for a company. A match needs two pieces of evidence: the publication names an instrument
or product tax, and the company's own report speaks about the same thing (quoted, with page). No company names, no AI."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from app.qualitative import text as T

DAYS = 400


@dataclass(frozen=True)
class Instrument:
    key: str
    name: str
    reg: re.Pattern          # in title or teaser of the publication
    own: re.Pattern          # in the company's report
    touches: tuple[str, ...]     # revenue, cost, capex, tax, discount, licence
    why: str
    oics: tuple[str, ...] = ()       # only these branches (first letters of the class); empty: every branch
    countries: tuple[str, ...] = ()


def _i(key, name, reg, own, touches, why, oics=(), countries=(), flags=0):
    return Instrument(key, name, re.compile(reg, re.I), re.compile(own, flags or re.I), touches, why, oics, countries)


CS = re.MULTILINE          # names written in capitals are matched as written
INSTRUMENTS: list[Instrument] = [
    _i("crr", "Eigenkapitalregeln für Banken (CRR/CRD, Basel)", r"\b(?:CRR|CRD|Basel (?:III|3|IV)|575/2013|2024/1623|capital requirements? (?:regulation|directive)|FRTB|output floor|market risk framework|prudential (?:treatment|requirements)|MREL|TLAC|pillar [23])\b", r"\b(?:CRR|CRD|Basel (?:III|IV|3)|Capital Requirements Regulation|MREL|TLAC|output floor)\b", ("cost", "licence", "discount"), "legt fest, wie viel Eigenkapital das Geschäft bindet", ("FI.BK", "FI.CM", "FI"), (), CS),
    _i("dora", "Digitale Widerstandsfähigkeit (DORA)", r"\bDORA\b|digital operational resilience|critical ICT third", r"\bDORA\b|Digital Operational Resilience", ("cost",), "verlangt Vorkehrungen gegen IT-Ausfälle", (), (), CS),
    _i("solvency", "Solvency II", r"solvency (?:ii|2)\b|\bSFCR\b|risk[- ]free (?:interest )?rate term|insurance recovery", r"Solvency II|Solvabilität II|\bSCR\b", ("cost", "licence", "discount"), "legt das Kapital von Versicherern fest", ("FI.IN", "FI"), (), CS),
    _i("mifid", "Wertpapierhandel (MiFID II/MiFIR)", r"\bMiFI[DR]\b|consolidated tape|retail investment strategy|\bSIU\b|savings and investments union", r"MiFID|MiFIR|consolidated tape", ("revenue", "cost"), "regelt Handel und Vertrieb von Wertpapieren", ("FI",), (), CS),
    _i("crypto", "Krypto-Werte (MiCA)", r"\bMiCAR?\b|crypto[- ]?assets?|stablecoin", r"MiCAR?\b|(?:offer|custody|trading|issu\w+|business|service)[^.]{0,60}(?:crypto[- ]?assets?|stablecoin)|Markets in Crypto|Kryptowerte-?Verordnung", ("revenue", "licence"), "regelt Krypto-Geschäft", ("FI", "TC"), ("US", "EU")),
    _i("aml", "Geldwäsche-Regeln", r"anti[- ]money laundering|\bAMLA?\b|geldwäsche", r"money laundering|Geldwäsche", ("cost", "licence"), "verlangt Kontrollen gegen Geldwäsche", ("FI",)),
    _i("csrd", "Nachhaltigkeitsbericht (CSRD/ESRS)", r"\bCSRD\b|\bESRS\b|sustainability reporting|nachhaltigkeitsberichterstattung", r"\bCSRD\b|\bESRS\b", ("cost",), "ändert Umfang und Kosten der Berichterstattung", (), ("EU",), CS),
    _i("taxonomy", "EU-Taxonomie", r"EU[- ]taxonomy|taxonomy regulation|taxonomie-?verordnung", r"EU[- ]Taxonom|Taxonomy Regulation|Taxonomieverordnung", ("cost",), "ändert Berichtspflichten zu grünem Geschäft", (), ("EU",)),
    _i("csddd", "Lieferkettenpflichten (CSDDD, LkSG)", r"\bCS(?:DDD|3D)\b|due diligence directive|lieferkettengesetz|LkSG|lieferkettensorgfalt", r"\bCSDDD\b|LkSG|Lieferkettensorgfaltspflichten|Supply Chain (?:Due Diligence|Act)", ("cost",), "verlangt Prüfungen in der Lieferkette"),
    _i("cbam", "CO2-Grenzausgleich (CBAM)", r"\bCBAM\b|carbon border adjustment", r"\bCBAM\b|carbon border adjustment|CO2-Grenzausgleich", ("cost", "revenue"), "verteuert oder schützt Einfuhren mit hohem CO2-Gehalt", (), (), CS),
    _i("ets", "Emissionshandel", r"emissions? trading|\bEU ETS\b|emissionshandel", r"emissions? trading (?:system|scheme)|EU ETS|Emissionshandel", ("cost",), "gibt CO2 einen Preis"),
    _i("pillar2", "Mindeststeuer (Pillar Two)", r"pillar two|minimum tax|mindeststeuer|\bGloBE\b", r"Pillar Two|Pillar 2[^.]{0,40}(?:tax|OECD|GloBE)|OECD[^.]{0,60}(?:Pillar|Säule)|Mindeststeuer|Mindestbesteuerung|global minimum tax|GloBE", ("tax",), "setzt eine Mindeststeuer von 15 Prozent"),
    _i("detax", "Deutsche Unternehmensteuer", r"körperschaftsteuer|investitionsbooster|jahressteuergesetz|unternehmensteuer|wachstumsbooster|degressive afa|steuerlichen investitionssofortprogramm", r"Körperschaftsteuer|corporate (?:income )?tax rate in Germany|German corporate (?:income )?tax", ("tax",), "ändert die Steuer in Deutschland", (), ("DE",)),
    _i("sugar", "Abgabe auf Zucker", r"zuckergetränk|zuckersteuer|zuckerabgabe|sugar tax|sugar levy", r"sugar[- ](?:sweetened|tax|based tax)|soft drinks?|zuckerhaltige Getränke|Erfrischungsgetränk|\bsugar segment|Zuckerabgabe|segment zucker", ("revenue", "cost", "tax"), "belastet gesüßte Getränke", ("CE", "CL")),
    _i("ai", "KI-Verordnung (AI Act)", r"\bAI Act\b|artificial intelligence act|KI-verordnung|2024/1689", r"\bAI Act\b|Artificial Intelligence Act|KI-Verordnung", ("cost", "licence"), "stellt Anforderungen an KI in Produkten"),
    _i("mdr", "Medizinprodukte (MDR/IVDR)", r"\bMDR\b|\bIVDR\b|medical devices? regulation|medizinprodukteverordnung|2017/745", r"\bMDR\b|\bIVDR\b|Medical Devices? Regulation|Medizinprodukteverordnung", ("licence", "cost", "revenue"), "regelt die Zulassung von Medizinprodukten", ("HC",), (), CS),
    _i("dma", "Digitale Märkte und Dienste (DMA/DSA)", r"\bDMA\b|digital markets act|digital services act", r"\bDMA\b|Digital Markets Act|Digital Services Act", ("revenue", "cost"), "beschränkt große Plattformen", ("TC", "CM"), (), CS),
    _i("gdpr", "Datenschutz (DSGVO)", r"\bGDPR\b|DSGVO|data protection regulation", r"\bGDPR\b|DSGVO|General Data Protection Regulation|Datenschutz-Grundverordnung", ("cost",), "begrenzt die Nutzung persönlicher Daten"),
    _i("nis2", "Cybersicherheit (NIS2, CRA)", r"\bNIS[- ]?2\b|cyber resilience act", r"NIS[- ]?2|Cyber Resilience Act", ("cost",), "verlangt Schutz der IT"),
    _i("prospectus", "Börsenzugang (Listing Act, MAR)", r"listing act|market abuse regulation|delay in disclosure of inside|prospectus regulation|\bMAR\b review", r"Marktmissbrauchsverordnung|Market Abuse Regulation", ("cost",), "ändert Pflichten börsennotierter Unternehmen", (), ("EU",)),
    _i("shareholder", "US-Berichtspflichten der SEC", r"\bSEC\b[^.]{0,80}(?:propos|adopt|rule|form 10-[KQ]|semiannual|disclosure)", r"SEC (?:rules|regulations)|Securities and Exchange Commission[^.]{0,60}(?:rules|regulat)", ("cost",), "ändert Berichtspflichten in den USA", ("FI",), ("US",)),
    _i("ccp", "Derivate und Clearing (EMIR)", r"\bEMIR\b|central counterpart|clearing obligation|initial margin", r"\bEMIR\b|central counterpart|clearing house|Clearinghaus", ("cost", "revenue"), "regelt das Clearing von Derivaten", ("FI",), (), CS),
    _i("fida", "Zahlungsverkehr (PSD3, digitaler Euro)", r"\bPSD[23]\b|payment services (?:directive|regulation)|digital(?:er|en)? euro", r"\bPSD[23]\b|Payment Services Directive|digital euro|digitaler Euro", ("revenue", "cost"), "ändert den Zahlungsverkehr", ("FI", "TC"), (), CS),
    _i("ifrsnew", "Neue Rechnungslegung (IFRS 18, IFRS 19)", r"IFRS 1[89]\b|primary financial statements", r"IFRS 18\b", (), "ändert die Darstellung, nicht das Geschäft"),
]
SKIP = re.compile(r"\b(?:speech|interview|charges?|charged|fraud|podcast|webinar|appoint\w*|vacanc|job|tender|ausschreibung|tenderverfahren|formal sitting|meeting|agenda|minutes|newsletter|award|literacy|hearing with|visit|prize|workshop|conference|remarks|statement by|annual report|taxonomy 20\d\d|staff paper|call for evidence on fees|register|data (?:release|set)|statistics|trustees|talent|jahresbericht|stellen)\b", re.I)
STAGES = [("Vorschlag oder Konsultation", re.compile(r"consult\w*|propos\w*|draft|entwurf|discussion paper|call for|referentenentwurf|bringt .* auf den weg|regelungsvorschlag|REG_DEL|REG_IMPL|Gesetzgebung|Antrag|EU-Vorlage", re.I)),
          ("Beschlossen oder endgültig", re.compile(r"adopt\w*|final (?:report|rule|guideline|standard)\w*|finali[sz]e\w*|endorse\w*|agreed|agreement reached|beschließt|beschlossen|verabschiedet|publish\w* (?:final|amend)|verkündet", re.I)),
          ("In Kraft", re.compile(r"(?:entered|enters|entry) into (?:force|application)|now in force|tritt in kraft|in kraft getreten|applies from|anwendbar ab", re.I))]
EFFECTIVE = re.compile(r"(?:from|effective|applies from|into force on|apply from|ab dem|zum|anwendbar ab|gilt ab|as of)\s+((?:\d{1,2}\.?\s+)?(?:January|February|March|April|May|June|July|August|September|October|November|December|Januar|Februar|März|Mai|Juni|Juli|Oktober|Dezember)\s+20\d\d|\d{1,2}\.\d{1,2}\.20\d\d|20(?:2[6-9]|3\d))", re.I)
LAW = {"regulation", "directive", "delegated regulation", "implementing regulation", "decision", "legal act"}
TOUCH = {"revenue": "Umsatz", "cost": "Kosten", "capex": "Investitionen", "tax": "Steuern", "discount": "Kapitalkosten", "licence": "Erlaubnis zum Geschäft"}
# English for the English report, by key; the stored matches keep the German texts
TOUCH_EN = {"revenue": "revenue", "cost": "costs", "capex": "investment", "tax": "taxes", "discount": "cost of capital", "licence": "licence to operate"}
STAGE_EN = {"Vorschlag oder Konsultation": "Proposal or consultation", "Beschlossen oder endgültig": "Adopted or final", "In Kraft": "In force",
            "Auslegung (Frage und Antwort)": "Interpretation (questions and answers)", "Stand nicht angegeben": "Stage not stated"}
NAME_EN = {"crr": "Capital rules for banks (CRR/CRD, Basel)", "dora": "Digital operational resilience (DORA)", "solvency": "Solvency II", "mifid": "Securities trading (MiFID II/MiFIR)",
           "crypto": "Crypto-assets (MiCA)", "aml": "Anti-money-laundering rules", "csrd": "Sustainability reporting (CSRD/ESRS)", "taxonomy": "EU taxonomy",
           "csddd": "Supply chain duties (CSDDD, LkSG)", "cbam": "Carbon border adjustment (CBAM)", "ets": "Emissions trading", "pillar2": "Minimum tax (Pillar Two)",
           "detax": "German corporate tax", "sugar": "Levy on sugar", "ai": "AI regulation (AI Act)", "mdr": "Medical devices (MDR/IVDR)", "dma": "Digital markets and services (DMA/DSA)",
           "gdpr": "Data protection (GDPR)", "nis2": "Cybersecurity (NIS2, CRA)", "prospectus": "Access to the stock market (Listing Act, MAR)", "shareholder": "SEC reporting duties in the US",
           "ccp": "Derivatives and clearing (EMIR)", "fida": "Payments (PSD3, digital euro)", "ifrsnew": "New accounting standards (IFRS 18, IFRS 19)"}
WHY_EN = {"crr": "sets how much equity the business ties up", "dora": "requires safeguards against IT failures", "solvency": "sets the capital of insurers", "mifid": "governs trading and sale of securities",
          "crypto": "governs crypto business", "aml": "requires controls against money laundering", "csrd": "changes the scope and cost of reporting", "taxonomy": "changes reporting duties on green business",
          "csddd": "requires checks in the supply chain", "cbam": "makes imports with high CO2 content dearer or protects against them", "ets": "puts a price on CO2", "pillar2": "sets a minimum tax of 15 percent",
          "detax": "changes the tax in Germany", "sugar": "burdens sweetened drinks", "ai": "sets requirements for AI in products", "mdr": "governs the approval of medical devices",
          "dma": "restricts large platforms", "gdpr": "limits the use of personal data", "nis2": "requires protection of IT", "prospectus": "changes duties of listed companies",
          "shareholder": "changes reporting duties in the US", "ccp": "governs the clearing of derivatives", "fida": "changes payments", "ifrsnew": "changes the presentation, not the business"}
EU = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "NO", "IS", "LI"}


def stage(title: str, teaser: str, doc_type: str) -> str:
    if (doc_type or "").lower() in LAW:
        return "Beschlossen oder endgültig"
    for name, rx in STAGES:
        if rx.search(title) or rx.search(doc_type or ""):
            return name
    if re.search(r"Q&A", doc_type or ""):
        return "Auslegung (Frage und Antwort)"
    for name, rx in STAGES:
        if rx.search(teaser or ""):
            return name
    return "Stand nicht angegeben"


# the sentence has to speak about a rule, not only use its short name as a label
ABOUT = re.compile(r"directive|regulation|verordnung|richtlinie|\blaws?\b|gesetz|requirement|require[sd]?\b|pflicht|anforder|impact|auswirk|framework|\brules?\b|introduc|einführ|umsetz|transpos|european (?:union|commission|parliament)|entry into force|in kraft|legislat|reform|subject to|tax(?:es|ation)?\b", re.I)
EMPTY = re.compile(r"kapitel|chapter|identified|exposure to|buy-?back|\bOpEx|\bCapEx|\bthreshold|Stoffe|substances|Rohstoff|directors.? dealings|persons assuming|\bArt\. 19|Artikel 19|findet sich|integriert|wording and terms|Formulierungen und Begriffe|materiality|wesentlichkeitsanalys|pursuant to article|disclosures?\b[^.]{0,40}(?:contained|section|made)|in the section|deferred tax|latente|gender pay|double|alignment|eligible activit|\bKPI|template|assured|limited assurance|statement (?:pursuant|of)|prepared in accordance|presented in|complement", re.I)
PERSON = re.compile(r"^[A-ZÄÖÜ][\w.'-]+(?: [A-ZÄÖÜ][\w.'-]+){1,3}: ")


def where(sentences: list, rx: re.Pattern, limit: int = 1) -> list:
    """The company's own best sentence about the thing: risk and business text before sustainability and notes."""
    got = [s for s in sentences if rx.search(s.text) and ABOUT.search(s.text) and not T.BOILER.search(s.text) and not T.ACCOUNTING.search(s.text) and not EMPTY.search(s.text)]
    order = {"": 0, "gov": 2, "sustain": 1, "notes": 3, "audit": 9, "pay": 9}
    return sorted((s for s in got if s.zone not in ("audit", "pay")), key=lambda s: (order.get(s.zone, 1) - bool(s.section & {"risk_factors", "business", "outlook"}), abs(len(s.text) - 220)))[:limit]


def match(conn, company: dict, docs: list[tuple[dict, list]], on: date) -> list[dict]:
    """Publications that matter, newest per instrument first. docs: (document, its sentences)."""
    cc, oics = company.get("country_code"), company.get("oics_code") or ""
    rows = conn.execute("""select title, teaser, url, source_key, jurisdiction, doc_type, published_at::date as d from reg_items
                           where published_at::date between %s and %s order by published_at desc""", (on - timedelta(days=DAYS), on)).fetchall()
    out = []
    for ins in INSTRUMENTS:
        if not ins.touches or ins.oics and not any(oics.startswith(x) for x in ins.oics):
            continue
        if ins.countries and not (cc in ins.countries or "EU" in ins.countries and cc in EU):
            continue
        ar = [(d, s) for d, sents in docs if d["code"] == "AR" for s in where(sents, ins.own)]
        if not ar:
            continue
        items = []
        for r in rows:
            blob = f"{r['title']} {r['teaser'] or ''}"
            if not ins.reg.search(blob) or SKIP.search(r["title"]) or PERSON.match(r["title"]):
                continue
            # the instrument has to be the subject (title), or the teaser of a legal text
            if not ins.reg.search(r["title"]) and (r["doc_type"] or "") not in ("Q&A",) and (r["doc_type"] or "").lower() not in LAW:
                continue
            if r["jurisdiction"] == "DE" and cc != "DE" or r["jurisdiction"] == "EU" and cc not in EU or r["jurisdiction"] == "US" and cc != "US":
                continue
            eff = EFFECTIVE.search(blob)
            items.append({"title": " ".join(r["title"].split())[:220], "url": r["url"], "source": r["source_key"], "jurisdiction": r["jurisdiction"], "date": r["d"],
                          "stage": stage(r["title"], r["teaser"] or "", r["doc_type"] or ""), "effective": eff.group(1) if eff else None})
        if not items:
            continue
        items.sort(key=lambda x: (x["stage"].startswith(("Auslegung", "Stand")), -x["date"].toordinal()))
        d, s = ar[0]
        out.append({"key": ins.key, "name": ins.name, "touches": [TOUCH[t] for t in ins.touches], "drivers": list(ins.touches), "why": ins.why, "items": items[:2], "more": max(0, len(items) - 2),
                    "evidence": {"filing_id": d["id"], "title": d["title"], "fiscal_year": d["fiscal_year"], "page": s.page, "text": s.text, "lang": s.lang, "url": d.get("url")}})
    return sorted(out, key=lambda m: (m["items"][0]["stage"].startswith(("Auslegung", "Stand")), -m["items"][0]["date"].toordinal()))[:8]


def coverage(conn, on: date) -> dict:
    r = conn.execute("select count(*) as n, min(published_at)::date as a, max(published_at)::date as b from reg_items where published_at::date <= %s", (on,)).fetchone()
    return {"n": r["n"], "from": r["a"], "to": r["b"]}
