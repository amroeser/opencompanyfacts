"""Research report structure and DVFA compliance checklist, pure functions.

Sections follow DVFA "Deutsche Grundsätze für Finanzresearch" (2018), section 3 (research contents), plus the
general requirements of section 2 (author, conflicts of interest, sources, disclaimer, documentation). The
valuation items follow the DVFA "Leitfaden für Unternehmensbewertungen im Aktienresearch". Section titles and
guidance texts are written fresh for this project.

The platform never makes a recommendation: the recommendation section is filled in by the student only.
"""
from __future__ import annotations

from app.i18n import pick, tl

SECTIONS = [
    {"key": "executive_summary", "title": "Executive summary / investment case", "ref": "DVFA Grundsätze 3.1",
     "guidance": "Core statements, conclusions and the recommendation in a few paragraphs."},
    {"key": "swot", "title": "Strengths, weaknesses, opportunities, threats", "ref": "DVFA Grundsätze 3.2",
     "guidance": "Competitive position (price, quality, distribution, differentiation), management, organisation, cost structure."},
    {"key": "valuation", "title": "Valuation", "ref": "DVFA Grundsätze 3.3; Leitfaden 1-9",
     "guidance": "At least two recognised methods, all inputs needed to reproduce them, values side by side, chosen value marked."},
    {"key": "company_profile", "title": "Company profile", "ref": "DVFA Grundsätze 3.4",
     "guidance": "Key facts of the company's history, purpose and business model."},
    {"key": "management", "title": "Management", "ref": "DVFA Grundsätze 3.5",
     "guidance": "Qualification and industry experience of the executive board."},
    {"key": "governance_csr", "title": "Corporate governance and CSR", "ref": "DVFA Grundsätze 3.6",
     "guidance": "Is the national governance code accepted (declaration of conformity)? Material ESG aspects."},
    {"key": "shareholders", "title": "Shareholder structure", "ref": "DVFA Grundsätze 3.7",
     "guidance": "Major holders, their influence and possible conflicts of interest."},
    {"key": "market_competition", "title": "Market and competition", "ref": "DVFA Grundsätze 3.8",
     "guidance": "Products, market shares, growth, entry barriers, competitors, buyers and suppliers, industry attractiveness."},
    {"key": "fundamentals_forecast", "title": "Fundamental analysis and forecast model", "ref": "DVFA Grundsätze 3.9",
     "guidance": "Profitability, balance-sheet and liquidity ratios; off-balance-sheet risks; closed three-statement model "
                 "with at least two forecast years."},
    {"key": "recommendation", "title": "Recommendation", "ref": "DVFA Grundsätze 3.10",
     "guidance": "Absolute or relative (name the reference index), time horizon (often 6-12 months). Written by the author."},
]

# German title and guidance per section (SECTIONS keeps the English: the AI pipeline writes its prompts from it)
SECTIONS_DE = {
    "executive_summary": ("Zusammenfassung / Investment Case",
                          "Kernaussagen, Schlussfolgerungen und die Empfehlung in wenigen Absätzen."),
    "swot": ("Stärken, Schwächen, Chancen, Risiken",
             "Wettbewerbsposition (Preis, Qualität, Vertrieb, Differenzierung), Management, Organisation, Kostenstruktur."),
    "valuation": ("Bewertung",
                  "Mindestens zwei anerkannte Verfahren, alle zur Nachrechnung nötigen Eingaben, Werte nebeneinander, gewählter Wert markiert."),
    "company_profile": ("Unternehmensprofil", "Wesentliche Fakten zu Geschichte, Unternehmenszweck und Geschäftsmodell."),
    "management": ("Management", "Qualifikation und Branchenerfahrung des Vorstands."),
    "governance_csr": ("Corporate Governance und CSR",
                       "Wird der nationale Governance-Kodex anerkannt (Entsprechenserklärung)? Wesentliche ESG-Aspekte."),
    "shareholders": ("Aktionärsstruktur", "Großaktionäre, ihr Einfluss und mögliche Interessenkonflikte."),
    "market_competition": ("Markt und Wettbewerb",
                           "Produkte, Marktanteile, Wachstum, Markteintrittsbarrieren, Wettbewerber, Abnehmer und Lieferanten, "
                           "Attraktivität der Branche."),
    "fundamentals_forecast": ("Fundamentalanalyse und Prognosemodell",
                              "Rentabilitäts-, Bilanz- und Liquiditätskennzahlen; außerbilanzielle Risiken; geschlossenes "
                              "Drei-Abschluss-Modell mit mindestens zwei Prognosejahren."),
    "recommendation": ("Empfehlung",
                       "Absolut oder relativ (Referenzindex nennen), Zeithorizont (oft 6-12 Monate). Vom Autor geschrieben."),
}


