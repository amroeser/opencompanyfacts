"""Fund look-through from SEC Form N-PORT: what a fund holds, all of it, not only the shares of companies stored here.

    python -m app.funds.lookthrough path/to/YYYYqN_nport.zip      (app.funds runs it after each quarter)

Per filing (one series at one month end): positions and issuers, the mix by asset class, issuer type and country (in % of net
assets, as reported: shorts and derivatives can be negative), the 25 largest issuers with the company stored here when the
LEI, ISIN or CUSIP matches, concentration (top ten, Herfindahl index over issuers, effective number of issuers) and the share of
net assets whose company is stored here (the part a sector look-through can see). The shares of companies stored here are
written to fund_holdings for every filing, so holders of a company and the sectors of a fund rest on the same complete list. Positions of one issuer (several bond
lines, share classes) count as one issuer. The holdings file is not sorted by filing; it is read in PASSES passes, each
keeping only a share of the filings in memory.

Words for the codes come from the SEC's specification (app.funds.labels). Pure helpers: concentration(weights), overlap(a, b), top_mix(d, n). Source: U.S. SEC, Form N-PORT data sets (public domain)."""
from __future__ import annotations

import hashlib
import heapq
import sys
import zlib
from pathlib import Path

from app.funds import _date, _num, _rows, _usd

PASSES = 6
TOP = 25
def concentration(weights: list[float]) -> dict:
    """Weights of issuers in % of net assets (long positions). Top ten, Herfindahl index of the shares among the issuers, and its
    inverse: the number of equally weighted issuers with the same concentration. Pure."""
    w = sorted((x for x in weights if x and x > 0), reverse=True)
    tot = sum(w)
    if not tot:
        return {"top10_pct": None, "hhi": None, "effective_n": None}
    hhi = sum((x / tot) ** 2 for x in w)
    return {"top10_pct": round(sum(w[:10]), 4), "hhi": round(hhi, 6), "effective_n": round(1 / hhi, 1)}


def overlap(a: dict[str, float], b: dict[str, float]) -> dict:
    """a, b: {holding key: % of net assets}. The overlap is the sum of the smaller weight of each common holding: the part of a
    fund that the other one holds too (100 = the same portfolio). a_in_b_pct: the weight of a in holdings that b holds at all,
    whatever the weight there. Pure."""
    common = {k for k in set(a) & set(b) if a[k] > 0 and b[k] > 0}
    both = sorted(((k, min(a[k], b[k])) for k in common), key=lambda x: -x[1])
    return {"overlap_pct": round(sum(x for _, x in both), 4), "a_in_b_pct": round(sum(a[k] for k in common), 4), "common": len(both), "top": both[:15]}


def top_mix(d: dict[str, float], n: int = 12) -> dict[str, float]:
    """The n largest entries, the rest as 'other'; rounded. Pure."""
    items = sorted(d.items(), key=lambda x: -abs(x[1]))
    out = {k: round(v, 4) for k, v in items[:n]}
    rest = sum(v for _, v in items[n:])
    if abs(rest) > 1e-9:
        out["other"] = round(out.get("other", 0.0) + rest, 4)
    return out


def _issuer_key(r: dict) -> str:
    lei, cusip = (r.get("ISSUER_LEI") or "").strip(), (r.get("ISSUER_CUSIP") or "").strip()
    if lei and lei not in ("N/A", "000000000"):
        return "L" + lei
    if cusip and cusip not in ("N/A", "000000000"):
        return "C" + cusip[:6]          # the issuer part of a CUSIP
    return "N" + (r.get("ISSUER_NAME") or "").strip().lower()[:80]


def _part(acc: str) -> int:
    return zlib.crc32(acc.encode()) % PASSES


def _maybe(z, name: str):
    """Rows of a table that an older quarter may not have."""
    return _rows(z, name) if name in z.namelist() else iter(())


def key_hash(k: str) -> int:
    """An issuer key as a signed 64-bit number: fund_weights stores 12 bytes per issuer instead of the key text."""
    return int.from_bytes(hashlib.blake2b(k.encode(), digest_size=8).digest(), "big", signed=True)


