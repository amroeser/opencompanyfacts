"""Inline XBRL (iXBRL) facts straight from an ESEF XHTML report, without the taxonomy package.

    .venv/bin/python -m app.financials_pdf.ixbrl          # ESEF reports from issuer websites that have no facts yet
    .venv/bin/python -m app.financials_pdf.ixbrl --all    # every one again

German issuers publish their ESEF report (a ZIP package or the XHTML) on their own investor-relations website;
filings.xbrl.org has no German filings (checked again 2026-12-01: country DE, count 0) and the ESAP portal is not
open yet. app.discover_reports finds those files, app.ingest_ir stores them (source de_issuer_ir, the XHTML as the
'main' document). This module reads the ix:nonFraction tags: concept, context, unit, scale and sign, and the
ix:resources section holds the contexts and units. Every fact without dimensions goes to xbrl_facts (the
/facts endpoint); consolidated totals are standardised with the same IFRS concept mapping as the filings.xbrl.org
pipeline (app.facts.CONCEPTS), in the currency of the fact's unit. The fiscal year end comes from the filing, else
from the facts themselves (the latest end date of a one-year duration). Runs in the worker after every ingest.
"""
from __future__ import annotations

import re
import sys
import time
from collections import Counter
from datetime import date

import psycopg
from lxml import etree

from app.facts import CONCEPTS, INSTANT, MAPPING_VERSION

NS = {
    "ix": "http://www.xbrl.org/2013/inlineXBRL",
    "xbrli": "http://www.xbrl.org/2003/instance",
    "xbrldi": "http://xbrl.org/2006/xbrldi",
}
OBJECTS_ROOT = None  # set by run()


def parse_number(text: str, fmt: str | None) -> float | None:
    t = (text or "").strip()
    if not t or t in {"-", "–", "—"}:
        return 0.0 if t else None
    fmt = (fmt or "").lower()
    if "numcommadecimal" in fmt or "num-comma-decimal" in fmt:
        t = t.replace(".", "").replace(" ", "").replace(" ", "").replace(",", ".")
    else:  # numdotdecimal and fixed-zero etc.
        t = t.replace(",", "").replace(" ", "").replace(" ", "")
    if "zerodash" in fmt or "fixed-zero" in fmt:
        return 0.0
    try:
        return float(re.sub(r"[^0-9.]", "", t))
    except ValueError:
        return None


def contexts(root) -> dict[str, dict]:
    out = {}
    for ctx in root.iter("{%s}context" % NS["xbrli"]):
        cid = ctx.get("id")
        has_dims = ctx.find(".//xbrli:segment", NS) is not None or ctx.find(".//xbrli:scenario", NS) is not None
        inst = ctx.find(".//xbrli:instant", NS)
        start = ctx.find(".//xbrli:startDate", NS)
        end = ctx.find(".//xbrli:endDate", NS)
        out[cid] = {
            "dims": has_dims,
            "instant": date.fromisoformat(inst.text.strip()[:10]) if inst is not None else None,
            "start": date.fromisoformat(start.text.strip()[:10]) if start is not None else None,
            "end": date.fromisoformat(end.text.strip()[:10]) if end is not None else None,
        }
    return out


def units(root) -> dict[str, str]:
    """Unit id -> ISO currency of its (numerator) measure ("iso4217:EUR" -> "EUR"), or "" for pure/shares units."""
    out = {}
    for u in root.iter("{%s}unit" % NS["xbrli"]):
        measures = [(m.text or "").strip() for m in u.iter("{%s}measure" % NS["xbrli"])]
        cur = next((m.split(":", 1)[1] for m in measures if m.lower().startswith("iso4217:")), "")
        out[u.get("id")] = cur.upper()[:3]
    return out


