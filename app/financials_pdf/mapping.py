"""Printed statement labels (English and German) -> standardised line-item codes.

Order matters: the first pattern that matches a row wins for that code, and each code is taken
from the first matching row of its statement (statements list totals after their components, so
patterns are anchored to avoid sub-lines like "Total equity and liabilities" matching "total equity").
Codes not present in line_item_definitions at run time are skipped (owns the template).
"""
from __future__ import annotations

import re

# (statement, code, pattern, per_share)
RULES: list[tuple[str, str, str, bool]] = [
    # income statement
    ("IS", "revenue", r"^(net )?revenues?$|^total revenues?$|^net sales$|^sales$|^umsatzerlöse$|^umsatz$|^sales revenues?$|^revenue from property letting$|^erlöse aus (mieten und pachten|vermietung( und verpachtung)?)$", False),
    # banks and insurers: no separate template; their PDF lines map to the IFRS-derived x_ codes that
    # the XBRL extraction already uses, so banks and insurers compare across both sources
    ("IS", "x_insurance_revenue", r"^insurance revenue$|^versicherungsumsatz$|^insurance revenue \(.+\)$", False),
    ("IS", "x_insurance_service_result", r"^insurance service result$|^versicherungstechnisches ergebnis$", False),
    ("IS", "x_interest_revenue_expense", r"^net interest income$|^zinsüberschuss$|^net interest (income|result)( and similar income)?$", False),
    ("IS", "x_fee_and_commission_income_expense", r"^net (fee and )?commission income$|^provisionsüberschuss$|^net fees? and commissions?$", False),
    ("IS", "cost_of_sales", r"^cost of (sales|goods sold|revenue)$|^herstellungskosten der zur erzielung der umsatzerlöse erbrachten leistungen$", False),
    ("IS", "gross_profit", r"^gross profit( in relation to revenue)?$|^bruttoergebnis vom umsatz$|^gross (result|margin)$", False),
    ("IS", "research_development", r"^research and development (expenses|costs)$|^forschungs- und entwicklungskosten$", False),
    ("IS", "operating_income", r"^operating (profit|income|result)( \(ebit\))?$|^(profit \(loss\) from operations|income from operations)( \(ebit\))?$|^ebit$|^earnings before interest and taxes( \(ebit\))?$|^ergebnis der betriebstätigkeit( \(ebit\))?$|^betriebsergebnis( \(ebit\))?$|^operatives ergebnis( \(ebit\))?$|^ergebnis vor zinsen und steuern( \(ebit\))?$|^ebit \(operating (result|profit)\)$|^ergebnis (aus fortgeführten aktivitäten )?vor zinsergebnis und (ertrag)?steuern( \(ebit\))?$", False),
    ("IS", "distribution_costs", r"^vertriebskosten$|^selling (expenses|costs)$|^distribution costs$|^selling and distribution (expenses|costs)$|^marketing and selling expenses$|^distribution expenses$|^selling and marketing expenses$", False),
    ("IS", "administrative_expense", r"^(allgemeine )?verwaltungskosten$|^(general )?administrative (expenses|costs)$|^general and administrative (expenses|costs)$", False),
    ("IS", "other_operating_income", r"^sonstige betriebliche erträge$|^other operating income$", False),
    ("IS", "other_operating_expense", r"^sonstige betriebliche aufwendungen$|^other operating expenses?$", False),
    ("IS", "share_of_associates", r"^(erträge/aufwendungen|ergebnis|erträge) aus (at[- ]equity|nach der equity-methode) (bilanzierten|bewerteten|einbezogenen) (unternehmen|beteiligungen|finanzanlagen)$|^share of (profit|result|income|profit or loss) (of|from) (associates|equity[- ]accounted (investments|investees)).*$|^result from equity[- ]accounted investments$|^share of (the )?(profit|result|income|profit or loss) (of|from) (associates|equity[- ]accounted (investments|investees|companies)).*$|^result from equity[- ]accounted investments$", False),
    ("IS", "finance_income", r"^finanzerträge$|^finance income$|^financial income$|^finanzertrag$", False),
    ("IS", "finance_costs", r"^finanzaufwendungen$|^finance (costs|expenses?)$|^financial expenses?$|^finanzaufwand$", False),
    ("IS", "net_finance", r"^finanzergebnis$|^financial result$|^net financial (result|income|expenses?)$|^net finance (costs|income)$", False),
    ("IS", "interest_income", r"^interest income$|^zinserträge$", False),
    ("IS", "interest_expense", r"^interest expenses?$|^zinsaufwendungen$", False),
    ("IS", "profit_before_tax", r"^(profit|income|earnings)( \(loss\))? (from continuing operations )?before (income )?taxes$|^ergebnis vor ertragsteuern$|^income from continuing operations before income taxes$|^profit \(loss\) from continuing operations before income taxes$|^ergebnis vor steuern( \(ebt\))?$|^earnings before taxes( \(ebt\))?$|^profit before (income )?tax(es)?$|^ergebnis der gewöhnlichen geschäftstätigkeit$|^earnings before tax(es)?$|^profit/loss before tax(es)?$|^profit \(loss\) before income taxes$", False),
    ("IS", "income_tax", r"^income tax(es| expenses?)?$|^taxes on income$|^steuern vom einkommen und vom ertrag$|^ertragsteuern$|^steuern$|^steuern vom einkommen und ertrag$|^income tax expense$|^income taxes?$|^income tax (income/expense|expense/income|expense \(income\))$|^taxes on income$", False),
    ("IS", "profit_continuing", r"^(income|profit \(loss\)) from continuing operations$|^ergebnis nach steuern aus fortgeführtem geschäft$", False),
    ("IS", "net_income", r"^net (income|profit)( \(loss\))?$|^profit( \(loss\))?( for the (period|year))?$|^profit \(loss\) for the period$|^income after (income )?taxes$|^ergebnis nach steuern$|^(konzern)?jahresergebnis$|^periodenergebnis$|^period result$|^net profit ?/ ?loss$|^ergebnis der periode$|^(konzern)?jahres(fehlbetrag|überschuss) ?/ ?-?(überschuss|fehlbetrag)( des konzerns)?$|^konzernergebnis$|^(konzern)?jahresüberschuss( \(-fehlbetrag\))?$|^(konzern)?jahresüberschuss ?/ ?(konzern)?jahresfehlbetrag( \([–−-]\))?$|^konzern(jahres)?überschuss ?(/ ?-?fehlbetrag|\(-fehlbetrag\))?$|^net income for the (year|period)$|^profit after tax(es)?$|^(group )?net profit( for the year)?$|^ergebnis nach ertragsteuern$|^earnings after tax(es)?$|^consolidated net (profit|income)( for the (period|year))?$|^profit/loss after tax(es)?$|^net profit for the (period|year)$", False),
    ("IS", "net_income_nci", r"^(thereof )?(profit|net income|income)?( \(loss\))? ?attributable to non-?controlling interests?$|^(thereof )?profit attributable to non-controlling interests$|^auf nicht beherrschende anteile entfallend$|^non-controlling interests$|^(davon )?anteile anderer gesellschafter$|^(davon )?nicht beherrschende anteile$|^(davon )?minderheitsanteile$|^(davon )?auf nicht beherrschende anteile entfallendes ergebnis$", False),
    ("IS", "net_income_parent", r"(attributable|entfallend).*(shareholders|stockholders|owners|aktionäre)|^shareholders of .+ ag$|^thereof share of the net profit attributable to .*shareholders|^(davon )?aktionäre(n)? der .+$|^(davon )?anteilseigner(n)? der .+$|^(of which attributable to )?[\w .&-]+ (ag|se|plc|nv|n\.v\.) shareholders$", False),
    ("IS", "eps_basic", r"^(basic )?earnings per share( \(basic\))?( \(in (€|euro)\))?$|^basic earnings per share \(in euro\) attributable to shareholders|^ergebnis je aktie \(€\)$|^net income$|^ergebnis je aktie\b.*(unverwässert|\(in eur\)|\(eur\)|in €)|^unverwässertes(/verwässertes)? ergebnis je aktie|^ergebnis je aktie$|^(unverwässertes )?ergebnis pro aktie\b|^basic earnings per share$|^basic(/diluted)? earnings per (ordinary )?share\b", True),
    ("IS", "eps_diluted", r"^diluted earnings per share|^verwässertes ergebnis je aktie", True),
    # balance sheet
    ("BS", "cash", r"^cash and cash equivalents$|^zahlungsmittel und zahlungsmitteläquivalente$|^flüssige mittel$|^zahlungsmittel$|^cash and cash equivalents and short-term investments$", False),
    ("BS", "inventories", r"^inventories$|^vorräte$", False),
    ("BS", "trade_receivables", r"^trade (and other )?receivables$|^forderungen aus lieferungen und leistungen$", False),
    ("BS", "goodwill", r"^goodwill$|^geschäfts- oder firmenwert$", False),
    ("BS", "ppe", r"^property, plant and equipment$|^sachanlagen$", False),
    ("BS", "total_current_assets", r"^total current assets$|^current assets$|^kurzfristige vermögenswerte$|^summe kurzfristige(r)? vermögenswerte$|^kurzfristiges vermögen$|^umlaufvermögen$", False),
    ("BS", "total_noncurrent_assets", r"^total non-current assets$|^non-current assets$|^langfristige vermögenswerte$|^summe langfristige(r)? vermögenswerte$|^langfristiges vermögen$|^anlagevermögen$", False),
    ("BS", "x_loans_and_advances_to_customers", r"^loans and advances to customers$|^forderungen an kunden$|^loans to customers$", False),
    ("BS", "x_deposits_from_customers", r"^deposits from customers$|^verbindlichkeiten gegenüber kunden$|^customer deposits$|^deposits$", False),
    ("BS", "x_insurance_contracts_issued_that_are_liabilities", r"^insurance contract liabilities$|^insurance contracts? (issued )?(that are )?liabilities$|^versicherungsvertragsverbindlichkeiten$|^liabilities (for|from) insurance contracts( issued)?$", False),
    ("BS", "total_assets", r"^total assets$|^gesamtvermögen$|^summe (der )?aktiva$|^bilanzsumme$|^balance sheet total$|^summe (der )?vermögenswerte$|^summe vermögen$|^aktiva,? (gesamt|insgesamt)$", False),
    ("BS", "trade_payables", r"^trade payables$|^verbindlichkeiten aus lieferungen und leistungen$", False),
    ("BS", "total_current_liabilities", r"^total current liabilities$|^kurzfristiges fremdkapital$|^summe kurzfristige(r)? (schulden|verbindlichkeiten)$|^kurzfristige (schulden|verbindlichkeiten)$|^current liabilities$", False),
    ("BS", "total_noncurrent_liabilities", r"^total non-current liabilities$|^langfristiges fremdkapital$|^summe langfristige(r)? (schulden|verbindlichkeiten)$|^langfristige (schulden|verbindlichkeiten)$|^non-current liabilities$", False),
    ("BS", "total_liabilities", r"^total liabilities$|^summe schulden$", False),
    ("BS", "equity_parent", r"^(total )?equity attributable to (the )?(shareholders|owners|stockholders|equity holders)|^(summe )?eigenkapital der aktionäre|^(auf die )?(aktionäre|anteilseigner) .*entfallende(s)? eigenkapital$|^eigenkapital der anteilseigner|^den .*(aktionären|anteilseignern|gesellschaftern)\b.* ?(zurechenbares|zuzurechnendes|zustehendes) eigenkapital$|^total (shareholders' )?equity (attributable to shareholders )?of .+ (ag|se|group)$", False),
    ("BS", "nci", r"^non-controlling interests$|^nicht beherrschende anteile$", False),
    ("BS", "total_equity", r"^total (shareholders['´’]? )?equity$|^shareholders' equity$|^eigenkapital$|^equity$|^summe eigenkapital$|^eigenkapital gesamt$|^konzerneigenkapital$|^eigenkapital einschließlich anteilen? ohne beherrschenden einfluss$", False),
    ("BS", "total_equity_and_liabilities", r"^total (shareholders['´’]? )?(equity and liabilities|liabilities and (shareholders' )?equity)$|^gesamtkapital$|^summe (der )?passiva$|^passiva,? (gesamt|insgesamt)$|^summe (des )?eigenkapital(s)?,? (und )?(der )?(schulden|verbindlichkeiten)( und (der )?rückstellungen)?$|^total equity, liabilities and provisions$|^summe (der )?(schulden|verbindlichkeiten) und (des )?eigenkapital(s)?$", False),
    # cash flow
    ("CF", "cf_depreciation_amortisation", r"^(depreciation and amortization|amortization, depreciation and impairments|depreciation and amortization/impairments)$|^abschreibungen auf immaterielle vermögenswerte und sachanlagen$|^abschreibungen( und wertminderungen| und wertaufholungen)?( auf .+)?$|^depreciation, amortisation and impairment( losses)?$|^depreciation and amortisation$|^depreciation(,| and) amorti[sz]ation( and impairment( losses)?)?( of .+)?$|^depreciation, amorti[sz]ation and impairment( losses)?( of .+)?$", False),
    ("CF", "operating_cash_flow", r"^(net )?cash( flows?)? (provided by|from|generated from|from \(used in\)|provided by \(used in\))( operating activities)?( – continuing and discontinued operations)?$|^cash flows? from operating activities( – continuing and discontinued operations)?$|^net cash flow provided by operating activities$|^net cash (provided by \(used in\)|from) operating activities$|^cashflow aus betrieblicher tätigkeit$|^cash[- ]?flow aus (der )?((laufenden|operativen|betrieblichen) )?(geschäftstätigkeit|tätigkeit)$|^mittel(zu|ab)fluss aus (der )?(laufenden|operativen|betrieblichen) (geschäfts)?tätigkeit$|^cashflow aus laufender geschäftstätigkeit$|^net cash (\(used in\) )?(from|used in|provided by|generated by|generated from)( \(used in\))? operating activities$|^cash (inflow|outflow|inflow/outflow|outflow/inflow|flows?) (from|in|used in) operating activities$|^cash flows? (from|used in) operating activities$|^(operativen |laufenden |betrieblichen )?geschäftstätigkeit$", False),
    ("CF", "capex", r"^(additions to|payments for the acquisition of|purchases? of|investments? in) (intangible assets and )?property, plant and equipment( and intangible assets| and other intangible assets)?|^auszahlungen für (immaterielle vermögenswerte und )?sachanlagen|^auszahlungen für (investitionen in )?(das )?sachanlagevermögen|^investitionen in (immaterielle vermögenswerte und )?sachanlagen|^auszahlungen für investitionen in (immaterielle vermögenswerte|sachanlagen)|^(investments?|capital expenditure) (in|on) (property, plant and equipment|intangible assets and property, plant and equipment)|^purchase of property, plant and equipment", False),
    ("CF", "investing_cash_flow", r"^(net )?cash( flows?)? (used in|from|provided by \(used in\)|from \(used in\)) investing activities( – continuing and discontinued operations)?$|^cash flows? from investing activities( – continuing and discontinued operations)?$|^cashflow aus investitionstätigkeit$|^cash[- ]?flow aus (der )?investitionstätigkeit$|^mittel(zu|ab)fluss aus (der )?investitionstätigkeit$|^net cash (\(used in\) )?(from|used in|provided by|generated by|generated from)( \(used in\))? investing activities$|^cash (inflow|outflow|inflow/outflow|outflow/inflow|flows?) (from|in|used in) investing activities$|^cash flows? (from|used in) investing activities$|^investitionstätigkeit$", False),
    ("CF", "dividends_paid", r"^dividends? paid( to shareholders of .+)?$|^dividend payments$|^gezahlte dividenden$|^(an (die )?(aktionäre|gesellschafter) )?(gezahlte|ausgezahlte|ausgeschüttete) dividenden?|^dividendenzahlungen?( an .+)?$|^dividendenausschüttungen?( an .+)?$|^dividends? paid to (shareholders|owners)( of .+)?$|^payments? \(dividend\) to shareholders", False),
    ("CF", "financing_cash_flow", r"^(net )?cash( flows?)? (used in|from|provided by \(used in\)|from \(used in\)) financing activities( – continuing and discontinued operations)?$|^cash flows? from financing activities( – continuing and discontinued operations)?$|^cashflow aus finanzierungstätigkeit$|^cash[- ]?flow aus (der )?finanzierungstätigkeit$|^mittel(zu|ab)fluss aus (der )?finanzierungstätigkeit$|^net cash (\(used in\) )?(from|used in|provided by|generated by|generated from)( \(used in\))? financing activities$|^cash (inflow|outflow|inflow/outflow|outflow/inflow|flows?) (from|in|used in) financing activities$|^cash flows? (from|used in) financing activities$|^finanzierungstätigkeit$", False),
    # 2026-12 fallbacks, after every rule above (a label the rules above match keeps its code): German wordings of the
    # group result, the owners' share, EBIT, EBITDA and nature-of-expense depreciation that left the multiples without
    # inputs (Fraport "Konzern-Ergebnis", KION "davon auf die Aktionäre der KION GROUP AG entfallend")
    ("IS", "net_income", r"^konzern-ergebnis$|^konzern-jahresergebnis$|^konzernergebnis nach steuern$", False),
    # (a "davon" / "auf" / article in front: "Gesellschafter entfallend" alone is the end of a wrapped minority label, Hypoport)
    ("IS", "net_income_parent", r"^(?!.*(?:nicht|non-controlling|minderheit|minority|andere))(?:davon (?:gewinnanteil |ergebnisanteil |anteil )?(?:auf )?(?:die |den )?|auf (?:die |den )?)"
                                r"(?:aktionär(?:inn)?en|aktionäre|anteilseigner(?:n)?|gesellschafter(?:n)?|eigentümer(?:n)?)\b.*(?:entfallend|zuzurechnen|zustehend|der .+ (?:ag|se|kgaa)$)|"
                                r"^(?!.*(?:nicht|non-controlling|minderheit|minority|andere))(?:den|die) (?:aktionär(?:inn)?en|aktionären|anteilseignern|gesellschaftern|eigentümern) .*(?:zuzurechnende?s?|zustehende?s?) (?:konzern)?(?:ergebnis|jahresergebnis|periodenergebnis)$", False),
    ("IS", "operating_income", r"^ergebnis vor zinsen und ertragsteuern( \(ebit\))?$|^betriebliches ergebnis( \(ebit\))?$", False),
    ("IS", "ebitda", r"^ebitda( \(.{0,40}\))?$", False),
    ("IS", "depreciation_amortisation", r"^abschreibungen( und wertminderungen)?( auf (immaterielle vermögenswerte und sachanlagen|sachanlagen und immaterielle vermögenswerte))?$|"
                                        r"^depreciation(,| and) amorti[sz]ation( and impairment( losses)?)?$", False),
    ("IS", "cost_of_sales", r"^umsatzkosten$|^kosten der umgesetzten leistungen$", False),
    ("IS", "net_income_nci", r"^(?:davon )?(?:gewinnanteil |ergebnisanteil )?(?:auf )?nicht[- ]beherrschende?n? anteile?(?:inhaber)?( entfallend)?$|"
                             r"^ergebnisanteil nicht beherrschender anteilsinhaber$", False),
]

