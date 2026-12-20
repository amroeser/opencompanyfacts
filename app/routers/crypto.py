"""Crypto: daily closes of the largest crypto assets and companies' crypto holdings read from their filings (app/crypto).

Provider prices (CoinPaprika, CoinGecko) are shown with their attribution and never exported. Holdings come from SEC
XBRL frames and the companies' own report text; their value now, the share of market capitalisation (and its inverse,
mNAV) and the sensitivity to a 10 % move are computed per request.
"""
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query

from app.crypto import ATTRIBUTION
from app.crypto import holdings as H
from app.db import connect
from app.i18n import tl
from app.main import _company_id

router = APIRouter(tags=["crypto"])

SOURCE_LABELS = {"sec_xbrl": ("SEC XBRL (crypto assets at fair value, ASU 2023-08)", "SEC-XBRL (Krypto-Vermögenswerte zum beizulegenden Zeitwert, ASU 2023-08)"),
                 "report_text": ("Holding sentence in the report text", "Bestandsangabe im Berichtstext")}


def _attribution(providers) -> list[str]:
    return [ATTRIBUTION[p] for p in sorted({p for p in providers if p in ATTRIBUTION})] or [ATTRIBUTION["coinpaprika"]]


def method_text() -> str:
    return tl("Value now: units held times the latest daily close where the report states the units, else the fair value the "
              "report states. Share of market cap: that value over the company's market capitalisation (USD converted at the ECB "
              "reference rate); mNAV is the inverse. Sensitivity: change of that share for a 10 % move in the crypto price.",
              "Wert heute: gehaltene Einheiten mal letzter Tagesschlusskurs, wo der Bericht die Einheiten nennt, sonst der im "
              "Bericht genannte beizulegende Zeitwert. Anteil an der Marktkapitalisierung: dieser Wert geteilt durch die "
              "Marktkapitalisierung (USD zum EZB-Referenzkurs umgerechnet); mNAV ist der Kehrwert. Sensitivität: Änderung dieses "
              "Anteils bei einer Kursbewegung der Kryptowerte um 10 %.")


@router.get("/v1/crypto/assets")
def assets():
    """The tracked crypto assets (automatic top list) with their latest close and changes."""
    with connect() as conn:
        rows = conn.execute(
            """select a.id, a.symbol, a.name, a.rank, a.market_cap_usd, p.date, p.close_usd, p.provider,
                      (select close_usd from crypto_prices q where q.asset_id = a.id and q.date <= p.date - 1 order by date desc limit 1) as prev,
                      (select close_usd from crypto_prices q where q.asset_id = a.id and q.date <= p.date - 30 order by date desc limit 1) as prev30
               from crypto_assets a left join lateral (select date, close_usd, provider from crypto_prices p where p.asset_id = a.id
                                                       order by date desc limit 1) p on true
               where a.tracked order by a.rank""").fetchall()
        excluded = conn.execute("select symbol, name, excluded_reason from crypto_assets where excluded_reason is not null order by rank").fetchall()
    chg = lambda a, b: (a / b - 1) if a and b else None  # noqa: E731
    return {"items": [{"id": r["id"], "symbol": r["symbol"], "name": r["name"], "rank": r["rank"], "market_cap_usd": r["market_cap_usd"],
                       "date": r["date"].isoformat() if r["date"] else None, "close_usd": r["close_usd"], "change_1d": chg(r["close_usd"], r["prev"]),
                       "change_30d": chg(r["close_usd"], r["prev30"]), "provider": r["provider"]} for r in rows],
            "excluded": [{"symbol": r["symbol"], "name": r["name"], "reason": r["excluded_reason"],
                          "label": tl("stablecoin", "Stablecoin") if r["excluded_reason"] == "pegged" else tl("copy of a larger asset", "Abbild eines größeren Werts")}
                         for r in excluded],
            "calendar": "XCRY", "attribution": _attribution(r["provider"] for r in rows),
            "note": tl("Daily close at 00:00 UTC; crypto trades every day. Prices are not exported.",
                       "Tagesschluss um 00:00 UTC; Krypto wird täglich gehandelt. Kurse werden nicht exportiert.")}


@router.get("/v1/crypto/assets/{asset_id}/prices")
def asset_prices(asset_id: str, start: date | None = Query(None, alias="from")):
    start = start or date.today() - timedelta(days=365)
    with connect() as conn:
        a = conn.execute("select id, symbol, name from crypto_assets where id = %s or upper(symbol) = upper(%s) order by tracked desc limit 1",
                         (asset_id, asset_id)).fetchone()
        if not a:
            raise HTTPException(404, tl("Crypto asset not found", "Kryptowert nicht gefunden"))
        bars = conn.execute("select date, close_usd, volume_usd, provider from crypto_prices where asset_id = %s and date >= %s order by date",
                            (a["id"], start)).fetchall()
    return {"id": a["id"], "symbol": a["symbol"], "name": a["name"], "currency": "USD",
            "bars": [{"date": b["date"].isoformat(), "close": b["close_usd"], "volume": b["volume_usd"]} for b in bars],
            "attribution": _attribution(b["provider"] for b in bars)}