def facts(path) -> list[dict]:
    parser = etree.XMLParser(huge_tree=True, recover=True)
    root = etree.parse(str(path), parser).getroot()
    if root is None:
        return []
    ctx = contexts(root)
    unit_cur = units(root)
    out = []
    for el in root.iter("{%s}nonFraction" % NS["ix"]):
        name = el.get("name", "")
        if ":" not in name:
            continue
        c = ctx.get(el.get("contextRef"))
        if not c:
            continue
        v = parse_number("".join(el.itertext()), el.get("format"))
        if v is None:
            continue
        scale = int(el.get("scale") or 0)
        v = v * (10 ** scale)
        if el.get("sign") == "-":
            v = -v
        unit = el.get("unitRef", "")
        out.append({"concept": name, "value": v, "unit": unit, "currency": unit_cur.get(unit, ""), "dims": c["dims"],
                    "instant": c["instant"], "start": c["start"], "end": c["end"], "decimals": el.get("decimals")})
    return out


def fiscal_year_end(fs: list[dict], fy: int | None = None) -> date | None:
    """The report's fiscal year end from its facts: the most frequent end date among one-year durations without
    dimensions, the latest one on a tie (the current year is tagged as often as the prior year). With the filing's fiscal
    year, an end date of that year (or the year after, "2024/25") wins when it is tagged at least half as often: the prior year
    may be tagged once more (Aroundtown 2025: 69 against 68, and 2024 was stored as 2025). Pure."""
    ends = Counter(x["end"] for x in fs if not x["dims"] and x["start"] and x["end"]
                   and 330 <= (x["end"] - x["start"]).days <= 380)
    if not ends:
        return None
    top = max(ends.values())
    if fy:
        own = [d for d, n in ends.items() if n * 2 >= top and (d.year == fy or d.year == fy + 1 and not any(e.year == fy for e in ends))]
        if own:
            return max(own)
    return max(d for d, n in ends.items() if n == top)


def standardised(fs: list[dict], pe: date) -> dict[str, tuple[float, str, str]]:
    """line item code -> (value, concept, currency) for the fiscal year ending pe, by the CONCEPTS priority. Pure."""
    wanted = {c: code for code, cs in CONCEPTS.items() for c in cs}
    best: dict[str, tuple[int, float, str, str]] = {}
    for x in fs:
        code = wanted.get(x["concept"])
        end = x["instant"] or x["end"]
        if x["dims"] or not code or end != pe:
            continue
        if code not in INSTANT and (x["start"] is None or not 330 <= (end - x["start"]).days <= 380):
            continue
        prio = CONCEPTS[code].index(x["concept"])
        if code not in best or prio < best[code][0]:
            best[code] = (prio, x["value"], x["concept"], x["currency"])
    return {code: (v, concept, cur) for code, (_, v, concept, cur) in best.items()}


def run(conn, everything: bool = False, slug: str | None = None) -> dict:
    from pathlib import Path

    objects = Path(__file__).resolve().parent.parent.parent / "data" / "objects"
    rows = conn.execute(
        """select f.id, f.company_id, f.fiscal_year, f.period_end, d.storage_key, c.name
           from filings f join filing_documents d on d.filing_id = f.id and d.role = 'main'
           join companies c on c.id = f.company_id join sources s on s.id = f.source_id
           where s.key = 'de_issuer_ir' and d.mime_type = 'application/xhtml+xml'
             and (%s::text is null or c.slug = %s)
             and (%s or not exists (select 1 from xbrl_facts x where x.filing_id = f.id)
                  -- stored once under a year that is not its own: read again
                  or exists (select 1 from financial_values v where v.source_filing_id = f.id and v.known_to is null and v.method = 'xbrl'
                             and v.fiscal_period = 'FY' and extract(year from v.period_end) < v.fiscal_year))""", (slug, slug, everything)
    ).fetchall()
    conn.commit()
    codes = {r["code"] for r in conn.execute("select code from line_item_definitions").fetchall()}
    stats = Counter()
    for f in rows:
        try:
            fs = facts(objects / f["storage_key"])
        except (OSError, etree.Error) as e:
            print(f"  iXBRL {f['name']}: unreadable ({type(e).__name__})")
            stats["unreadable"] += 1
            continue
        if not fs:
            print(f"  iXBRL {f['name']} FY{f['fiscal_year']}: no ix:nonFraction tags; the file is a plain XHTML rendering, not inline XBRL")
            stats["no inline XBRL"] += 1
            continue
        for attempt in range(4):
            try:
                stored, written, fy = _store(conn, f, fs, codes)
                break
            except psycopg.errors.LockNotAvailable:
                conn.rollback()  # another job writes the same company's figures: wait, then try again
                time.sleep(20 * (attempt + 1))
        else:
            print(f"  iXBRL {f['name']}: rows stayed locked, next run")
            stats["locked"] += 1
            continue
        stats["reports"] += 1
        stats["facts"] += stored
        stats["values"] += written
        print(f"  iXBRL {f['name']} FY{fy}: {len(fs)} facts, {stored} without dimensions stored, {written} standardised values")
    return dict(stats)


