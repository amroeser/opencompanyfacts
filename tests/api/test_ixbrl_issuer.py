"""Inline XBRL from issuers' ESEF reports (app.financials_pdf.ixbrl): pure, a small XHTML file, no network."""
from datetime import date

from app.financials_pdf.ixbrl import facts, fiscal_year_end, standardised

XHTML = """<html xmlns="http://www.w3.org/1999/xhtml" xmlns:ix="http://www.xbrl.org/2013/inlineXBRL"
 xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:ifrs-full="https://xbrl.ifrs.org/taxonomy/2023-03-23/ifrs-full"
 xmlns:iso4217="http://www.xbrl.org/2003/iso4217" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"><body>
<ix:header><ix:resources>
 <xbrli:context id="FY25"><xbrli:entity><xbrli:identifier scheme="http://standards.iso.org/iso/17442">529900XXXXXXXXXXXX00</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="FY24"><xbrli:entity><xbrli:identifier scheme="http://standards.iso.org/iso/17442">529900XXXXXXXXXXXX00</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:startDate>2024-01-01</xbrli:startDate><xbrli:endDate>2024-12-31</xbrli:endDate></xbrli:period></xbrli:context>
 <xbrli:context id="I25"><xbrli:entity><xbrli:identifier scheme="http://standards.iso.org/iso/17442">529900XXXXXXXXXXXX00</xbrli:identifier></xbrli:entity>
  <xbrli:period><xbrli:instant>2025-12-31</xbrli:instant></xbrli:period></xbrli:context>
 <xbrli:unit id="U-CHF"><xbrli:measure>iso4217:CHF</xbrli:measure></xbrli:unit>
</ix:resources></ix:header>
<p>Revenue <ix:nonFraction name="ifrs-full:Revenue" contextRef="FY25" unitRef="U-CHF" scale="6" decimals="-6" format="ixt:num-dot-decimal">1,234.5</ix:nonFraction>
 prior <ix:nonFraction name="ifrs-full:Revenue" contextRef="FY24" unitRef="U-CHF" scale="6" decimals="-6">1,100</ix:nonFraction>
 loss <ix:nonFraction name="ifrs-full:ProfitLoss" contextRef="FY25" unitRef="U-CHF" scale="6" sign="-" decimals="-6">12</ix:nonFraction>
 assets <ix:nonFraction name="ifrs-full:Assets" contextRef="I25" unitRef="U-CHF" scale="3" decimals="-3" format="ixt:num-comma-decimal">2.000,5</ix:nonFraction></p>
</body></html>"""


def test_facts_units_and_fiscal_year_end(tmp_path):
    p = tmp_path / "report.xhtml"
    p.write_text(XHTML, encoding="utf-8")
    fs = facts(p)
    rev = [x for x in fs if x["concept"] == "ifrs-full:Revenue" and x["end"] == date(2025, 12, 31)][0]
    assert rev["value"] == 1_234.5e6 and rev["currency"] == "CHF"
    assert [x["value"] for x in fs if x["concept"] == "ifrs-full:ProfitLoss"] == [-12e6]
    assert [x["value"] for x in fs if x["concept"] == "ifrs-full:Assets"] == [2_000_500.0]
    assert fiscal_year_end(fs) == date(2025, 12, 31)
    std = standardised(fs, date(2025, 12, 31))
    assert std["revenue"] == (1_234.5e6, "ifrs-full:Revenue", "CHF")
    assert std["total_assets"][0] == 2_000_500.0


def test_worker_reads_inline_xbrl_after_ingest():
    from app import worker
    assert worker.JOBS["ixbrl"].module == "app.financials_pdf.ixbrl"
    assert worker.AFTER_INGEST.index("ixbrl") < worker.AFTER_INGEST.index("market_metrics")