def _side_tables(z) -> tuple[dict, dict]:
    """{holding id: (maturity ordinal or 0, coupon or None, in default, fixed)} for debt holdings and {holding id: USD lent}. Keyed by holding,
    so they are read once and looked up while the holdings pass runs."""
    debt: dict[str, tuple] = {}
    for r in _maybe(z, "DEBT_SECURITY.tsv"):
        d = _date(r.get("MATURITY_DATE"))
        debt[r["HOLDING_ID"]] = (d.toordinal() if d else 0, _num(r.get("ANNUALIZED_RATE")), r.get("IS_DEFAULT") == "Y", (r.get("COUPON_TYPE") or "") == "Fixed")
    lent = {r["HOLDING_ID"]: v for r in _maybe(z, "SECURITIES_LENDING.tsv") if r.get("IS_LOAN_BY_FUND") == "Y" and (v := _num(r.get("LOAN_VALUE")))}
    return debt, lent


def debt_profile(acc: list[float], total_pct: float) -> dict | None:
    """acc: [pct with maturity, pct x years, pct with coupon, pct x coupon, pct in default, pct fixed]. Weighted means. Pure."""
    if total_pct <= 0:
        return None
    return {"pct": round(total_pct, 4), "maturity_years": round(acc[1] / acc[0], 2) if acc[0] > 0 else None,
            "coupon": round(acc[3] / acc[2], 3) if acc[2] > 0 else None, "default_pct": round(acc[4], 4), "fixed_pct": round(acc[5], 4)}


def profiles(zip_path: Path, match) -> dict[str, dict]:
    """{accession: profile}. match(row) -> company id or None (by LEI, ISIN, CUSIP)."""
    import zipfile
    out: dict[str, dict] = {}
    z = zipfile.ZipFile(zip_path)
    asof = {r["ACCESSION_NUMBER"]: _date(r.get("REPORT_DATE") or r.get("REPORT_ENDING_PERIOD")) for r in _maybe(z, "SUBMISSION.tsv")}
    debt, lent = _side_tables(z)
    z.close()
    for p in range(PASSES):
        z = zipfile.ZipFile(zip_path)
        acc: dict[str, dict] = {}
        for r in _rows(z, "FUND_REPORTED_HOLDING.tsv"):
            a = r["ACCESSION_NUMBER"]
            if _part(a) != p:
                continue
            f = acc.get(a)
            if f is None:
                d = asof.get(a)
                f = acc[a] = {"positions": 0, "asset": {}, "issuer_type": {}, "country": {}, "issuers": {}, "matched_pct": 0.0, "debt_acc": [0.0] * 6, "debt_pct": 0.0,
                              "lent_usd": 0.0, "level3_pct": 0.0, "restricted_pct": 0.0, "derivatives": {}, "asof": d.toordinal() if d else None}
            pct = _num(r.get("PERCENTAGE")) or 0.0
            f["positions"] += 1
            cat = (r.get("ASSET_CAT") or "").strip() or "OTHER"
            f["asset"][cat] = f["asset"].get(cat, 0.0) + pct
            it = (r.get("ISSUER_TYPE") or "").strip() or "OTHER"
            f["issuer_type"][it] = f["issuer_type"].get(it, 0.0) + pct
            c = (r.get("INVESTMENT_COUNTRY") or "").strip() or "?"
            f["country"][c] = f["country"].get(c, 0.0) + pct
            hid = r.get("HOLDING_ID")
            if (r.get("FAIR_VALUE_LEVEL") or "").strip() == "3":
                f["level3_pct"] += pct
            if r.get("IS_RESTRICTED_SECURITY") == "Y":
                f["restricted_pct"] += pct
            if dc := (r.get("DERIVATIVE_CAT") or "").strip():
                x = f["derivatives"].setdefault(dc, [0, 0.0])
                x[0] += 1
                x[1] += pct
            if hid in lent:
                f["lent_usd"] += lent[hid]
            if (ds := debt.get(hid)) is not None and pct > 0:
                da = f["debt_acc"]
                f["debt_pct"] += pct
                if ds[0] and f["asof"]:
                    da[0] += pct
                    da[1] += pct * max(0.0, (ds[0] - f["asof"]) / 365.25)
                if ds[1] is not None and 0 <= ds[1] < 50:
                    da[2] += pct
                    da[3] += pct * ds[1]
                if ds[2]:
                    da[4] += pct
                if ds[3]:
                    da[5] += pct
            k = _issuer_key(r)
            i = f["issuers"].get(k)
            if i is None:
                hit = match(r)
                i = f["issuers"][k] = [r.get("ISSUER_NAME") or "", (r.get("ISSUER_LEI") or "").strip() or None, (r.get("ISSUER_CUSIP") or "").strip() or None, cat, c, 0.0, 0.0,
                                       hit[0] if hit else None, hit, 0.0, 0.0, 0.0]      # 8 match, 9-11: % / USD / balance of the shares alone
            i[5] += pct
            i[6] += _usd(r)
            if i[7] and cat in ("EC", "EP"):
                f["matched_pct"] += pct
                i[9] += pct
                i[10] += _usd(r)
                i[11] += _num(r.get("BALANCE")) or 0.0
        z.close()
        for a, f in acc.items():
            iss = f.pop("issuers")
            top = heapq.nlargest(TOP, iss.values(), key=lambda x: x[5])
            f["issuers"] = len(iss)
            f.update(concentration([x[5] for x in iss.values()]))
            f["weights"] = sorted(((key_hash(k), x[5]) for k, x in iss.items() if abs(x[5]) >= 1e-6), key=lambda t: -t[1])
            f["top"] = [{"name": x[0][:200], "lei": x[1], "cusip": x[2], "asset": x[3], "country": x[4], "pct": round(x[5], 4), "value_usd": round(x[6], 2), "company_id": x[7]} for x in top]
            f["shares"] = [{"company_id": x[7], "name": x[0][:300], "cusip": x[2], "pct": x[9], "value": x[10], "balance": x[11], "method": x[8][1], "conf": x[8][2]}
                           for x in iss.values() if x[7] and (x[9] or x[10])]
            f["asset"], f["issuer_type"], f["country"] = top_mix(f["asset"], 20), top_mix(f["issuer_type"], 10), top_mix(f["country"], 15)
            f["matched_pct"] = round(f["matched_pct"], 4)
            f["debt"] = debt_profile(f.pop("debt_acc"), f.pop("debt_pct"))
            f["derivatives"] = {k: {"n": v[0], "pct": round(v[1], 4)} for k, v in f["derivatives"].items()}
            out[a] = f
        print(f"pass {p + 1}/{PASSES}: {len(acc)} filings", flush=True)
    return out