def _store(conn, f: dict, fs: list[dict], codes: set[str]) -> tuple[int, int, int | None]:
    """xbrl_facts and standardised values of one report in one short transaction (lock_timeout 5 s)."""
    if True:
        pe = f["period_end"] or fiscal_year_end(fs, f["fiscal_year"])
        fy = f["fiscal_year"] or (pe.year if pe else None)
        if pe and fy and pe.year not in (fy, fy + 1):
            pe = None  # the report has no facts of the year it is filed under
        conn.execute("set local lock_timeout = '5s'")
        conn.execute("delete from xbrl_facts where filing_id = %s", (f["id"],))
        stored = 0
        with conn.cursor() as cur:
            for x in fs:
                if x["dims"]:
                    continue
                end = x["instant"] or x["end"]
                tax, local = x["concept"].split(":", 1)
                cur.execute(
                    """insert into xbrl_facts (filing_id, company_id, taxonomy, concept, period_start, period_end, instant,
                                               dimensions, unit, value, decimals) values (%s,%s,%s,%s,%s,%s,%s,'{}',%s,%s,%s)""",
                    (f["id"], f["company_id"], tax, local, x["start"], end, x["instant"] is not None,
                     x["unit"][:40], x["value"], int(x["decimals"]) if (x["decimals"] or "").lstrip("-").isdigit() else None),
                )
                stored += 1
        written = 0
        for code, (value, concept, currency) in (standardised(fs, pe).items() if pe and fy else []):
            if code not in codes:
                continue
            tax, local = concept.split(":", 1)
            fact = conn.execute("select id from xbrl_facts where filing_id = %s and taxonomy = %s and concept = %s and period_end = %s limit 1",
                                (f["id"], tax, local, pe)).fetchone()
            conn.execute(
                """update financial_values set known_to = now() where company_id = %s and line_item_code = %s and fiscal_year = %s
                   and fiscal_period = 'FY' and consolidation = 'consolidated' and known_to is null""",
                (f["company_id"], code, fy),
            )
            conn.execute(
                """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                 accounting_standard, source_filing_id, source_fact_id, method, mapping_version, confidence)
                   values (%s,%s,%s,'FY',%s,%s,%s,'ifrs',%s,%s,'xbrl',%s,0.99)""",
                (f["company_id"], code, fy, pe, value, currency or "N/A", f["id"], fact["id"] if fact else None, MAPPING_VERSION),
            )
            written += 1
        from app import basis
        basis.apply(conn, f["company_id"])
        conn.commit()  # one short transaction per report
    return stored, written, fy


def main(argv: list[str]) -> int:
    from app.db import connect

    with connect() as conn:
        print(run(conn, everything="--all" in argv, slug=argv[argv.index("--company") + 1] if "--company" in argv else None))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