# Earnings per share in any wording the rules above miss ("Unverwässertes und verwässertes Ergebnis je Aktie",
# "Basic and diluted earnings per share", "Ergebnis je 10-€-Aktie in € unverwässert"): the total EPS only, never a
# continuing/discontinued part, a share class, a dividend or a share count
EPS_ROW = re.compile(r"earnings per (?:ordinary |common )?share|ergebnis je (?:\S+[- ])?aktie|ergebnis pro aktie|(?:income|result|loss) per share")
EPS_NOT = re.compile(r"continu|fortgeführt|fortzuführend|aufgegeben|discontinued|dividend|weighted|gewichtet|anzahl|number|denominator|"
                     r"vorzugsaktie|stammaktie|preference|preferred|vorschlag|proposed")
EPS_PARTS = re.compile(r"^(?:unverwässert|verwässert|basic|diluted|undiluted)\b")


def eps_code(lab: str, sec: str) -> str | None:
    """eps_basic or eps_diluted for an EPS row (normalised label and section), None for any other row. A row named
    both basic and diluted is the basic EPS (derive_inputs uses it for both)."""
    if EPS_NOT.search(lab) or EPS_NOT.search(sec) and not EPS_ROW.search(lab):
        return None
    if not EPS_ROW.search(lab) and not (EPS_PARTS.match(lab) and EPS_ROW.search(sec)):
        return None  # "Unverwässert (in €)" counts only under an EPS heading
    basic = re.search(r"unverwässert|undiluted|basic|\(un-?\)", lab)
    diluted = re.search(r"verwässert|diluted", lab.replace("unverwässert", "").replace("undiluted", ""))
    return "eps_diluted" if diluted and not basic else "eps_basic"