def sections() -> list[dict]:
    """SECTIONS with title and guidance in the request's language."""
    out = []
    for s in SECTIONS:
        de = SECTIONS_DE.get(s["key"])
        out.append({**s, "title": tl(s["title"], de[0]), "guidance": tl(s["guidance"], de[1])} if de else dict(s))
    return out


META_FIELDS = ["author", "author_role", "supervisory_authority", "conflicts_of_interest", "sources", "disclaimer",
               "documentation_date", "product_type", "price_reference"]

PRODUCT_TYPES = {
    "basis": {"label": "Basis research (initiation)", "required_sections": [s["key"] for s in SECTIONS]},
    "update": {"label": "Research update", "required_sections": ["executive_summary", "valuation", "recommendation"],
               "extra": ["change_rationale"]},
    "comment": {"label": "Comment", "required_sections": ["executive_summary"]},
}
PRODUCT_LABELS_DE = {"basis": "Basisstudie (Erstbewertung)", "update": "Research-Update", "comment": "Kommentar"}


def product_types() -> dict:
    """PRODUCT_TYPES with their labels in the request's language."""
    return {k: {**v, "label": tl(v["label"], PRODUCT_LABELS_DE.get(k, v["label"]))} for k, v in PRODUCT_TYPES.items()}

DEFAULT_DISCLAIMER = (
    "This document was written as a student exercise on an open research platform. It is not investment advice, "
    "not an offer and not a solicitation to buy or sell securities. Figures come from public filings as cited; "
    "forecasts and valuations are the author's own assumptions and may be wrong."
)
DEFAULT_DISCLAIMER_DE = (
    "Dieses Dokument entstand als studentische Übung auf einer offenen Research-Plattform. Es ist keine Anlageberatung, "
    "kein Angebot und keine Aufforderung zum Kauf oder Verkauf von Wertpapieren. Die Zahlen stammen aus den zitierten "
    "öffentlichen Berichten; Prognosen und Bewertungen sind eigene Annahmen des Autors und können falsch sein."
)


def default_disclaimer() -> str:
    return pick((DEFAULT_DISCLAIMER, DEFAULT_DISCLAIMER_DE))


def _text(r: dict, key: str) -> str:
    v = (r.get("sections") or {}).get(key)
    if isinstance(v, dict):
        v = v.get("text")
    return (v or "").strip()


def _meta(r: dict, key: str):
    return (r.get("meta") or {}).get(key)