def _market_cap(conn, cid: str) -> tuple[float | None, str | None]:
    r = conn.execute("select value, currency from market_metrics where company_id = %s and code = 'market_cap' order by price_date desc limit 1",
                     (cid,)).fetchone()
    return (r["value"], r["currency"]) if r else (None, None)


def _holding_row(r: dict) -> dict:
    url = (f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={r['cik']}&type=10-&dateb=&owner=include&count=40"
           if r.get("cik") and r["source"] == "sec_xbrl" else None)
    return {"as_of": r["as_of"].isoformat(), "asset": r["asset"], "quantity": r["quantity"], "fair_value": r["fair_value"],
            "cost_basis": r["cost_basis"], "currency": r["currency"], "source": r["source"],
            "source_label": tl(*SOURCE_LABELS[r["source"]]), "concept": r["concept"], "accession": r["accession"],
            "filing_id": r["filing_id"], "excerpt": r["excerpt"], "source_url": url,
            "platform_operator": r["platform_operator"]}


def _value(conn, cid: str, rows: list[dict], closes: dict) -> dict | None:
    p = H.position(rows, closes)
    if p is None:
        return None
    cap, cur = _market_cap(conn, cid)
    p = H.with_market(p, cap, cur, H.fx_rate(conn, "USD", cur) if cur else None)
    p["as_of"] = p["as_of"].isoformat()
    if p.get("price_date"):
        p["price_date"] = p["price_date"].isoformat()
    p["basis_label"] = (tl("units times latest close", "Einheiten mal letzter Schlusskurs") if p["basis"] == "quantity_x_latest_close"
                        else tl("fair value as reported", "beizulegender Zeitwert laut Bericht"))
    return p


SELECT = """select h.company_id::text, h.as_of, h.asset, h.quantity, h.fair_value, h.cost_basis, h.currency, h.source, h.concept, h.accession,
                   h.filing_id::text, h.excerpt, h.platform_operator, c.cik, c.name, c.slug,
                   (select m.sic = any(%s) from sec_company_meta m where m.cik = c.cik limit 1) as fund
            from company_crypto_holdings h join companies c on c.id = h.company_id"""
FUND_SIC = ["6221"]   # commodity trusts: the spot crypto ETFs and trusts, which hold coins by design


@router.get("/v1/companies/{key}/crypto-holdings")
def company_holdings(key: str):
    with connect() as conn:
        cid = _company_id(conn, key)
        rows = conn.execute(SELECT + " where h.company_id = %s order by h.as_of desc, h.asset", (FUND_SIC, cid)).fetchall()
        closes = H.latest_closes(conn) if rows else {}
        latest = _value(conn, cid, rows, closes) if rows else None
    platform = any(r["platform_operator"] for r in rows)
    return {"company_id": cid, "holdings": [_holding_row(r) for r in rows], "latest": latest, "method": method_text(),
            "platform_operator": platform, "investment_vehicle": any(r["fund"] for r in rows),
            "platform_note": tl("Broker or crypto platform: the reported value may include assets held for customers.",
                                "Broker oder Krypto-Plattform: Der gemeldete Wert kann für Kunden gehaltene Bestände enthalten.") if platform else None,
            "attribution": _attribution(c["provider"] for c in closes.values()) if latest and latest["basis"] == "quantity_x_latest_close" else []}


@router.get("/v1/crypto/holders")
def holders(limit: int = Query(50, ge=1, le=500), asset: str | None = None, include_platforms: bool = False,
            include_funds: bool = False):
    """Companies ranked by the value of their latest crypto holding. Brokers and crypto platforms whose tagged value may
    include customers' assets are left out unless include_platforms is set; spot crypto ETFs and trusts (SIC 6221) unless
    include_funds is set."""
    with connect() as conn:
        rows = conn.execute(SELECT + " where h.as_of >= current_date - 550 order by h.company_id, h.as_of desc", (FUND_SIC,)).fetchall()
        closes = H.latest_closes(conn)
        by: dict[str, list[dict]] = {}
        for r in rows:
            by.setdefault(r["company_id"], []).append(r)
        out = []
        for cid, rs in by.items():
            if asset and not any(r["asset"] == asset.upper() for r in rs):
                continue
            if not include_platforms and any(r["platform_operator"] for r in rs):
                continue
            if not include_funds and any(r["fund"] for r in rs):
                continue
            v = _value(conn, cid, rs, closes)
            if v and v.get("value_usd"):
                out.append({"company_id": cid, "name": rs[0]["name"], "slug": rs[0]["slug"], **v,
                            "sources": sorted({r["source"] for r in rs if r["as_of"].isoformat() == v["as_of"]}),
                            "platform_operator": any(r["platform_operator"] for r in rs)})
    out.sort(key=lambda x: -(x["value_usd"] or 0))
    return {"items": out[:limit], "total": len(out), "method": method_text(), "attribution": _attribution(c["provider"] for c in closes.values())}