# outflows that the standardised template stores as positive amounts (as IFRS concepts do)
ABS_CODES = {"income_tax", "capex", "dividends_paid", "cost_of_sales", "research_development", "interest_expense",
             "distribution_costs", "administrative_expense", "other_operating_expense", "finance_costs",
             "depreciation_amortisation", "raw_materials_used", "employee_benefits_expense", "capex_intangibles", "lease_payments", "interest_paid", "income_taxes_paid"}


def norm(label: str) -> str:
    s = label.lower().replace("’", "'").replace("´", "'")
    s = re.sub(r"\s+", " ", s).strip(" .:")
    return s


def match(statement: str, label: str, section: str = "") -> tuple[str, bool, float] | None:
    """Return (code, per_share, confidence) for a printed label, or None."""
    lab = norm(label)
    sec = norm(section)
    for st, code, pattern, per_share in RULES:
        if st != statement:
            continue
        if code == "eps_basic" and lab == "net income" and "basic earnings per share" not in sec:
            continue  # "Net income" counts as EPS only under the "Basic earnings per share" heading
        if code == "net_income" and ("earnings per share" in sec or "ergebnis je aktie" in sec):
            continue
        if code == "net_income_parent" and ("per share" in lab or "je aktie" in lab):
            continue
        if code == "net_income_parent" and re.search(r"other shareholders|non-controlling|minorit|nicht[- ]beherrsch|anderen? gesellschafter", lab):
            continue  # "Net income attributable to other shareholders" is the minority share (DBAG 2021)
        if code == "net_income_parent" and sec.startswith("attributable to") and lab.startswith("shareholders"):
            return code, per_share, 0.85
        if re.search(pattern, lab):
            exact = pattern.startswith("^") and pattern.endswith("$")
            return code, per_share, 0.9 if exact else 0.8
    if statement == "IS" and (code := eps_code(lab, sec)):
        return code, True, 0.8
    return None
