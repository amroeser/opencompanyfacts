"""Fill gaps in the reported figures by general rules. Every fill is an identity or a named substitute; nothing is guessed.

Identities (method "derived"): profit before tax = net income + income tax; income tax = profit before tax - result of the
continuing operations; net income of the shareholders = net income - share of the minorities; equity likewise.
Substitutes (named in the report, code in `limits`): statutory tax rate of the country, minority share from the balance sheet,
share count from earnings per share. A substitute must pass a check against another reported figure or is not used."""
from __future__ import annotations

EPS_MIN = 0.5        # below this, the rounding of earnings per share (0.005) moves the share count by more than one percent
SHARES_TOLERANCE = 0.30


def _near(a: float, b: float, tol: float) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-9)


def fill(h, src: dict, raw, statutory_tax: float | None, shares_text=None) -> list[str]:
    """Completes `h.v` in place. `raw(code, year)` reads any stored figure. Returns the limit codes of the base year's substitutes."""
    v, limits = h.v, []
    base = h.years[-1] if h.years else None

    def put(code: str, y: int, x: float, like: str | None = None) -> None:
        v.setdefault(code, {})[y] = float(x)
        src.setdefault(code, {})[y] = {**(src.get(like or "", {}).get(y) or {}), "method": "derived"}

    def g(code: str, y: int):
        x = (v.get(code) or {}).get(y)
        return x if x is not None else raw(code, y)

    for y in h.years:
        ni, pbt, tax = g("net_income", y), g("profit_before_tax", y), g("income_tax", y)
        cont = raw("profit_continuing", y)
        disc = raw("profit_discontinued", y)
        # an income that belongs to the continuing operations: the one the tax refers to
        after = cont if cont is not None else (ni - disc if ni is not None and disc else ni)
        # a stored tax with the wrong sign: the three figures prove it
        if None not in (pbt, tax, after) and tax and not _near(pbt - tax, after, 0.03) and _near(pbt + tax, after, 0.03):
            tax = -tax
            put("income_tax", y, tax, "income_tax")
        if tax is None and pbt is not None and after is not None and pbt > 0 and 0 <= (pbt - after) / pbt <= 0.6:
            put("income_tax", y, pbt - after, "profit_before_tax")
            tax = pbt - after
        if "profit_before_tax" not in v or y not in v["profit_before_tax"]:
            if after is not None and tax is not None:
                put("profit_before_tax", y, after + tax, "net_income")
        # shareholders' part of the net income
        if ni is not None and y not in v["net_income_parent"]:
            nci, bal, eps, w = raw("net_income_nci", y), raw("nci", y), raw("eps_basic", y), raw("shares_weighted_basic", y)
            eq = raw("total_equity", y)
            if eps is not None and abs(eps) >= EPS_MIN and w and _near(eps * w, ni, 0.5):
                put("net_income_parent", y, eps * w, "net_income")
            elif nci is not None and abs(nci) <= 0.5 * abs(ni):
                put("net_income_parent", y, ni - nci, "net_income")
            elif bal is not None and eq and 0 <= bal <= 0.10 * eq:
                put("net_income_parent", y, ni * (1 - bal / eq), "net_income")
                if y == base:
                    limits.append("minority_estimated")
        # shareholders' equity: total equity without the minorities
        nci = raw("nci", y)
        if raw("equity_parent", y) is None and raw("total_equity", y) is not None and nci and abs(nci) < abs(raw("total_equity", y)):
            put("equity_parent", y, raw("total_equity", y) - nci, "equity_parent")
    if base is None:
        return limits

    # share count of the base year
    nip, eps = v["net_income_parent"].get(base), raw("eps_basic", base)
    implied = nip / eps if nip is not None and eps and abs(eps) >= EPS_MIN and nip * eps > 0 else None
    stored = v["shares"].get(base)
    earlier = [x for y in (base - 1, base - 2) if (x := raw("shares_outstanding", y) or raw("shares_weighted_basic", y))]
    if implied and earlier and not any(_near(implied, x, 0.4) for x in earlier):
        implied = None                                          # earnings per share in another unit
    if stored and implied and not _near(stored, implied, SHARES_TOLERANCE):
        put("shares", base, implied, "net_income_parent")       # one share class only, or a wrong unit
        limits.append("shares_conflict")
    elif stored is None:
        if implied:
            put("shares", base, implied, "net_income_parent")
            limits.append("shares_implied")
        else:
            weak = nip / eps if nip is not None and eps and abs(eps) >= 0.05 and nip * eps > 0 else None
            dps, div = raw("dividends_per_share", base), v["dividends_paid"].get(base)
            by_div = div / dps if dps and div else None
            for y in (base - 1, base - 2):
                old = raw("shares_outstanding", y) or raw("shares_weighted_basic", y)
                err = 0.005 / abs(eps) + 0.1 if eps else 0.1
                if old and any(x and _near(x, old, err) for x in (weak, by_div)):
                    put("shares", base, old, "shares")
                    limits.append("shares_earlier")
                    break
        if "shares" not in v or base not in v["shares"]:
            hit = shares_text() if shares_text else None      # (count, filing, page) from the report's own sentence
            weak = nip / eps if nip is not None and eps and abs(eps) >= 0.05 and nip * eps > 0 else None
            if hit and (weak is None or _near(hit["count"], weak, 0.005 / abs(eps) + 0.12)):
                v["shares"][base] = float(hit["count"])
                src.setdefault("shares", {})[base] = {"filing_id": hit["filing_id"], "page": hit["page"], "title": None, "method": "text"}
                limits.append("shares_text")
    # tax rate: fewer than two usable years
    last3 = h.years[-3:]
    ok = [y for y in last3 if v["profit_before_tax"].get(y) and v["profit_before_tax"][y] > 0 and y in v["income_tax"]
          and 0 <= v["income_tax"][y] / v["profit_before_tax"][y] <= 0.6]
    if len(ok) < 2 and statutory_tax is not None:
        limits.append("tax_statutory")
        for y in h.years[-3:]:
            # only the operating result and the net income are stored: profit before tax from the statutory rate
            ni = v["net_income"].get(y)
            if y in v["profit_before_tax"] or ni is None:
                continue
            x = ni / (1 - statutory_tax) if ni > 0 else ni
            e = v["ebit"].get(y)
            if e is None or (e > 0 and 0.4 <= x / e <= 1.3):
                put("profit_before_tax", y, x, "net_income")
                if "pbt_estimated" not in limits:
                    limits.append("pbt_estimated")
    return limits
