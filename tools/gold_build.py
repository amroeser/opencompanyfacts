"""Builds the pinned inputs of the financial-figures gold set (tests/gold/financials_pdf) from an export of the database.

Not part of CI: run by hand when the gold set grows. It never derives an expected value from an extractor. The expected
values are XBRL facts (ESEF for the European reports, SEC company facts for the US 10-Ks) as stored by app.ingest_esef /
app.ingest_ir / app.ingest_edgar (method 'xbrl'), and each one is kept only when the excerpt prints it.

Export (read-only, psql -At against the database; one JSON document per file):
  targets.json   filings with their XBRL key figures, see TARGETS_SQL
  full_<text_id>.json   the chunks of each filing text, ordered by char_start (filing_chunks.content concatenated = the text)

  python tools/gold_build.py financials EXPORT_DIR [--write]
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLD = ROOT / "tests" / "gold" / "financials_pdf"

TARGETS_SQL = """
select json_agg(t) from (
 select f.id::text filing_id, c.slug, c.name, c.country_code cc, f.fiscal_year fy, f.source_url, f.language_code lang, ft.id::text text_id,
        ft.storage_key, ft.converter,
  (select json_agg(json_build_object('fy', v.fiscal_year, 'code', v.line_item_code, 'value', v.value, 'currency', v.currency,
      'period_end', v.period_end, 'src_filing', sf.source_filing_id, 'src_url', sf.source_url, 'src_form', sf.source_form))
     from financial_values v left join filings sf on sf.id = v.source_filing_id
     where v.company_id = f.company_id and v.fiscal_year in (f.fiscal_year, f.fiscal_year - 1) and v.fiscal_period = 'FY'
       and v.method = 'xbrl' and v.known_to is null and v.consolidation = 'consolidated'
       and v.line_item_code in ('revenue', 'net_income', 'total_assets', 'total_equity')) truth
 from filing_texts ft join filings f on f.id = ft.filing_id join companies c on c.id = f.company_id
 join filing_types ty on ty.id = f.filing_type_id and ty.code = 'AR'
 where ft.is_current and f.id = any(%(filings)s)) t
"""

# statement pages of the PDF reports, chosen by reading the page heads (title + first rows); IS = income statement, BS = balance sheet
PDF_PAGES = {
    "airbus-se": {"IS": [4], "BS": [6, 7]},
    "fresenius-medical-care": {"IS": [242], "BS": [243]},
    "beiersdorf": {"IS": [233], "BS": [235]},
    "deutsche-bank": {"IS": [457], "BS": [459]},
    "k-s-aktiengesellschaft": {"IS": [240], "BS": [242, 243]},
    "sma-solar-technology-ag": {"IS": [179], "BS": [180]},
    "aroundtown-sa": {"IS": [206], "BS": [208, 209]},
    "aixtron-se": {"IS": [223], "BS": [225]},
    "grand-city-properties-s-a": {"IS": [188], "BS": [190, 191]},
    "sixt-se": {"IS": [137], "BS": [138]},
}
# 10-K text has no page markers: the statement is cut from its heading to the end of its table
US_HEAD = {"IS": re.compile(r"(?im)^.{0,80}consolidated statements? of (?:consolidated )?(?:earnings|income|operations)(?! and comprehensive)(?!.{0,40}comprehensive)"),
           "BS": re.compile(r"(?im)^.{0,80}(?:consolidated balance sheets?|consolidated statements? of (?:financial condition|financial position|condition))")}
CODES = {"IS": ("revenue", "net_income"), "BS": ("total_assets", "total_equity")}
PAGE = re.compile(r"<!--\s*page\s+(\d+)\s*-->")


def printed_forms(value: float) -> set[str]:
    """How an amount can be printed: in units, thousands or millions, 0-2 decimals, English or German grouping."""
    v, out = abs(float(value)), set()
    for div in (1.0, 1e3, 1e6, 1e9):
        x = v / div
        for dec in (0, 1, 2):
            if dec == 0 and abs(x - round(x)) > 1e-9 * max(1, x):
                continue
            if dec and abs(round(x, dec) - x) > 1e-9 * max(1, x):
                continue
            s = f"{x:,.{dec}f}"
            if len(s.replace(",", "").replace(".", "")) < 3:
                continue
            out |= {s, s.replace(",", "X").replace(".", ",").replace("X", "."), s.replace(",", " ")}
    return out


def is_printed(text: str, value: float) -> bool:
    return any(re.search(rf"(?<![\d.,]){re.escape(f)}(?![\d]|[.,]\d)", text) for f in printed_forms(value))


def full_text(export: Path, text_id: str) -> str:
    return "".join(c["content"] for c in json.loads((export / f"full_{text_id}.json").read_text()))


def split_pages(md: str) -> dict[int, str]:
    parts = PAGE.split(md)
    return {int(parts[i]): parts[i + 1].strip("\n") for i in range(1, len(parts), 2)}


def us_region(md: str, st: str, truth: list[dict]) -> str | None:
    """The statement's heading and its table: the occurrence whose table prints most of the expected amounts."""
    best = None
    for m in US_HEAD[st].finditer(md):
        seg = md[m.start():m.start() + 12000]
        rows, end = 0, 0
        for lm in re.finditer(r"[^\n]*\n?", seg):
            line = lm.group(0)
            if line.startswith("|"):
                rows += 1
                end = lm.end()
            elif rows >= 6 and line.strip() and not line.startswith("|"):
                break
        if rows < 6:
            continue
        cut = seg[:end].rstrip()
        hits = sum(1 for t in truth if is_printed(cut, t["value"]))
        if hits and (best is None or hits > best[0]):
            best = (hits, cut)
    return best[1] if best else None


