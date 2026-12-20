"""Which regulatory topics apply to a company — our own, deliberately simple and explainable rules.

Inputs we actually have: country, whether the company files ESEF (EU regulated-market issuer), whether it
publishes reports we collect from German issuer websites, whether it files with the SEC (CIK), and whether its
financial statements look like a bank's or an insurer's (line items present) or its name says so.
We have no headcount or turnover thresholds, so CSRD applicability is a proxy: listed on an EU/EEA regulated
market => in scope (true for large listed issuers; small listed companies may have later phase-in dates).
Every rule returns a human-readable reason so students can check it."""
import re

EEA = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV", "LT", "LU", "MT", "NL",
       "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO"}
BANK_NAME = re.compile(r"\b(bank|banca|banco|banque|bancorp|bankshares|sparkasse|kreditinstitut|landesbank)\b", re.I)
INSURER_NAME = re.compile(r"\b(insurance|assurance|assicurazioni|versicherung|re(insurance)?\b|allianz|munich re|hannover r[uü]ck|talanx|axa|aegon|generali|mapfre|ageas|nn group|zurich insurance)", re.I)
BANK_ITEMS = ("net_interest_income", "interest_income", "loans_to_customers", "deposits_from_customers", "loans_and_advances_to_customers")
INSURER_ITEMS = ("insurance_revenue", "insurance_service_result", "insurance_contract_liabilities")


def profile(conn, company_id: str) -> dict:
    c = conn.execute(
        """select c.id::text, c.name, c.country_code, c.cik,
                  exists(select 1 from filings f join sources s on s.id = f.source_id where f.company_id = c.id and s.key = 'xbrl_org_esef') as esef,
                  exists(select 1 from filings f join sources s on s.id = f.source_id where f.company_id = c.id and s.key in ('de_issuer_ir', 'eu_issuer_ir')) as issuer_ir,
                  exists(select 1 from filings f join sources s on s.id = f.source_id where f.company_id = c.id and s.key = 'sec_edgar') as sec_filings,
                  exists(select 1 from financial_values v where v.company_id = c.id and v.line_item_code = any(%s)) as bank_items,
                  exists(select 1 from financial_values v where v.company_id = c.id and v.line_item_code = any(%s)) as insurer_items
           from companies c where c.id = %s""",
        (list(BANK_ITEMS), list(INSURER_ITEMS), company_id)).fetchone()
    cc = c["country_code"]
    return {
        "country_code": cc,
        "eea": cc in EEA,
        "eu_listed": bool(c["esef"] or (c["issuer_ir"] and cc in EEA)),
        "us_filer": bool(c["cik"] or c["sec_filings"]),
        "bank": bool(c["bank_items"] or BANK_NAME.search(c["name"] or "")),
        "insurer": bool(c["insurer_items"] or INSURER_NAME.search(c["name"] or "")),
        "evidence": {"files_esef": c["esef"], "issuer_website_reports": c["issuer_ir"], "sec_cik": c["cik"],
                     "bank_line_items": c["bank_items"], "insurer_line_items": c["insurer_items"]},
    }


def applicable(p: dict) -> list[dict]:
    """[{topic, jurisdictions, reasons}] for a company profile."""
    out: dict[str, dict] = {}

    def add(topic: str, juris: list[str], reason: str) -> None:
        e = out.setdefault(topic, {"topic": topic, "jurisdictions": [], "reasons": []})
        for j in juris:
            if j not in e["jurisdictions"]:
                e["jurisdictions"].append(j)
        e["reasons"].append(reason)

    if p["eu_listed"]:
        local = ["DE"] if p["country_code"] == "DE" else []
        add("ifrs", ["INT", "EU"], "Listed on an EU/EEA regulated market: consolidated accounts under EU-endorsed IFRS.")
        add("digital_reporting", ["EU"], "EU regulated-market issuer: annual financial report in ESEF (iXBRL).")
        add("market_disclosure", ["EU", *local], "Securities admitted to an EU regulated market: MAR and Transparency Directive apply.")
        add("sustainability", ["EU", "INT", *local], "Listed EU/EEA issuer: in CSRD scope (proxy — we have no headcount/turnover to check thresholds and phase-in).")
        add("audit_enforcement", ["EU", *local], "Public-interest entity: statutory audit rules and financial-reporting enforcement apply.")
        add("governance", ["EU", *local], "Listed company: shareholder-rights and remuneration-report rules apply.")
    if p["country_code"] == "DE":
        add("tax", ["DE"], "German company: German corporate tax law and the minimum-tax act apply.")
    if p["us_filer"]:
        add("sec_reporting", ["US"], "Files with the SEC (CIK on record): SEC disclosure rules apply.")
        add("audit_enforcement", ["US"], "SEC registrant: auditor under PCAOB oversight.")
        add("digital_reporting", ["US"], "SEC registrant: filings in EDGAR with inline XBRL.")
        if not p["eu_listed"]:
            add("ifrs", ["INT"], "SEC filer: IFRS news is relevant only if it reports under IFRS (foreign private issuer); check its 20-F.")
    if p["bank"]:
        add("prudential_banks", ["INT", "EU" if p["eea"] else "INT", *(["DE"] if p["country_code"] == "DE" else [])],
            "Bank (bank line items or name): capital, liquidity and supervision rules apply.")
    if p["insurer"]:
        add("insurance", ["EU" if p["eea"] else "INT"], "Insurer (insurance line items or name): Solvency II / insurance supervision applies.")
    return list(out.values())