def checklist(report: dict) -> dict:
    """Evaluate a report JSON {product_type, sections{key: text|{text}}, meta{...}, valuation{...}, recommendation{...}}.

    Each item: {id, ref, label, passed, hint, weight}. Score = weighted share of passed items (required items only).
    """
    ptype = report.get("product_type") or (report.get("meta") or {}).get("product_type") or "basis"
    spec = PRODUCT_TYPES.get(ptype, PRODUCT_TYPES["basis"])
    val = report.get("valuation") or {}
    rec = report.get("recommendation") or {}
    items: list[dict] = []

    def add(id_: str, ref: str, label: str, passed: bool, hint: str, weight: float = 1.0) -> None:
        items.append({"id": id_, "ref": ref, "label": label, "passed": bool(passed), "hint": None if passed else hint,
                      "weight": weight})

    # general requirements (section 2)
    add("author", "DVFA 2.1", tl("Author named with role/qualification", "Autor mit Funktion/Qualifikation genannt"), bool(_meta(report, "author")),
        tl("Name the author (and role) on the report.", "Den Autor (und seine Funktion) im Bericht nennen."))
    add("authority", "DVFA 2.1", tl("Professional principles and supervisory authority stated", "Berufsgrundsätze und Aufsichtsbehörde angegeben"),
        bool(_meta(report, "supervisory_authority")), tl("State the professional principles followed (e.g. DVFA) and the "
        "competent supervisory authority, or that none applies (student work).",
        "Die befolgten Berufsgrundsätze (z. B. DVFA) und die zuständige Aufsichtsbehörde angeben, oder dass keine "
        "zuständig ist (studentische Arbeit)."), 0.5)
    add("conflicts", "DVFA 2.2", tl("Conflicts of interest disclosed (or 'none')", "Interessenkonflikte offengelegt (oder „keine“)"),
        bool(_meta(report, "conflicts_of_interest")),
        tl("Disclose holdings in the company or other conflicts, or write 'none'.",
           "Beteiligungen am Unternehmen oder andere Konflikte offenlegen, oder „keine“ schreiben."))
    srcs = _meta(report, "sources") or []
    add("sources", "DVFA 2.4", tl("Third-party sources cited", "Fremdquellen zitiert"), bool(srcs),
        tl("List the filings, data sources and studies used.", "Die verwendeten Berichte, Datenquellen und Studien aufführen."))
    add("disclaimer", "DVFA 2.5", tl("Disclaimer included", "Haftungsausschluss enthalten"), bool(_meta(report, "disclaimer")),
        tl("Add a disclaimer.", "Einen Haftungsausschluss ergänzen."))
    add("documentation", "DVFA 2.6", tl("Date and documentation of the analysis", "Datum und Dokumentation der Analyse"),
        bool(_meta(report, "documentation_date")),
        tl("Date the report and keep the model inputs (export the JSON).",
           "Den Bericht datieren und die Modelleingaben aufbewahren (JSON exportieren)."), 0.5)

    # contents (section 3)
    for s in SECTIONS:
        if s["key"] not in spec["required_sections"]:
            continue
        if s["key"] == "recommendation":
            continue
        txt = _text(report, s["key"])
        sl = next(x for x in sections() if x["key"] == s["key"])
        add(f"section:{s['key']}", s["ref"], tl(f"Section '{sl['title']}' written", f"Abschnitt „{sl['title']}“ geschrieben"), len(txt) >= 80,
            tl(f"Write the section ({sl['guidance']}).", f"Den Abschnitt schreiben ({sl['guidance']})."))
    if ptype == "update":
        add("change_rationale", "DVFA 3.10", tl("Reason for the new assessment given", "Grund für die neue Einschätzung genannt"),
            len(_text(report, "change_rationale")) >= 40,
            tl("Explain what changed since the last report.", "Erläutern, was sich seit dem letzten Bericht geändert hat."))

    # valuation items (Leitfaden)
    if "valuation" in spec["required_sections"]:
        methods = val.get("methods") or []
        add("two_methods", "Leitfaden intro; Grundsätze 3.3", tl("At least two valuation methods", "Mindestens zwei Bewertungsverfahren"),
            len(set(methods)) >= 2,
            tl("Use at least two methods (e.g. DCF and multiples).", "Mindestens zwei Verfahren verwenden (z. B. DCF und Multiplikatoren)."), 2.0)
        add("chosen_value", "Grundsätze 3.3", tl("Chosen value or range marked with rationale", "Gewählter Wert oder Bereich mit Begründung markiert"),
            bool(val.get("chosen_low") is not None and (val.get("rationale") or "").strip()),
            tl("Mark the final value/range in the football field and explain the choice.",
               "Den endgültigen Wert oder Bereich im Football Field markieren und die Wahl begründen."), 1.5)
        if "multiples" in methods:
            n = val.get("peer_count") or 0
            add("peers", "Leitfaden 2", tl("Peer group of at least 5 listed, or reason given",
                                           "Peergroup aus mindestens 5 börsennotierten Unternehmen, oder Begründung"),
                n >= 5 or bool((val.get("peer_reason") or "").strip()),
                tl("Use ≥5 peers or explain why fewer.", "Mindestens 5 Vergleichsunternehmen verwenden oder begründen, warum weniger."))
            add("multiple_years", "Leitfaden 3", tl("Multiples on two consecutive forecast years", "Multiplikatoren auf zwei aufeinanderfolgende Prognosejahre"),
                bool(val.get("multiple_years")),
                tl("Base multiples on the two forecast years the guideline prescribes for the valuation date.",
                   "Die Multiplikatoren auf die beiden Prognosejahre stützen, die der Leitfaden für den Bewertungsstichtag vorgibt."))
            add("central_measure", "Leitfaden 4", tl("Central measure (median/mean/…) stated", "Lagemaß (Median/Mittelwert/…) angegeben"),
                bool(val.get("central_measure")),
                tl("Say which central measure aggregates the peer multiples.",
                   "Angeben, mit welchem Lagemaß die Multiplikatoren der Vergleichsunternehmen verdichtet werden."))
        if any(m in methods for m in ("dcf", "fte", "idw", "eva")):
            add("net_debt_items", "Leitfaden 5, 6.1.3", tl("Net debt items and date disclosed", "Posten und Stichtag der Nettofinanzverschuldung offengelegt"),
                bool(val.get("net_debt_items")),
                tl("List the items in net debt and their reference date.",
                   "Die Posten der Nettofinanzverschuldung und ihren Stichtag aufführen."))
            add("coc_components", "Leitfaden 6.2.3", tl("Cost of equity components published (base rate, MRP + source, beta + source)",
                                                        "Bestandteile der Eigenkapitalkosten veröffentlicht (Basiszins, MRP + Quelle, Beta + Quelle)"),
                all(val.get(k) is not None for k in ("risk_free", "mrp", "beta")),
                tl("Publish base rate, MRP (with source) and beta.", "Basiszins, Marktrisikoprämie (mit Quelle) und Beta veröffentlichen."))
            add("wacc_weights", "Leitfaden 6.2.4", tl("WACC weights stated (market/book, actual/target)",
                                                      "WACC-Gewichte angegeben (Markt-/Buchwerte, Ist/Ziel)"),
                bool(val.get("weights_basis")) or "fte" in methods or "idw" in methods,
                tl("State the capital weights and their basis.", "Die Kapitalgewichte und ihre Grundlage angeben."))
            add("tv_share", "Leitfaden 6.2.5", tl("Terminal value share of enterprise value shown", "Anteil des Endwerts am Unternehmenswert gezeigt"),
                val.get("tv_share") is not None,
                tl("Show the share of the terminal value in the total value.", "Den Anteil des Endwerts am Gesamtwert zeigen."))
            add("tv_growth_justified", "Leitfaden 6.2.5", tl("Positive terminal growth justified", "Positives Wachstum im Endwert begründet"),
                (val.get("terminal_growth") or 0) <= 0 or bool((val.get("terminal_growth_rationale") or "").strip()),
                tl("Justify the terminal growth rate (e.g. inflation pass-through).",
                   "Die Wachstumsrate im Endwert begründen (z. B. Weitergabe der Inflation)."))
        add("forecast_model", "Grundsätze 3.9", tl("Closed forecast model with ≥2 years", "Geschlossenes Prognosemodell mit ≥2 Jahren"),
            (val.get("forecast_years") or 0) >= 2,
            tl("Build the three-statement forecast with at least two years.",
               "Die Drei-Abschluss-Prognose über mindestens zwei Jahre aufbauen."))

    # recommendation (3.10) — written by the student
    if "recommendation" in spec["required_sections"]:
        add("rec_rating", "DVFA 3.10", tl("Recommendation given by the author", "Empfehlung vom Autor abgegeben"), bool(rec.get("rating")),
            tl("Write your own recommendation (the platform never gives one).",
               "Eine eigene Empfehlung schreiben (die Plattform gibt nie eine)."), 1.5)
        add("rec_type", "DVFA 3.10", tl("Absolute or relative; reference index for relative", "Absolut oder relativ; bei relativ mit Referenzindex"),
            rec.get("type") == "absolute" or (rec.get("type") == "relative" and bool(rec.get("reference_index"))),
            tl("Say whether it is absolute or relative; a relative one names its index.",
               "Angeben, ob sie absolut oder relativ ist; eine relative nennt ihren Index."))
        add("rec_horizon", "DVFA 3.10", tl("Time horizon stated", "Zeithorizont angegeben"), bool(rec.get("horizon_months")),
            tl("State the horizon (e.g. 12 months).", "Den Horizont angeben (z. B. 12 Monate)."))
        add("price_reference", "DVFA 2 / 3.10", tl("Price and date the recommendation refers to", "Kurs und Datum, auf die sich die Empfehlung bezieht"),
            bool(_meta(report, "price_reference")),
            tl("Give the share price and date the valuation refers to.", "Den Aktienkurs und das Datum nennen, auf die sich die Bewertung bezieht."), 0.5)

    total = sum(i["weight"] for i in items)
    passed = sum(i["weight"] for i in items if i["passed"])
    return {"product_type": ptype, "items": items, "score": passed / total if total else 0.0,
            "passed": sum(1 for i in items if i["passed"]), "total": len(items)}