def _months(report_date) -> list:
    """The first days of the three months a filing covers, oldest first: N-PORT reports month 1..3 ending with the report date."""
    from datetime import date
    if report_date is None:
        return [None, None, None]
    y, m = report_date.year, report_date.month
    out = []
    for back in (2, 1, 0):
        mm, yy = m - back, y
        while mm < 1:
            mm, yy = mm + 12, yy - 1
        out.append(date(yy, mm, 1))
    return out


def risk_of(i: dict, rates: list[dict], index: str | None, f: dict) -> dict:
    """The risk figures of one filing from FUND_REPORTED_INFO (i), INTEREST_RATE_RISK (rates) and the holdings pass (f). Pure."""
    tenors = ("3MON", "1YR", "5YR", "10YR", "30YR")
    lab = ("3m", "1y", "5y", "10y", "30y")

    def curve(prefix: str, suffix: str, row: dict) -> dict | None:
        v = {lab[n]: _num(row.get(f"{prefix}_{t}_{suffix}")) for n, t in enumerate(tenors)}
        return v if any(x for x in v.values()) else None
    borrow = sum(_num(i.get(k)) or 0.0 for k in ("BORROWING_PAY_WITHIN_1YR", "BORROWING_PAY_AFTER_1YR"))
    return {"dv01": {r.get("CURRENCY_CODE") or "?": c for r in rates if (c := curve("INTRST_RATE_CHANGE", "DV01", r))} or None,
            "dv100": {r.get("CURRENCY_CODE") or "?": c for r in rates if (c := curve("INTRST_RATE_CHANGE", "DV100", r))} or None,
            "spread_ig": curve("CREDIT_SPREAD", "INVEST", i), "spread_hy": curve("CREDIT_SPREAD", "NONINVEST", i),
            "borrowings": borrow or None, "lent_usd": round(f["lent_usd"], 2) or None, "level3_pct": round(f["level3_pct"], 4),
            "restricted_pct": round(f["restricted_pct"], 4), "derivatives": f["derivatives"] or None,
            "index": index if index and index.upper() != "N/A" else None}


def is_etf(series_name: str, registrant: str) -> bool:
    t = f" {series_name} {registrant} ".lower()
    return " etf" in t or "exchange-traded" in t or "exchange traded" in t