def build(export: Path) -> tuple[list[dict], list[dict]]:
    docs, cases = [], []
    for t in json.loads((export / "targets.json").read_text()):
        md = full_text(export, t["text_id"])
        truth = t["truth"] or []
        if t["converter"] == "pdfium-text":
            pm = PDF_PAGES.get(t["slug"])
            if not pm:
                continue
            all_pages = split_pages(md)
            pages = {st: {n: all_pages[n] for n in nums} for st, nums in pm.items()}
            layout = f"pdf-text-{t['lang'] or 'en'}"
        else:
            pages = {}
            for k, st in enumerate(("IS", "BS"), start=1):
                region = us_region(md, st, [x for x in truth if x["code"] in CODES[st] and x["fy"] == t["fy"]])
                if region:
                    pages[st] = {k: region}
            layout = "sec-10k-markdown"
        doc_id = f"{t['slug']}-{t['fy']}"
        text_pages = {str(n): txt for st in pages.values() for n, txt in st.items()}
        docs.append({
            "id": doc_id, "company": t["name"], "slug": t["slug"], "country": t["cc"], "report_fy": t["fy"], "layout": layout,
            "source": {"filing_url": t["source_url"], "text_storage_key": t["storage_key"], "converter": t["converter"],
                       "text_sha256": hashlib.sha256(md.encode()).hexdigest(), "pages": {st: list(map(int, p)) for st, p in pages.items()}},
            "licence": "excerpt of a mandatory publication (annual financial report), statement pages only",
            "pages": text_pages,
        })
        for st, pp in pages.items():
            text = "\n".join(pp.values())
            for fy, prior in ((t["fy"], False), (t["fy"] - 1, True)):
                exp, dropped = {}, []
                for x in truth:
                    if x["fy"] != fy or x["code"] not in CODES[st]:
                        continue
                    if not is_printed(text, x["value"]):
                        dropped.append(x["code"])
                        continue
                    kind = "xbrl-sec" if (x.get("src_url") or "").startswith("https://www.sec.gov") else "xbrl-esef"
                    exp[x["code"]] = {"value": float(x["value"]), "currency": x["currency"],
                                      "provenance": {"kind": kind, "filing": x["src_filing"], "url": x["src_url"], "period_end": x["period_end"]}}
                if exp:
                    cases.append({"id": f"{doc_id}-{st}-{fy}", "doc": doc_id, "statement": st, "fiscal_year": fy, "prior": prior,
                                  "layout": layout, "country": t["cc"], "expected": exp, "not_printed": dropped})
    return docs, cases


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[0] != "financials":
        print(__doc__)
        return 2
    docs, cases = build(Path(argv[1]))
    print(f"{len(docs)} documents, {len(cases)} cases, {sum(len(c['expected']) for c in cases)} expected values")
    for c in cases:
        print(f"  {c['id']:55} {sorted(c['expected'])} {('not printed: ' + ','.join(c['not_printed'])) if c['not_printed'] else ''}")
    if "--write" in argv:
        (GOLD / "docs").mkdir(parents=True, exist_ok=True)
        for d in docs:
            (GOLD / "docs" / f"{d['id']}.json").write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        (GOLD / "cases.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
