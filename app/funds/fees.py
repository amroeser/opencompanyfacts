"""Fund costs from the SEC's Mutual Fund Prospectus Risk/Return Summary data sets: the fee table of every prospectus filed in
inline XBRL (mutual funds and ETFs registered on Form N-1A), per share class, with the class's name and ticker.

    python -m app.funds.fees            # the data sets of the last MONTHS months, newest prospectus of each class wins

Per class: total annual operating expenses (gross), after fee waivers (net, the figure the investor pays), management fee and
the maximum sales charge on purchases, all in % of net assets. The data sets are listed on the SEC page; which ones to read
follows from their names (YYYYqN, YYYY-MM, YYYY), not from a list kept here. Source: U.S. SEC, Mutual Fund Prospectus
Risk/Return Summary data sets (public domain)."""
from __future__ import annotations

import re
import sys
import zipfile
from datetime import date, datetime
from pathlib import Path

from app.funds import ROOT, _num, _rows

LISTING = "https://www.sec.gov/data-research/sec-markets-data/mutual-fund-prospectus-riskreturn-summary-data-sets"
SOURCE = "U.S. SEC, Mutual Fund Prospectus Risk/Return Summary data sets (public domain)"
MONTHS = 15          # a prospectus is renewed every year: 15 months reach every fund's newest one
_LINK = re.compile(r'href="(/files/dera/data/mutual-fund-prospectus-risk/return-summary-data-sets/((\d{4})(?:q([1-4])|-(\d{2}))?)_rr1\.zip)"')
LIMIT = {"gross": 0.25, "net": 0.25, "management": 0.05, "load": 0.1}     # as fractions: what a fee table can hold (BDC-like funds reach 15 % total costs)
TAGS = {"ExpensesOverAssets": "gross", "NetExpensesOverAssets": "net", "ManagementFeesOverAssets": "management",
        "MaximumSalesChargeImposedOnPurchasesOverOfferingPrice": "load"}


def data_sets(html: str) -> list[tuple[date, str, str]]:
    """[(last day the set covers, name, URL)] newest first. YYYYqN ends with the quarter, YYYY-MM with the month, YYYY with the year. Pure."""
    out = set()
    for href, name, y, q, m in _LINK.findall(html):
        y = int(y)
        end_month = int(q) * 3 if q else int(m) if m else 12
        nxt = date(y + end_month // 12, end_month % 12 + 1, 1)
        out.add((date.fromordinal(nxt.toordinal() - 1), name, f"https://www.sec.gov{href}"))
    return sorted(out, reverse=True)


def recent(sets: list[tuple[date, str, str]], today: date, months: int = MONTHS) -> list[tuple[date, str, str]]:
    k = today.year * 12 + today.month - 1 - months
    cut = date(k // 12, k % 12 + 1, 1)
    return [s for s in sets if s[0] >= cut]


def read(zip_path: Path) -> tuple[dict[str, dict], dict[str, dict]]:
    """({class id: {filed, gross, net, management, load}}, {class id: {series, name, ticker}}) of one data set."""
    z = zipfile.ZipFile(zip_path)
    filed = {r["adsh"]: r["filed"] for r in _rows(z, "sub.tsv")}
    names: dict[str, dict] = {}
    by_adsh: dict[str, list[str]] = {}
    for r in _rows(z, "scn.tsv"):
        if r.get("classid"):
            names[r["classid"]] = {"series": r.get("seriesid") or None, "name": (r.get("classname") or "").strip() or None, "ticker": (r.get("ticker") or "").strip() or None,
                                   "filed": filed.get(r["adsh"], "")}
            by_adsh.setdefault(r["adsh"], []).append(r["classid"])
    fees: dict[str, dict] = {}
    for r in _rows(z, "num.tsv"):
        what = TAGS.get(r["tag"])
        if not what:
            continue
        v = _num(r.get("value"))
        if v is None or not (0 <= v < LIMIT[what]):        # beyond it: a decimal typed in the wrong place in the filing
            continue
        cls = [r["class"]] if r.get("class") else by_adsh.get(r["adsh"], [])
        for c in cls:
            f = fees.setdefault(c, {"filed": filed.get(r["adsh"], ""), "ddate": r.get("ddate")})
            if filed.get(r["adsh"], "") >= f["filed"]:
                f["filed"] = filed.get(r["adsh"], "")
                f[what] = v * 100
    z.close()
    return fees, names


def plausible(f: dict) -> dict:
    """A total cost equal to a management fee that was refused is the same typing error. Pure."""
    if f.get("management") is None and f.get("gross") is not None and f.get("gross") >= LIMIT["management"] * 100 and f.get("gross") == f.get("net"):
        return {k: v for k, v in f.items() if k not in ("gross", "net")}
    return f


def merge(acc: dict, new: dict) -> None:
    """Keep the newest filing's values per class. Pure on dicts."""
    for c, f in new.items():
        if c not in acc or f.get("filed", "") >= acc[c].get("filed", ""):
            acc[c] = {**acc.get(c, {}), **f}


def load(today: date | None = None) -> dict:
    from app.db import connect
    from app.funds.history import download
    from app.ingest_edgar import sec_get
    sets = recent(data_sets(sec_get(LISTING).text), today or date.today())
    fees: dict[str, dict] = {}
    names: dict[str, dict] = {}
    for _end, name, url in reversed(sets):      # oldest first: newer filings overwrite
        p = ROOT / "data" / "sec" / "rr" / f"{name}_rr1.zip"
        if not p.exists():
            download(url, p)
        f, n = read(p)
        merge(fees, f)
        merge(names, n)
        p.unlink(missing_ok=True)
        print(f"{name}: {len(f)} classes with fees, {len(n)} classes named", flush=True)
    with connect() as conn, conn.cursor() as cur:
        cur.executemany("""insert into fund_classes (class_id, series_id, ticker, name) values (%s, %s, %s, %s)
                           on conflict (class_id) do update set series_id = coalesce(fund_classes.series_id, excluded.series_id),
                             ticker = coalesce(fund_classes.ticker, excluded.ticker), name = excluded.name, updated_at = now()""",
                        [(c, n["series"], n["ticker"], n["name"]) for c, n in names.items()])
        cur.executemany("""insert into fund_classes (class_id, expense_ratio, expense_gross, management_fee, max_sales_load, fees_as_of, fees_source)
                           values (%s, %s, %s, %s, %s, %s, %s)
                           on conflict (class_id) do update set expense_ratio = excluded.expense_ratio, expense_gross = excluded.expense_gross,
                             management_fee = excluded.management_fee, max_sales_load = excluded.max_sales_load, fees_as_of = excluded.fees_as_of,
                             fees_source = excluded.fees_source, updated_at = now()""",
                        [(c, f.get("net", f.get("gross")), f.get("gross"), f.get("management"), f.get("load"),
                          datetime.strptime(f["filed"], "%Y%m%d").date() if re.fullmatch(r"\d{8}", f.get("filed", "")) else None, SOURCE)
                         for c, f in ((c, plausible(f)) for c, f in fees.items()) if f.get("gross") is not None or f.get("net") is not None])
        conn.commit()
    return {"data_sets": [s[1] for s in sets], "classes_with_fees": len(fees), "classes_named": len(names)}


if __name__ == "__main__":
    print(load())
    sys.exit(0)