def load(zip_path: Path) -> dict:
    """Profiles of every filing of the quarter; a fund is stored even when it holds no company stored here. With them: the
    three months of flows and class returns, the risk figures and every issuer's weight. Marks the newest filing of each series."""
    import json
    import zipfile

    from app.db import connect
    from app.funds import matcher
    with connect() as conn:
        match = matcher(conn, zipfile.ZipFile(zip_path))
    prof = profiles(zip_path, match)
    z = zipfile.ZipFile(zip_path)
    info = {r["ACCESSION_NUMBER"]: r for r in _rows(z, "FUND_REPORTED_INFO.tsv")}
    reg = {r["ACCESSION_NUMBER"]: r for r in _rows(z, "REGISTRANT.tsv")}
    sub = {r["ACCESSION_NUMBER"]: r for r in _rows(z, "SUBMISSION.tsv")}
    rates: dict[str, list[dict]] = {}
    for r in _maybe(z, "INTEREST_RATE_RISK.tsv"):
        rates.setdefault(r["ACCESSION_NUMBER"], []).append(r)
    rets: dict[str, list[dict]] = {}
    for r in _maybe(z, "MONTHLY_TOTAL_RETURN.tsv"):
        rets.setdefault(r["ACCESSION_NUMBER"], []).append(r)
    index = {r["ACCESSION_NUMBER"]: (r.get("DESIGNATED_INDEX_NAME") or "").strip() for r in _maybe(z, "FUND_VAR_INFO.tsv")}
    z.close()
    n = 0
    with connect() as conn:
        for acc, f in prof.items():
            i, g, s = info.get(acc, {}), reg.get(acc, {}), sub.get(acc, {})
            name = (_given(i.get("SERIES_NAME")) or _given(g.get("REGISTRANT_NAME")) or acc)[:300]
            series = series_key(i.get("SERIES_ID"), g.get("CIK"))
            rdate = _date(s.get("REPORT_DATE") or s.get("REPORT_ENDING_PERIOD"))
            row = conn.execute(
                """insert into funds (series_id, filer_cik, name, report_date, total_net_assets, accession, registrant, is_etf, filing_date, sub_type, total_assets, total_liabilities)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (accession) do update set name = excluded.name, report_date = excluded.report_date, total_net_assets = excluded.total_net_assets,
                     registrant = excluded.registrant, is_etf = excluded.is_etf, filing_date = excluded.filing_date, sub_type = excluded.sub_type,
                     total_assets = excluded.total_assets, total_liabilities = excluded.total_liabilities returning id::text""",
                (series, g.get("CIK") or None, name, rdate, _num(i.get("NET_ASSETS")), acc,
                 (g.get("REGISTRANT_NAME") or "")[:300] or None, is_etf(name, g.get("REGISTRANT_NAME") or ""), _date(s.get("FILING_DATE")), s.get("SUB_TYPE") or None,
                 _num(i.get("TOTAL_ASSETS")), _num(i.get("TOTAL_LIABILITIES")))).fetchone()
            fid = row["id"]
            conn.execute(
                """insert into fund_profiles (fund_id, positions, issuers, top10_pct, hhi, effective_n, matched_pct, asset_mix, issuer_mix, country_mix, top, risk, debt)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (fund_id) do update set positions = excluded.positions, issuers = excluded.issuers, top10_pct = excluded.top10_pct, hhi = excluded.hhi,
                     effective_n = excluded.effective_n, matched_pct = excluded.matched_pct, asset_mix = excluded.asset_mix, issuer_mix = excluded.issuer_mix,
                     country_mix = excluded.country_mix, top = excluded.top, risk = excluded.risk, debt = excluded.debt, updated_at = now()""",
                (fid, f["positions"], f["issuers"], f["top10_pct"], f["hhi"], f["effective_n"], f["matched_pct"], json.dumps(f["asset"]), json.dumps(f["issuer_type"]),
                 json.dumps(f["country"]), json.dumps(f["top"]), json.dumps(risk_of(i, rates.get(acc, []), index.get(acc), f)), json.dumps(f["debt"]) if f["debt"] else None))
            agg: dict[str, dict] = {}          # one row per company and fund, as app.funds stores it
            for h in f["shares"]:
                a = agg.setdefault(h["company_id"], {**h, "pct": 0.0, "value": 0.0, "balance": 0.0})
                a["pct"] += h["pct"]
                a["value"] += h["value"]
                a["balance"] += h["balance"]
                a["conf"] = max(a["conf"], h["conf"])
            conn.execute("delete from fund_holdings where fund_id = %s", (fid,))
            months = _months(rdate)
            with conn.cursor() as cur:
                cur.executemany("""insert into fund_holdings (fund_id, company_id, issuer_name, cusip, isin, balance, value_usd, pct_of_nav, match_method, match_confidence)
                                   values (%s, %s, %s, %s, null, %s, %s, %s, %s, %s) on conflict do nothing""",
                                [(fid, cid, a["name"], a["cusip"], a["balance"], a["value"], a["pct"], a["method"], a["conf"]) for cid, a in agg.items()])
                if months[0]:
                    cur.executemany("""insert into fund_months (fund_id, month, sales, reinvestment, redemption, realized, unrealized) values (%s, %s, %s, %s, %s, %s, %s)
                                       on conflict (fund_id, month) do update set sales = excluded.sales, reinvestment = excluded.reinvestment, redemption = excluded.redemption,
                                         realized = excluded.realized, unrealized = excluded.unrealized""",
                                    [(fid, months[k - 1], _num(i.get(f"SALES_FLOW_MON{k}")), _num(i.get(f"REINVESTMENT_FLOW_MON{k}")), _num(i.get(f"REDEMPTION_FLOW_MON{k}")),
                                      _num(i.get(f"NET_REALIZE_GAIN_NONDERIV_MON{k}")), _num(i.get(f"NET_UNREALIZE_AP_NONDERIV_MON{k}"))) for k in (1, 2, 3)])
                    cur.executemany("""insert into fund_returns (fund_id, class_id, month, return_pct) values (%s, %s, %s, %s)
                                       on conflict (fund_id, class_id, month) do update set return_pct = excluded.return_pct""",
                                    [(fid, r["CLASS_ID"], months[k - 1], v) for r in rets.get(acc, []) if r.get("CLASS_ID")
                                     for k in (1, 2, 3) if (v := _num(r.get(f"MONTHLY_TOTAL_RETURN{k}"))) is not None and abs(v) < 1000])
                cur.execute("""insert into fund_weights (fund_id, keys, pct) values (%s, %s, %s)
                               on conflict (fund_id) do update set keys = excluded.keys, pct = excluded.pct""",
                            (fid, [k for k, _ in f["weights"]], [round(w, 5) for _, w in f["weights"]]))
            n += 1
            if n % 2000 == 0:
                conn.commit()
        mark_latest(conn)
        conn.commit()
    return {"filings": len(prof), "stored": n}


