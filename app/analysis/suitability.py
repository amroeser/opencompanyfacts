"""For which companies an enterprise DCF (free cash flow to the firm) makes no sense.

A bank's or an insurer's debt is its raw material: deposits, bonds and insurance liabilities are what it works with, not
financing beside the business. Its operating cash flow is mostly the change of those balances, "net debt" and working capital
have no meaning, and revenue growth needs regulatory capital instead of capital expenditure. An enterprise value from these
inputs is a number without content (Deutsche Bank: from -36 to +39 billion between two years). Such companies are valued by
dividends or excess returns on equity. Known from the industry class (OICS) or from the statements themselves.
"""
from __future__ import annotations

from app.i18n import tl

# banks and other lenders, insurers (their brokers carry no risk and stay), brokers and investment banks
BANK = ("FI.BK",)
INSURER = ("FI.IS",)
DEALER = ("FI.MK.BKR",)
NOT_RISK_CARRIER = ("FI.IS.INS.BRK",)
STATEMENT_CODES = {"x_insurance_service_result": "an insurer", "x_insurance_revenue": "an insurer", "x_revenue_from_interest": "a bank",
                   "x_interest_revenue_expense": "a bank", "x_loans_and_advances_to_customers": "a bank", "x_deposits_from_customers": "a bank"}


def kind(company: dict, series: dict | None = None) -> str | None:
    """'a bank' / 'an insurer' / 'a securities dealer', None for any other company. Pure."""
    code = (company or {}).get("oics_code") or ""

    def under(prefixes):
        return any(code == p or code.startswith(p + ".") for p in prefixes)
    if under(NOT_RISK_CARRIER):
        return None
    for prefixes, name in ((BANK, "a bank"), (INSURER, "an insurer"), (DEALER, "a securities dealer")):
        if under(prefixes):
            return name
    if code and not code.startswith("FI"):
        return None  # a carmaker with a finance arm prints interest income too
    return next((name for c, name in STATEMENT_CODES.items() if c in (series or {})), None)


def not_applicable(company: dict, series: dict | None = None) -> str | None:
    """The sentence shown instead of a DCF value, None where the model fits. Pure."""
    k = kind(company, series)
    if not k:
        return None
    de = {"a bank": "eine Bank", "an insurer": "ein Versicherer", "a securities dealer": "ein Wertpapierhändler"}.get(k, k)
    return tl(f"No cash-flow valuation: this company is {k}. Its debt is part of its daily business, so free cash flow and net debt "
              "do not mean what the model needs, and the result would be meaningless. Compare price to earnings, price to book and "
              "dividends instead.",
              f"Keine Cashflow-Bewertung: dieses Unternehmen ist {de}. Seine Verbindlichkeiten gehören zum täglichen Geschäft, "
              "daher bedeuten Freier Cashflow und Nettoverschuldung nicht das, was das Modell braucht, und das Ergebnis wäre "
              "ohne Aussage. Stattdessen Kurs-Gewinn-Verhältnis, Kurs-Buchwert-Verhältnis und Dividenden vergleichen.")
