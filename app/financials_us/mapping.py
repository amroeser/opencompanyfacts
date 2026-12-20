"""US-GAAP concepts -> Open Company Facts standardised line items (codes from app.financials.template.CORE).

Priority order per code: the first concept the company reports for a period wins. Mapping version is
independent of the IFRS template version so either side can change without rewriting the other.
"""
from app.financials.template import CORE

US_MAPPING_VERSION = "us-2026.11-0"

CONCEPTS: dict[str, list[str]] = {
    # income statement
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
                "SalesRevenueNet", "RevenuesNetOfInterestExpense"],
    "cost_of_sales": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],
    "gross_profit": ["GrossProfit"],
    "research_development": ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"],
    "selling_general_admin": ["SellingGeneralAndAdministrativeExpense"],
    "depreciation_amortisation": ["DepreciationAndAmortization", "DepreciationDepletionAndAmortization"],
    "impairment_loss": ["AssetImpairmentCharges", "GoodwillImpairmentLoss"],
    "operating_income": ["OperatingIncomeLoss"],
    "interest_expense": ["InterestExpense", "InterestExpenseNonoperating"],
    "interest_income": ["InvestmentIncomeInterest"],
    "share_of_associates": ["IncomeLossFromEquityMethodInvestments"],
    "profit_before_tax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                          "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "income_tax": ["IncomeTaxExpenseBenefit"],
    "profit_continuing": ["IncomeLossFromContinuingOperations"],
    "profit_discontinued": ["IncomeLossFromDiscontinuedOperationsNetOfTax"],
    "net_income": ["ProfitLoss", "NetIncomeLoss"],
    "net_income_parent": ["NetIncomeLoss"],
    "net_income_nci": ["NetIncomeLossAttributableToNoncontrollingInterest"],
    "eps_basic": ["EarningsPerShareBasic"],
    "eps_diluted": ["EarningsPerShareDiluted"],
    "shares_weighted_basic": ["WeightedAverageNumberOfSharesOutstandingBasic"],
    "shares_weighted_diluted": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
    # comprehensive income
    "other_comprehensive_income": ["OtherComprehensiveIncomeLossNetOfTax"],
    "total_comprehensive_income": ["ComprehensiveIncomeNetOfTaxIncludingPortionAttributableToNoncontrollingInterest", "ComprehensiveIncomeNetOfTax"],
    "total_comprehensive_income_parent": ["ComprehensiveIncomeNetOfTax"],
    # balance sheet
    "ppe": ["PropertyPlantAndEquipmentNet"],
    "right_of_use_assets": ["OperatingLeaseRightOfUseAsset"],
    "goodwill": ["Goodwill"],
    "intangible_assets": ["IntangibleAssetsNetExcludingGoodwill", "FiniteLivedIntangibleAssetsNet"],
    "equity_method_investments": ["EquityMethodInvestments"],
    "deferred_tax_assets": ["DeferredIncomeTaxAssetsNet"],
    "total_noncurrent_assets": ["NoncurrentAssets", "AssetsNoncurrent"],
    "inventories": ["InventoryNet"],
    "trade_receivables": ["AccountsReceivableNetCurrent"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "other_current_financial_assets": ["MarketableSecuritiesCurrent", "ShortTermInvestments", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                                       "AvailableForSaleSecuritiesCurrent", "DebtSecuritiesCurrent", "OtherShortTermInvestments"],
    "other_noncurrent_financial_assets": ["MarketableSecuritiesNoncurrent", "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent", "AvailableForSaleSecuritiesNoncurrent",
                                          "DebtSecuritiesNoncurrent"],
    "total_current_assets": ["AssetsCurrent"],
    "total_assets": ["Assets"],
    "share_capital": ["CommonStockValue"],
    "share_premium": ["AdditionalPaidInCapitalCommonStock", "AdditionalPaidInCapital"],
    "retained_earnings": ["RetainedEarningsAccumulatedDeficit"],
    "treasury_shares": ["TreasuryStockValue", "TreasuryStockCommonValue"],
    "other_reserves": ["AccumulatedOtherComprehensiveIncomeLossNetOfTax"],
    "equity_parent": ["StockholdersEquity"],
    "nci": ["MinorityInterest"],
    "total_equity": ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "StockholdersEquity"],
    "noncurrent_borrowings": ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations", "LongTermNotesPayable", "SeniorNotes", "ConvertibleDebtNoncurrent"],
    "noncurrent_lease_liabilities": ["OperatingLeaseLiabilityNoncurrent"],
    "pension_liabilities": ["DefinedBenefitPensionPlanLiabilitiesNoncurrent"],
    "deferred_tax_liabilities": ["DeferredIncomeTaxLiabilitiesNet", "DeferredTaxLiabilitiesNoncurrent"],
    "total_noncurrent_liabilities": ["LiabilitiesNoncurrent"],
    "current_borrowings": ["ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings"],
    "current_portion_lt_borrowings": ["LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "ConvertibleDebtCurrent"],
    "current_lease_liabilities": ["OperatingLeaseLiabilityCurrent"],
    "trade_payables": ["AccountsPayableCurrent"],
    "contract_liabilities": ["ContractWithCustomerLiabilityCurrent"],
    "total_current_liabilities": ["LiabilitiesCurrent"],
    "total_liabilities": ["Liabilities"],
    "total_equity_and_liabilities": ["LiabilitiesAndStockholdersEquity"],
    # cash flow
    "cf_depreciation_amortisation": ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet", "DepreciationAndAmortization"],
    "income_taxes_paid": ["IncomeTaxesPaidNet"],
    "interest_paid": ["InterestPaidNet"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets", "PaymentsForCapitalImprovements",
              "PaymentsToAcquireOtherPropertyPlantAndEquipment", "PaymentsToAcquireOtherProductiveAssets"],
    "capex_intangibles": ["PaymentsToAcquireIntangibleAssets"],
    "acquisitions": ["PaymentsToAcquireBusinessesNetOfCashAcquired"],
    "investing_cash_flow": ["NetCashProvidedByUsedInInvestingActivities"],
    "dividends_paid": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock"],
    "share_buyback": ["PaymentsForRepurchaseOfCommonStock"],
    "proceeds_borrowings": ["ProceedsFromIssuanceOfLongTermDebt"],
    "repayments_borrowings": ["RepaymentsOfLongTermDebt"],
    "financing_cash_flow": ["NetCashProvidedByUsedInFinancingActivities"],
    "fx_effect_cash": ["EffectOfExchangeRateOnCashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "net_change_cash": ["CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsPeriodIncreaseDecreaseIncludingExchangeRateEffect",
                        "CashAndCashEquivalentsPeriodIncreaseDecrease"],
    "dividends_per_share": ["CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid"],
    "shares_outstanding": ["CommonStockSharesOutstanding"],
}

CORE_INFO = {c[0]: {"statement": c[2], "unit_kind": c[5]} for c in CORE}
INSTANT_STATEMENTS = {"BS"}
# codes measured at a point in time (balance sheet + shares outstanding)
INSTANT = {code for code in CONCEPTS if CORE_INFO.get(code, {}).get("statement") in INSTANT_STATEMENTS} | {"shares_outstanding"}

unknown = [c for c in CONCEPTS if c not in CORE_INFO]
assert not unknown, f"US mapping uses codes that are not in the core template: {unknown}"

# concept -> [(code, priority)]
CONCEPT_INDEX: dict[str, list[tuple[str, int]]] = {}
for _code, _concepts in CONCEPTS.items():
    for _i, _c in enumerate(_concepts):
        CONCEPT_INDEX.setdefault(_c, []).append((_code, _i))