PLACEHOLDERS = {"N/A", "NA", "NONE", "NULL", "NAN", "-", "0"}


def _given(v: str | None) -> str | None:
    """A field as filed, or None for the empty and 'N/A' placeholders (the SPDR trusts file their series name as N/A)."""
    v = (v or "").strip()
    return v if v and v.upper() not in PLACEHOLDERS else None


def series_key(series_id: str | None, cik: str | None) -> str | None:
    """The fund a filing belongs to: its SEC series, or for a trust without series (unit investment trusts such as SPY, QQQ,
    DIA file one portfolio per registrant) the registrant's CIK. Pure."""
    s = _given(series_id)
    if s:
        return s
    c = _given(cik)
    return f"CIK{c.lstrip('0')}" if c else None


def mark_latest(conn) -> None:
    """is_latest: the newest filing of each series (an amendment of the same date wins over the original). A trust that filed
    without series id in some quarters and with one in others is one fund: its CIK key becomes the series it used."""
    conn.execute("""with one as (select filer_cik, min(series_id) as s from funds where series_id not like 'CIK%%' and filer_cik is not null
                                 group by 1 having count(distinct series_id) = 1)
                    update funds f set series_id = one.s from one
                    where f.series_id = 'CIK' || ltrim(one.filer_cik, '0') and f.filer_cik = one.filer_cik""")
    conn.execute("""with l as (select distinct on (coalesce(series_id, accession)) id from funds
                               order by coalesce(series_id, accession), report_date desc nulls last, filing_date desc nulls last, accession desc)
                    update funds f set is_latest = (f.id in (select id from l)) where f.is_latest is distinct from (f.id in (select id from l))""")


if __name__ == "__main__":
    print(load(Path(sys.argv[1])))
