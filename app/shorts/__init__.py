"""Net short positions from regulators that publish them as open data.

    .venv/bin/python -m app.shorts [--source FCA,AMF] [--since 2024-01-01]

Sources (checked 2026-11-09):
- FCA (UK): daily "short positions" spreadsheet in the FCA website's Data section. Numerical datasets there are
  published under the UK Open Government Licence v3.0 (FCA website terms, section 2.2).
  https://www.fca.org.uk/publication/data/short-positions-daily-update.xlsx
- AMF (France): "Historique des positions courtes nettes sur actions rendues publiques depuis le 1er novembre 2012" on
  data.gouv.fr, Licence Ouverte 2.0 (Etalab). The newest CSV is found through the data.gouv.fr API.

Not used:
- Germany: net short positions are published only in the Bundesanzeiger. Its terms restrict automated retrieval, and
  ADR-0004 rules out automating the Bundesanzeiger and Unternehmensregister. Disclosures for German issuers made to
  other regulators (FCA, AMF) are included when those regulators publish them.
- Other regulators (CONSOB, CNMV, AFM, FI) were not evaluated yet.

Published positions are those of 0.5 % of the issued share capital or more (EU Short Selling Regulation, Art. 6; the UK
kept the same threshold). Position holders are legal persons or, rarely, natural persons; natural persons are shown
with their name as published by the regulator (public register under Art. 6 SSR), see docs/self-hosting.md.
"""
from __future__ import annotations

import csv
import io

from datetime import date, datetime

import httpx

from app.db import connect
from app.ingest_esef import UA

FCA_URL = "https://www.fca.org.uk/publication/data/short-positions-daily-update.xlsx"
AMF_DATASET_API = ("https://www.data.gouv.fr/api/1/datasets/"
                   "historique-des-positions-courtes-nettes-sur-actions-rendues-publiques-depuis-le-1er-novembre-2012/")
SOURCES = {
    "FCA": {"name": "Financial Conduct Authority (UK)", "licence": "Open Government Licence v3.0", "url": FCA_URL},
    "AMF": {"name": "Autorité des marchés financiers (France)", "licence": "Licence Ouverte 2.0 (Etalab)",
            "url": "https://www.data.gouv.fr/datasets/historique-des-positions-courtes-nettes-sur-actions-rendues-publiques-depuis-le-1er-novembre-2012"},
}

client = httpx.Client(headers={"User-Agent": UA}, timeout=120, follow_redirects=True)


def _date(v) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v).strip()[:10]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def parse_fca(raw: bytes) -> list[dict]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = ws.iter_rows(values_only=True)
        header = [str(h or "").strip().lower() for h in next(rows, [])]
        try:
            ih, ii, iisin, ip, idt = (header.index("position holder"), header.index("name of share issuer"),
                                      header.index("isin"), header.index("net short position (%)"), header.index("position date"))
        except ValueError:
            continue
        for r in rows:
            if not r or not r[iisin] or r[ip] is None:
                continue
            d = _date(r[idt])
            if not d:
                continue
            out.append({"regulator": "FCA", "holder_name": str(r[ih]).strip(), "holder_lei": None,
                        "issuer_name": str(r[ii]).strip(), "isin": str(r[iisin]).strip().upper()[:12],
                        "position_date": d, "net_short_pct": float(r[ip]), "published_from": None, "published_to": None,
                        "source_url": FCA_URL})
    return out


def amf_csv_url() -> str:
    r = client.get(AMF_DATASET_API)
    r.raise_for_status()
    res = [x for x in r.json()["resources"] if (x.get("format") or "").lower() == "csv"]
    res.sort(key=lambda x: x.get("last_modified") or "", reverse=True)
    if not res:
        raise RuntimeError("AMF dataset has no CSV resource")
    return res[0]["url"]


def parse_amf(text: str, url: str) -> list[dict]:
    out = []
    for r in csv.DictReader(io.StringIO(text), delimiter=";"):
        isin = (r.get("code ISIN") or "").strip().upper()
        d = _date(r.get("Date de debut position"))
        try:
            pct = float((r.get("Ratio") or "").replace(",", "."))
        except ValueError:
            continue
        if len(isin) != 12 or not d:
            continue
        out.append({"regulator": "AMF", "holder_name": (r.get("Detenteur de la position courte nette") or "").strip(),
                    "holder_lei": (r.get("Legal Entity Identifier detenteur") or "").strip() or None,
                    "issuer_name": (r.get("Emetteur / issuer") or "").strip(), "isin": isin, "position_date": d,
                    "net_short_pct": pct, "published_from": _date(r.get("Date de debut de publication position")),
                    "published_to": _date(r.get("Date de fin de publication position")), "source_url": url})
    return out


def store(conn, rows: list[dict], since: date | None = None) -> int:
    erased = {r["holder_name"] for r in conn.execute("select holder_name from short_position_erasures").fetchall()}
    rows = [r for r in rows if (not since or r["position_date"] >= since) and r["holder_name"] not in erased]
    isins = sorted({r["isin"] for r in rows})
    by_isin = {x["value"]: x["company_id"] for x in conn.execute(
        "select distinct on (value) value, company_id from company_identifiers where scheme = 'isin' and value = any(%s)",
        (isins,)).fetchall()}
    n = 0
    with conn.cursor() as cur:
        for r in rows:
            cur.execute(
                """insert into short_positions (regulator, holder_name, holder_lei, issuer_name, isin, company_id, position_date,
                                                net_short_pct, published_from, published_to, source_url)
                   values (%(regulator)s, %(holder_name)s, %(holder_lei)s, %(issuer_name)s, %(isin)s, %(company_id)s,
                           %(position_date)s, %(net_short_pct)s, %(published_from)s, %(published_to)s, %(source_url)s)
                   on conflict (regulator, holder_name, isin, position_date) do update
                     set net_short_pct = excluded.net_short_pct, published_to = excluded.published_to,
                         company_id = excluded.company_id, source_url = excluded.source_url, retrieved_at = now()""",
                {**r, "company_id": by_isin.get(r["isin"])})
            n += 1
    conn.commit()
    return n


def run(sources: list[str], since: date | None = None) -> dict[str, int]:
    stats = {}
    with connect() as conn:
        if "FCA" in sources:
            r = client.get(FCA_URL)
            r.raise_for_status()
            stats["FCA"] = store(conn, parse_fca(r.content), since)
        if "AMF" in sources:
            url = amf_csv_url()
            r = client.get(url)
            r.raise_for_status()
            stats["AMF"] = store(conn, parse_amf(r.content.decode("utf-8-sig", "replace"), url), since)
    return stats

