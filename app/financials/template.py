"""Standardised line-item template (industrial), mapping version 2026.11-1.

Two layers:
1. CORE: curated items with stable codes (kept from mapping 2026.11-0 for backwards compatibility),
   each mapped to IFRS concepts in priority order.
2. AUTO: every other IFRS concept that an issuer reports without dimensions becomes its own line item
   (code = snake_case of the concept, label = IFRS standard label). The template is therefore the open
   IFRS taxonomy itself, organised by statement; nothing is hidden or renamed silently.
Derived items (EBITDA, free cash flow, net debt, ...) are formulas over core items.
"""
import re

MAPPING_VERSION = "2026.11-1"

# code, label, statement, depth, parent, unit_kind, [concepts]
CORE: list[tuple[str, str, str, int, str | None, str, list[str]]] = [
    # income statement
    ("revenue", "Revenue", "IS", 0, None, "monetary", ["Revenue", "RevenueFromContractsWithCustomers"]),
    ("cost_of_sales", "Cost of sales", "IS", 1, "revenue", "monetary", ["CostOfSales"]),
    ("gross_profit", "Gross profit", "IS", 0, None, "monetary", ["GrossProfit"]),
    ("research_development", "Research and development expense", "IS", 1, "operating_income", "monetary", ["ResearchAndDevelopmentExpense"]),
    ("selling_general_admin", "Selling, general and administrative expense", "IS", 1, "operating_income", "monetary", ["SellingGeneralAndAdministrativeExpense"]),
    ("distribution_costs", "Distribution costs", "IS", 1, "operating_income", "monetary", ["DistributionCosts"]),
    ("administrative_expense", "Administrative expense", "IS", 1, "operating_income", "monetary", ["AdministrativeExpense"]),
    ("other_operating_income", "Other operating income", "IS", 1, "operating_income", "monetary", ["OtherOperatingIncome", "OtherIncome"]),
    ("other_operating_expense", "Other operating expense", "IS", 1, "operating_income", "monetary", ["OtherExpenseByFunction", "OtherOperatingExpense", "OtherExpense"]),
    ("employee_benefits_expense", "Employee benefits expense", "IS", 1, "operating_income", "monetary", ["EmployeeBenefitsExpense"]),
    ("raw_materials_used", "Raw materials and consumables used", "IS", 1, "operating_income", "monetary", ["RawMaterialsAndConsumablesUsed"]),
    ("depreciation_amortisation", "Depreciation and amortisation", "IS", 1, "operating_income", "monetary",
     ["DepreciationAndAmortisationExpense", "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss"]),
    ("impairment_loss", "Impairment loss recognised in profit or loss", "IS", 1, "operating_income", "monetary", ["ImpairmentLossRecognisedInProfitOrLoss"]),
    ("operating_income", "Operating profit", "IS", 0, None, "monetary", ["ProfitLossFromOperatingActivities"]),
    ("finance_income", "Finance income", "IS", 1, "net_finance", "monetary", ["FinanceIncome"]),
    ("finance_costs", "Finance costs", "IS", 1, "net_finance", "monetary", ["FinanceCosts"]),
    ("net_finance", "Net finance income (cost)", "IS", 0, None, "monetary", ["FinanceIncomeCost"]),
    ("interest_expense", "Interest expense", "IS", 2, "finance_costs", "monetary", ["InterestExpense"]),
    ("interest_income", "Interest income", "IS", 2, "finance_income", "monetary", ["InterestRevenueCalculatedUsingEffectiveInterestMethod", "InterestIncome"]),
    ("share_of_associates", "Share of profit of associates and joint ventures", "IS", 0, None, "monetary",
     ["ShareOfProfitLossOfAssociatesAndJointVenturesAccountedForUsingEquityMethod"]),
    ("profit_before_tax", "Profit before tax", "IS", 0, None, "monetary", ["ProfitLossBeforeTax"]),
    ("income_tax", "Income tax expense", "IS", 1, "profit_before_tax", "monetary", ["IncomeTaxExpenseContinuingOperations"]),
    ("profit_continuing", "Profit from continuing operations", "IS", 0, None, "monetary", ["ProfitLossFromContinuingOperations"]),
    ("profit_discontinued", "Profit from discontinued operations", "IS", 0, None, "monetary", ["ProfitLossFromDiscontinuedOperations"]),
    ("net_income", "Net income", "IS", 0, None, "monetary", ["ProfitLoss"]),
    ("net_income_parent", "Attributable to owners of the parent", "IS", 1, "net_income", "monetary", ["ProfitLossAttributableToOwnersOfParent"]),
    ("net_income_nci", "Attributable to non-controlling interests", "IS", 1, "net_income", "monetary", ["ProfitLossAttributableToNoncontrollingInterests"]),
    ("eps_basic", "Earnings per share, basic", "IS", 0, None, "per_share", ["BasicEarningsLossPerShare"]),
    ("eps_diluted", "Earnings per share, diluted", "IS", 0, None, "per_share", ["DilutedEarningsLossPerShare"]),
    ("shares_weighted_basic", "Weighted average shares, basic", "IS", 0, None, "shares", ["WeightedAverageShares"]),
    ("shares_weighted_diluted", "Weighted average shares, diluted", "IS", 0, None, "shares", ["AdjustedWeightedAverageShares"]),
    # comprehensive income
    ("other_comprehensive_income", "Other comprehensive income", "CI", 0, None, "monetary", ["OtherComprehensiveIncome"]),
    ("total_comprehensive_income", "Total comprehensive income", "CI", 0, None, "monetary", ["ComprehensiveIncome"]),
    ("total_comprehensive_income_parent", "Attributable to owners of the parent", "CI", 1, "total_comprehensive_income", "monetary", ["ComprehensiveIncomeAttributableToOwnersOfParent"]),
    # balance sheet: assets
    ("ppe", "Property, plant and equipment", "BS", 1, "total_noncurrent_assets", "monetary", ["PropertyPlantAndEquipment"]),
    ("right_of_use_assets", "Right-of-use assets", "BS", 1, "total_noncurrent_assets", "monetary", ["RightofuseAssets"]),
    ("goodwill", "Goodwill", "BS", 1, "total_noncurrent_assets", "monetary", ["Goodwill"]),
    ("intangible_assets", "Intangible assets other than goodwill", "BS", 1, "total_noncurrent_assets", "monetary", ["IntangibleAssetsOtherThanGoodwill"]),
    ("intangibles_and_goodwill", "Intangible assets and goodwill", "BS", 1, "total_noncurrent_assets", "monetary", ["IntangibleAssetsAndGoodwill"]),
    ("investment_property", "Investment property", "BS", 1, "total_noncurrent_assets", "monetary", ["InvestmentProperty"]),
    ("equity_method_investments", "Investments accounted for using the equity method", "BS", 1, "total_noncurrent_assets", "monetary", ["InvestmentsAccountedForUsingEquityMethod"]),
    ("deferred_tax_assets", "Deferred tax assets", "BS", 1, "total_noncurrent_assets", "monetary", ["DeferredTaxAssets"]),
    ("other_noncurrent_financial_assets", "Other non-current financial assets", "BS", 1, "total_noncurrent_assets", "monetary", ["OtherNoncurrentFinancialAssets", "NoncurrentFinancialAssets"]),
    ("total_noncurrent_assets", "Total non-current assets", "BS", 0, "total_assets", "monetary", ["NoncurrentAssets"]),
    ("inventories", "Inventories", "BS", 1, "total_current_assets", "monetary", ["Inventories", "CurrentInventoriesHeld"]),
    ("trade_receivables", "Trade and other receivables", "BS", 1, "total_current_assets", "monetary", ["TradeAndOtherCurrentReceivables", "CurrentTradeReceivables"]),
    ("contract_assets", "Contract assets", "BS", 1, "total_current_assets", "monetary", ["CurrentContractAssets", "ContractAssets"]),
    ("current_tax_assets", "Current tax assets", "BS", 1, "total_current_assets", "monetary", ["CurrentTaxAssetsCurrent", "CurrentTaxAssets"]),
    ("other_current_financial_assets", "Other current financial assets", "BS", 1, "total_current_assets", "monetary", ["OtherCurrentFinancialAssets", "CurrentFinancialAssets"]),
    ("cash", "Cash and cash equivalents", "BS", 1, "total_current_assets", "monetary", ["CashAndCashEquivalents"]),
    ("assets_held_for_sale", "Assets held for sale", "BS", 1, "total_current_assets", "monetary",
     ["NoncurrentAssetsOrDisposalGroupsClassifiedAsHeldForSaleOrAsHeldForDistributionToOwners"]),
    ("total_current_assets", "Total current assets", "BS", 0, "total_assets", "monetary", ["CurrentAssets"]),
    ("total_assets", "Total assets", "BS", 0, None, "monetary", ["Assets"]),
    # balance sheet: equity
    ("share_capital", "Issued capital", "BS", 1, "equity_parent", "monetary", ["IssuedCapital"]),
    ("share_premium", "Share premium", "BS", 1, "equity_parent", "monetary", ["SharePremium"]),
    ("retained_earnings", "Retained earnings", "BS", 1, "equity_parent", "monetary", ["RetainedEarnings"]),
    ("treasury_shares", "Treasury shares", "BS", 1, "equity_parent", "monetary", ["TreasuryShares"]),
    ("other_reserves", "Other reserves", "BS", 1, "equity_parent", "monetary", ["OtherReserves"]),
    ("equity_parent", "Equity attributable to owners of the parent", "BS", 0, "total_equity", "monetary", ["EquityAttributableToOwnersOfParent"]),
    ("nci", "Non-controlling interests", "BS", 0, "total_equity", "monetary", ["NoncontrollingInterests"]),
    ("total_equity", "Total equity", "BS", 0, None, "monetary", ["Equity"]),
    # balance sheet: liabilities
    ("noncurrent_borrowings", "Non-current borrowings", "BS", 1, "total_noncurrent_liabilities", "monetary", ["NoncurrentBorrowings", "LongtermBorrowings"]),
    ("noncurrent_lease_liabilities", "Non-current lease liabilities", "BS", 1, "total_noncurrent_liabilities", "monetary", ["NoncurrentLeaseLiabilities"]),
    ("noncurrent_provisions", "Non-current provisions", "BS", 1, "total_noncurrent_liabilities", "monetary", ["NoncurrentProvisions"]),
    ("pension_liabilities", "Net defined benefit liability", "BS", 1, "total_noncurrent_liabilities", "monetary",
     ["NetDefinedBenefitLiabilityAsset", "NoncurrentProvisionsForEmployeeBenefits", "NoncurrentPortionOfNoncurrentProvisionsForEmployeeBenefits"]),
    ("deferred_tax_liabilities", "Deferred tax liabilities", "BS", 1, "total_noncurrent_liabilities", "monetary", ["DeferredTaxLiabilities"]),
    ("total_noncurrent_liabilities", "Total non-current liabilities", "BS", 0, "total_liabilities", "monetary", ["NoncurrentLiabilities"]),
    ("current_borrowings", "Current borrowings", "BS", 1, "total_current_liabilities", "monetary",
     ["CurrentBorrowings", "ShorttermBorrowings", "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings"]),
    ("current_portion_lt_borrowings", "Current portion of non-current borrowings", "BS", 1, "total_current_liabilities", "monetary", ["CurrentPortionOfLongtermBorrowings"]),
    ("current_lease_liabilities", "Current lease liabilities", "BS", 1, "total_current_liabilities", "monetary", ["CurrentLeaseLiabilities"]),
    ("trade_payables", "Trade and other payables", "BS", 1, "total_current_liabilities", "monetary", ["TradeAndOtherCurrentPayables", "CurrentTradePayables"]),
    ("current_provisions", "Current provisions", "BS", 1, "total_current_liabilities", "monetary", ["CurrentProvisions"]),
    ("current_tax_liabilities", "Current tax liabilities", "BS", 1, "total_current_liabilities", "monetary", ["CurrentTaxLiabilitiesCurrent", "CurrentTaxLiabilities"]),
    ("contract_liabilities", "Contract liabilities", "BS", 1, "total_current_liabilities", "monetary", ["CurrentContractLiabilities", "ContractLiabilities"]),
    ("total_current_liabilities", "Total current liabilities", "BS", 0, "total_liabilities", "monetary", ["CurrentLiabilities"]),
    ("total_liabilities", "Total liabilities", "BS", 0, None, "monetary", ["Liabilities"]),
    ("total_equity_and_liabilities", "Total equity and liabilities", "BS", 0, None, "monetary", ["EquityAndLiabilities"]),
    # cash flow
    ("cf_depreciation_amortisation", "Depreciation and amortisation (cash flow)", "CF", 1, "operating_cash_flow", "monetary",
     ["AdjustmentsForDepreciationAndAmortisationExpense", "AdjustmentsForDepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss"]),
    ("income_taxes_paid", "Income taxes paid", "CF", 1, "operating_cash_flow", "monetary",
     ["IncomeTaxesPaidRefundClassifiedAsOperatingActivities", "IncomeTaxesPaidClassifiedAsOperatingActivities"]),
    ("interest_paid", "Interest paid", "CF", 1, None, "monetary",
     ["InterestPaidClassifiedAsOperatingActivities", "InterestPaidClassifiedAsFinancingActivities"]),
    ("operating_cash_flow", "Cash flow from operating activities", "CF", 0, None, "monetary", ["CashFlowsFromUsedInOperatingActivities"]),
    ("capex", "Purchase of property, plant and equipment", "CF", 1, "investing_cash_flow", "monetary",
     ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities", "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets"]),
    ("capex_intangibles", "Purchase of intangible assets", "CF", 1, "investing_cash_flow", "monetary", ["PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities"]),
    ("acquisitions", "Acquisitions of subsidiaries, net of cash", "CF", 1, "investing_cash_flow", "monetary",
     ["CashFlowsUsedInObtainingControlOfSubsidiariesOrOtherBusinessesClassifiedAsInvestingActivities"]),
    ("investing_cash_flow", "Cash flow from investing activities", "CF", 0, None, "monetary", ["CashFlowsFromUsedInInvestingActivities"]),
    ("dividends_paid", "Dividends paid", "CF", 1, "financing_cash_flow", "monetary",
     ["DividendsPaidClassifiedAsFinancingActivities", "DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities"]),
    ("share_buyback", "Purchase of own shares", "CF", 1, "financing_cash_flow", "monetary", ["PaymentsToAcquireOrRedeemEntitysShares"]),
    ("proceeds_borrowings", "Proceeds from borrowings", "CF", 1, "financing_cash_flow", "monetary",
     ["ProceedsFromBorrowingsClassifiedAsFinancingActivities", "ProceedsFromNoncurrentBorrowings"]),
    ("repayments_borrowings", "Repayments of borrowings", "CF", 1, "financing_cash_flow", "monetary",
     ["RepaymentsOfBorrowingsClassifiedAsFinancingActivities", "RepaymentsOfNoncurrentBorrowings"]),
    ("lease_payments", "Payments of lease liabilities", "CF", 1, "financing_cash_flow", "monetary", ["PaymentsOfLeaseLiabilitiesClassifiedAsFinancingActivities"]),
    ("financing_cash_flow", "Cash flow from financing activities", "CF", 0, None, "monetary", ["CashFlowsFromUsedInFinancingActivities"]),
    ("fx_effect_cash", "Effect of exchange rate changes on cash", "CF", 0, None, "monetary",
     ["EffectOfExchangeRateChangesOnCashAndCashEquivalents"]),
    ("net_change_cash", "Net change in cash and cash equivalents", "CF", 0, None, "monetary",
     ["IncreaseDecreaseInCashAndCashEquivalents", "IncreaseDecreaseInCashAndCashEquivalentsBeforeEffectOfExchangeRateChanges"]),
    # supplementary
    ("dividends_per_share", "Dividends recognised per share", "SUP", 0, None, "per_share", ["DividendsRecognisedAsDistributionsToOwnersPerShare"]),
    ("dividends_recognised", "Dividends recognised as distributions", "SUP", 0, None, "monetary", ["DividendsRecognisedAsDistributionsToOwnersOfParent", "DividendsPaid"]),
    ("shares_outstanding", "Number of shares outstanding", "SUP", 0, None, "shares", ["NumberOfSharesOutstanding"]),
]

# derived items: code, label, statement, formula (python expression over codes; None-safe via _d)
DERIVED = [
    ("ebitda", "EBITDA (operating profit + depreciation and amortisation)", "IS", "operating_income + coalesce(depreciation_amortisation, cf_depreciation_amortisation)"),
    ("ebit", "EBIT (profit before tax + finance costs - finance income)", "IS", "coalesce(operating_income, profit_before_tax - coalesce(net_finance, 0))"),
    ("capex_total", "Capital expenditure (PP&E + intangibles)", "CF", "capex + coalesce(capex_intangibles, 0)"),
    ("free_cash_flow", "Free cash flow (operating cash flow - capex)", "CF", "operating_cash_flow - (capex + coalesce(capex_intangibles, 0))"),
    ("total_debt", "Total borrowings incl. leases", "BS",
     "coalesce(noncurrent_borrowings, 0) + coalesce(current_borrowings, 0) + coalesce(current_portion_lt_borrowings, 0) + coalesce(noncurrent_lease_liabilities, 0) + coalesce(current_lease_liabilities, 0)"),
    ("net_debt", "Net debt (total borrowings incl. leases - cash)", "BS",
     "coalesce(noncurrent_borrowings, 0) + coalesce(current_borrowings, 0) + coalesce(current_portion_lt_borrowings, 0) + coalesce(noncurrent_lease_liabilities, 0) + coalesce(current_lease_liabilities, 0) - cash"),
    ("working_capital", "Working capital (current assets - current liabilities)", "BS", "total_current_assets - total_current_liabilities"),
    ("liabilities_derived", "Total liabilities (assets - equity)", "BS", "total_assets - total_equity"),
]

CONCEPT_TO_CORE: dict[str, tuple[str, int]] = {}
for code, _l, _s, _d, _p, _u, concepts in CORE:
    for i, c in enumerate(concepts):
        CONCEPT_TO_CORE.setdefault(c, (code, i))


def auto_code(local: str) -> str:
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", "_", local).lower()
    s = re.sub(r"[^a-z0-9_]+", "_", s).strip("_")
    return ("x_" + s)[:80]   # prefix keeps auto items apart from curated codes


def unit_kind(unit: str) -> str:
    u = (unit or "").lower()
    if "/" in u and "shares" in u:
        return "per_share"
    if u in ("shares", "xbrli:shares"):
        return "shares"
    if u in ("pure", "xbrli:pure"):
        return "pure"
    if re.fullmatch(r"[a-z]{3}", u):
        return "monetary"
    return "other"

# German labels of the template's own items (HGB/IFRS wording as in German annual reports). Auto items keep their IFRS
# standard label (English): the IFRS taxonomy's German labels are not loaded here.
LABEL_DE: dict[str, str] = {
    "revenue": "Umsatzerlöse",
    "cost_of_sales": "Umsatzkosten",
    "gross_profit": "Bruttoergebnis vom Umsatz",
    "research_development": "Forschungs- und Entwicklungskosten",
    "selling_general_admin": "Vertriebs- und allgemeine Verwaltungskosten",
    "distribution_costs": "Vertriebskosten",
    "administrative_expense": "Verwaltungskosten",
    "other_operating_income": "Sonstige betriebliche Erträge",
    "other_operating_expense": "Sonstige betriebliche Aufwendungen",
    "employee_benefits_expense": "Personalaufwand",
    "raw_materials_used": "Materialaufwand",
    "depreciation_amortisation": "Abschreibungen",
    "impairment_loss": "Wertminderungsaufwand (erfolgswirksam)",
    "operating_income": "Betriebsergebnis",
    "finance_income": "Finanzerträge",
    "finance_costs": "Finanzaufwendungen",
    "net_finance": "Finanzergebnis",
    "interest_expense": "Zinsaufwendungen",
    "interest_income": "Zinserträge",
    "share_of_associates": "Ergebnis aus at-equity bilanzierten Beteiligungen",
    "profit_before_tax": "Ergebnis vor Steuern",
    "income_tax": "Ertragsteuern",
    "profit_continuing": "Ergebnis aus fortgeführten Geschäftsbereichen",
    "profit_discontinued": "Ergebnis aus aufgegebenen Geschäftsbereichen",
    "net_income": "Jahresüberschuss",
    "net_income_parent": "Davon den Anteilseignern des Mutterunternehmens zuzurechnen",
    "net_income_nci": "Davon nicht beherrschenden Anteilen zuzurechnen",
    "eps_basic": "Ergebnis je Aktie, unverwässert",
    "eps_diluted": "Ergebnis je Aktie, verwässert",
    "shares_weighted_basic": "Gewichtete durchschnittliche Aktienanzahl, unverwässert",
    "shares_weighted_diluted": "Gewichtete durchschnittliche Aktienanzahl, verwässert",
    "other_comprehensive_income": "Sonstiges Ergebnis",
    "total_comprehensive_income": "Gesamtergebnis",
    "total_comprehensive_income_parent": "Davon den Anteilseignern des Mutterunternehmens zuzurechnen",
    "ppe": "Sachanlagen",
    "right_of_use_assets": "Nutzungsrechte",
    "goodwill": "Geschäfts- oder Firmenwert",
    "intangible_assets": "Immaterielle Vermögenswerte (ohne Geschäfts- oder Firmenwert)",
    "intangibles_and_goodwill": "Immaterielle Vermögenswerte und Geschäfts- oder Firmenwert",
    "investment_property": "Als Finanzinvestition gehaltene Immobilien",
    "equity_method_investments": "Nach der Equity-Methode bilanzierte Beteiligungen",
    "deferred_tax_assets": "Aktive latente Steuern",
    "other_noncurrent_financial_assets": "Sonstige langfristige finanzielle Vermögenswerte",
    "total_noncurrent_assets": "Langfristige Vermögenswerte",
    "inventories": "Vorräte",
    "trade_receivables": "Forderungen aus Lieferungen und Leistungen und sonstige Forderungen",
    "contract_assets": "Vertragsvermögenswerte",
    "current_tax_assets": "Ertragsteuerforderungen",
    "other_current_financial_assets": "Sonstige kurzfristige finanzielle Vermögenswerte",
    "cash": "Zahlungsmittel und Zahlungsmitteläquivalente",
    "assets_held_for_sale": "Zur Veräußerung gehaltene Vermögenswerte",
    "total_current_assets": "Kurzfristige Vermögenswerte",
    "total_assets": "Bilanzsumme",
    "share_capital": "Gezeichnetes Kapital",
    "share_premium": "Kapitalrücklage",
    "retained_earnings": "Gewinnrücklagen",
    "treasury_shares": "Eigene Anteile",
    "other_reserves": "Sonstige Rücklagen",
    "equity_parent": "Den Anteilseignern des Mutterunternehmens zurechenbares Eigenkapital",
    "nci": "Nicht beherrschende Anteile",
    "total_equity": "Eigenkapital",
    "noncurrent_borrowings": "Langfristige Finanzverbindlichkeiten",
    "noncurrent_lease_liabilities": "Langfristige Leasingverbindlichkeiten",
    "noncurrent_provisions": "Langfristige Rückstellungen",
    "pension_liabilities": "Pensionsrückstellungen (Nettoschuld aus leistungsorientierten Plänen)",
    "deferred_tax_liabilities": "Passive latente Steuern",
    "total_noncurrent_liabilities": "Langfristige Schulden",
    "current_borrowings": "Kurzfristige Finanzverbindlichkeiten",
    "current_portion_lt_borrowings": "Kurzfristiger Anteil langfristiger Finanzverbindlichkeiten",
    "current_lease_liabilities": "Kurzfristige Leasingverbindlichkeiten",
    "trade_payables": "Verbindlichkeiten aus Lieferungen und Leistungen und sonstige Verbindlichkeiten",
    "current_provisions": "Kurzfristige Rückstellungen",
    "current_tax_liabilities": "Ertragsteuerverbindlichkeiten",
    "contract_liabilities": "Vertragsverbindlichkeiten",
    "total_current_liabilities": "Kurzfristige Schulden",
    "total_liabilities": "Schulden gesamt",
    "total_equity_and_liabilities": "Summe Eigenkapital und Schulden",
    "cf_depreciation_amortisation": "Abschreibungen (Kapitalflussrechnung)",
    "income_taxes_paid": "Gezahlte Ertragsteuern",
    "interest_paid": "Gezahlte Zinsen",
    "operating_cash_flow": "Cashflow aus betrieblicher Tätigkeit",
    "capex": "Auszahlungen für Sachanlagen",
    "capex_intangibles": "Auszahlungen für immaterielle Vermögenswerte",
    "acquisitions": "Erwerb von Tochterunternehmen abzüglich erworbener Zahlungsmittel",
    "investing_cash_flow": "Cashflow aus Investitionstätigkeit",
    "dividends_paid": "Gezahlte Dividenden",
    "share_buyback": "Erwerb eigener Anteile",
    "proceeds_borrowings": "Einzahlungen aus der Aufnahme von Finanzverbindlichkeiten",
    "repayments_borrowings": "Tilgung von Finanzverbindlichkeiten",
    "lease_payments": "Tilgung von Leasingverbindlichkeiten",
    "financing_cash_flow": "Cashflow aus Finanzierungstätigkeit",
    "fx_effect_cash": "Wechselkursbedingte Änderung der Zahlungsmittel",
    "net_change_cash": "Zahlungswirksame Veränderung der Zahlungsmittel",
    "dividends_per_share": "Dividende je Aktie",
    "dividends_recognised": "Als Ausschüttung erfasste Dividenden",
    "shares_outstanding": "Anzahl ausstehender Aktien",
    "ebitda": "EBITDA (Betriebsergebnis + Abschreibungen)",
    "ebit": "EBIT (Ergebnis vor Steuern + Finanzaufwendungen - Finanzerträge)",
    "capex_total": "Investitionsauszahlungen (Sachanlagen + immaterielle Vermögenswerte)",
    "free_cash_flow": "Freier Cashflow (operativer Cashflow - Investitionsauszahlungen)",
    "total_debt": "Finanzverbindlichkeiten inkl. Leasing",
    "net_debt": "Nettofinanzverschuldung (Finanzverbindlichkeiten inkl. Leasing - Zahlungsmittel)",
    "working_capital": "Working Capital (kurzfristige Vermögenswerte - kurzfristige Schulden)",
    "liabilities_derived": "Schulden gesamt (Bilanzsumme - Eigenkapital)",
}
assert set(LABEL_DE) == {c[0] for c in CORE} | {d[0] for d in DERIVED}


def label(code: str, name: str) -> str:
    """A line item's label in the request's language (app.i18n): German for the template's own items, the stored name
    (the IFRS standard label) otherwise."""
    from app.i18n import pick
    return pick((name, LABEL_DE.get(code, name)))


def describe(text: str | None) -> str | None:
    """The stored description of a line item ("Mapped from: …", "Formula: …", "IFRS concept …") in the request's language."""
    from app.i18n import tl
    if not text:
        return text
    for en, de in (("Mapped from: ", "Zugeordnet aus: "), ("Formula: ", "Formel: "), ("IFRS concept ", "IFRS-Konzept ")):
        if text.startswith(en):
            return tl(en, de) + text[len(en):]
    return text
