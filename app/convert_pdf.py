"""PDF -> Markdown fast path with page markers (pypdfium2), for filings stored as PDF.

    .venv/bin/python -m app.convert_pdf          # every PDF filing without current text

Text layer only (no OCR, no table structure): good for search and page-level citations.
Docling replaces this at milestone 2 for tables and layout (filing_texts keeps converter + version,
so re-conversion creates a new version instead of overwriting).
"""
import re

import pypdfium2 as pdfium

import psycopg

from app.db import connect
from app.ingest_esef import OBJECTS

CONVERTER, CONVERTER_VERSION = "pdfium-text", "0.2"  # 0.2: soft-hyphen joins (pdfium \x02), hyphen-linebreak joins
CHUNK = 2400


def pdf_to_markdown(path) -> tuple[str, list[int]]:
    """Returns markdown with '<!-- page N -->' markers and the char offset where each page starts."""
    pdf = pdfium.PdfDocument(str(path))
    parts, starts, pos = [], [], 0
    for i in range(len(pdf)):
        page = pdf[i]
        text = page.get_textpage().get_text_bounded()
        page.close()
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        # pdfium marks a hyphenation point at a line end with \x02 (soft hyphen); join the word parts
        text = re.sub(r"[\x02\u00ad]\s*", "", text)
        # "manu-\nfacturing" -> "manufacturing" (only when the next line starts lowercase: keeps "EU-\nTaxonomy")
        text = re.sub(r"(\w)-\n(?=[a-zäöüß])", r"\1", text)
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text)
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        block = f"<!-- page {i + 1} -->\n\n{text}\n\n"
        starts.append(pos)
        parts.append(block)
        pos += len(block)
    pdf.close()
    return "".join(parts), starts


def page_at(starts: list[int], offset: int) -> int:
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1


def chunks(md: str) -> list[tuple[int, int, str]]:
    out, start = [], 0
    while start < len(md):
        end = min(len(md), start + CHUNK)
        if end < len(md):  # cut at a paragraph, sentence or space boundary
            window = md[start:end]
            cut = max(window.rfind("\n\n"), window.rfind(". "), window.rfind(" "))
            if cut > CHUNK // 2:
                end = start + cut + 1
        piece = md[start:end]
        if piece.strip() and not re.fullmatch(r"\s*(<!-- page \d+ -->\s*)+", piece):
            out.append((start, end, piece))
        start = end
    return out


def main() -> None:
    import sys
    slug = sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None
    with connect() as conn:
        if "--reconvert" in sys.argv:
            old = conn.execute(
                """update filing_texts set is_current = false
                   where is_current and converter = %s and converter_version <> %s returning id""",
                (CONVERTER, CONVERTER_VERSION)).fetchall()
            conn.execute("delete from filing_chunks where filing_text_id = any(%s)", ([r["id"] for r in old],))
            conn.commit()
            print(f"retired {len(old)} texts of older converter versions")
        todo = conn.execute(
            """select f.id, f.company_id, d.id as document_id, d.storage_key, f.source_filing_id
               from filings f join filing_documents d on d.filing_id = f.id and d.role = 'main'
               where d.mime_type = 'application/pdf'
                 and not exists (select 1 from filing_texts t where t.filing_id = f.id and t.is_current)
                 and (%s::text is null or f.company_id = (select id from companies where slug = %s))""", (slug, slug)).fetchall()
        for f in todo:
            md, starts = pdf_to_markdown(OBJECTS / f["storage_key"])
            if len(md.replace("<!-- page", "")) < 2000:
                print(f"  {f['storage_key']}: no text layer (scanned?) -> needs OCR")
                conn.execute("update filings set status = 'failed', status_detail = 'no text layer; OCR needed' where id = %s", (f["id"],))
                conn.commit()
                continue
            mkey = f"markdown/pdf/{f["source_filing_id"]}-v{CONVERTER_VERSION}.md"
            if conn.execute("select 1 from filing_texts where storage_key = %s and filing_id <> %s", (mkey, f["id"])).fetchone():
                # the same PDF belongs to a second filing (found twice, e.g. issuer site and AGM portal): own key per filing
                mkey = f"markdown/pdf/{f["source_filing_id"]}-{str(f["id"])[:8]}-v{CONVERTER_VERSION}.md"
            (OBJECTS / mkey).parent.mkdir(parents=True, exist_ok=True)
            (OBJECTS / mkey).write_text(md, encoding="utf-8")
            try:
                text_id = conn.execute(
                    """insert into filing_texts (filing_id, document_id, converter, converter_version, storage_key, char_count, page_markers)
                       values (%s,%s,%s,%s,%s,%s,true) returning id""",
                    (f["id"], f["document_id"], CONVERTER, CONVERTER_VERSION, mkey, len(md)),
                ).fetchone()["id"]
            except psycopg.errors.UniqueViolation:
                conn.rollback()  # another run converted this filing at the same time: keep its text, go on
                print(f"  {f['storage_key']}: converted by another run meanwhile, skipped")
                continue
            rows = chunks(md)
            with conn.cursor() as cur:
                cur.executemany(
                    """insert into filing_chunks (filing_text_id, filing_id, company_id, ordinal, char_start, char_end,
                                                  page_from, page_to, kind, content, tsv)
                       values (%s,%s,%s,%s,%s,%s,%s,%s,'text',%s, to_tsvector('english', %s))""",
                    [(text_id, f["id"], f["company_id"], i, s, e, page_at(starts, s), page_at(starts, max(s, e - 1)), t, t)
                     for i, (s, e, t) in enumerate(rows)],
                )
            conn.execute(
                "update filings set status = 'completed', status_detail = null where id = %s", (f["id"],))
            conn.execute("update filing_documents set page_count = %s where id = %s", (len(starts), f["document_id"]))
            conn.commit()
            print(f"  {f['storage_key'].split('/')[-1]}: {len(starts)} pages, {len(md):,} chars, {len(rows)} chunks")


if __name__ == "__main__":
    main()
