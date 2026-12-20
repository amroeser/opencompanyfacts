"""Our own topic taxonomy for regulatory publications that matter for filings analysis, with keyword rules.

Rules are case-insensitive regular expressions on title + teaser (EN and DE). Each match adds its weight;
a topic is assigned when the score reaches 1.0. Every assignment stores the rules that fired, so the
classification can be audited and improved. Change RULES_VERSION whenever the rules change.
"""
import re
from dataclasses import dataclass

RULES_VERSION = "2026.11-0"


@dataclass(frozen=True)
class Topic:
    key: str
    name: str
    description: str
    rules: tuple[tuple[str, float], ...]  # (regex, weight)


TOPICS: list[Topic] = [
    Topic("ifrs", "IFRS accounting standards",
          "New and amended IFRS/IAS standards, interpretations, EU endorsement and accounting guidance.",
          ((r"\bIFRS\b", 1), (r"\bIAS\s?\d", 1), (r"\bIASB\b", 1), (r"\bIFRIC\b", 1),
           (r"international financial reporting", 1), (r"accounting standard", 0.6), (r"rechnungslegung", 0.6),
           (r"endorsement", 0.4), (r"financial statements", 0.4), (r"konzernabschluss|jahresabschluss", 0.6))),
    Topic("sustainability", "Sustainability reporting",
          "CSRD, ESRS, ISSB standards, EU taxonomy disclosures, SFDR and related simplification packages.",
          ((r"\bCSRD\b", 1), (r"\bESRS\b", 1), (r"\bISSB\b", 1), (r"\bIFRS S[12]\b", 1), (r"\bSFDR\b", 1),
           (r"sustainability report", 1), (r"sustainability disclosure", 1), (r"nachhaltigkeitsbericht", 1),
           (r"taxonomy regulation|eu taxonomy|taxonomie-?verordnung", 1), (r"\bomnibus\b", 0.6),
           (r"climate[- ]related disclosure", 1), (r"\bESG\b", 0.5), (r"green bond", 0.6), (r"sustainab|nachhaltig", 0.4))),
    Topic("digital_reporting", "ESEF and digital reporting",
          "European Single Electronic Format, XBRL taxonomies, the European Single Access Point and filing formats.",
          ((r"\bESEF\b", 1), (r"\bXBRL\b|\biXBRL\b", 1), (r"digital taxonomy|xbrl taxonomy|reporting taxonomy", 1), (r"single electronic format", 1), (r"\bESAP\b", 1),
           (r"single access point", 1), (r"\bEDGAR\b", 0.6), (r"digital reporting|machine[- ]readable", 0.6))),
    Topic("market_disclosure", "Market abuse and issuer disclosure",
          "Market Abuse Regulation, Transparency Directive, prospectuses, listing rules, major holdings and short selling.",
          ((r"\bMAR\b", 0.8), (r"market abuse|marktmissbrauch", 1), (r"transparency directive|transparenzrichtlinie", 1),
           (r"inside information|insiderinformation|ad[- ]hoc", 1), (r"prospectus|prospekt", 1), (r"listing act", 1),
           (r"major holdings|stimmrechtsmitteilung|voting rights", 1), (r"short selling|leerverk", 1),
           (r"issuer|emittent", 0.4), (r"disclosure", 0.3))),
    Topic("prudential_banks", "Banking prudential rules",
          "Capital, liquidity, supervision and resolution of banks: CRR/CRD, Basel standards, stress tests, Pillar 3.",
          ((r"\bCRR\b|\bCRD\b", 1), (r"basel (iii|3|committee)", 1), (r"capital requirement|eigenmittel|eigenkapitalanforderung", 1),
           (r"\bliquidity\b|liquidität", 0.6), (r"\bSREP\b", 1), (r"stress test", 1), (r"pillar (3|2)", 1),
           (r"\bBRRD\b|\bMREL\b|resolution plan|abwicklung", 1), (r"\bbank(s|ing)?\b|kreditinstitut", 0.5),
           (r"non-performing|\bNPL", 1), (r"supervis|aufsicht", 0.3))),
    Topic("insurance", "Insurance supervision",
          "Solvency II, insurance capital and reporting, risk-free rates, pension funds (IORP).",
          ((r"solvency ii|solvabilität", 1), (r"\binsur(ance|er)s?\b|versicher", 0.8), (r"\bIORP\b|pension fund|pensionsfonds", 1),
           (r"risk[- ]free rate|\bRFR\b", 1), (r"reinsurance|rückversicher", 1), (r"\bORSA\b", 1))),
    Topic("audit_enforcement", "Audit and enforcement",
          "Statutory audit, auditor oversight, enforcement of financial reporting and common enforcement priorities.",
          ((r"\baudit(or|ors|ing)?\b|abschlussprüf|wirtschaftsprüf", 1), (r"enforcement priorit", 1), (r"enforcement", 0.5),
           (r"bilanzkontrolle|\bFREP\b|\bDPR\b", 1), (r"\bPCAOB\b", 1), (r"statutory audit", 1), (r"sanction|bußgeld", 0.3))),
    Topic("sec_reporting", "US SEC reporting and disclosure",
          "SEC rules and guidance on periodic reports, proxy and executive compensation, beneficial ownership, climate and cyber disclosure.",
          ((r"form 10-?k|form 8-?k|form 10-?q|form 20-?f", 1), (r"regulation s-[kx]", 1), (r"\bproxy\b", 0.6),
           (r"executive compensation|clawback", 1), (r"beneficial ownership|schedule 13", 1), (r"cybersecurity disclosure", 1),
           (r"climate disclosure", 1), (r"\bdisclosure\b", 0.5), (r"public compan(y|ies)|registrants?", 0.6), (r"\bSEC\b", 0.3))),
    Topic("tax", "Corporate tax",
          "Corporate taxation affecting reported results: global minimum tax (Pillar Two), tax reporting and German tax law.",
          ((r"pillar two|global minimum tax|mindeststeuer", 1), (r"\bDAC\s?\d", 1), (r"körperschaftsteuer|corporate (income )?tax", 1),
           (r"\bsteuer|\btax(es|ation)?\b", 0.5), (r"country-by-country|länderbezogen", 1))),
    Topic("governance", "Corporate governance and remuneration",
          "Shareholder rights, board and remuneration rules, general meetings, corporate governance codes.",
          ((r"remuneration|vergütung", 0.8), (r"corporate governance", 1), (r"shareholder rights|aktionärsrechte", 1),
           (r"general meeting|hauptversammlung", 1), (r"\bboard\b|aufsichtsrat|vorstand", 0.4), (r"aktiengesetz|\bAktG\b", 1))),
]
BY_KEY = {t.key: t for t in TOPICS}
_COMPILED = [(t.key, [(re.compile(rx, re.I), w, rx) for rx, w in t.rules]) for t in TOPICS]


def classify(title: str, teaser: str | None = None) -> list[tuple[str, float, list[str]]]:
    """Return [(topic_key, score, matched_rules)] for every topic whose score reaches 1.0."""
    text = f"{title} {teaser or ''}"
    out = []
    for key, rules in _COMPILED:
        score, matched = 0.0, []
        for rx, w, src in rules:
            if rx.search(text):
                score += w
                matched.append(src)
        if score >= 1.0:
            out.append((key, round(score, 2), matched))
    return out
