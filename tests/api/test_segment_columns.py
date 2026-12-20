"""Segment notes printed as columns (app.financials_pdf.segment_columns): pure, synthetic character layouts, no PDF."""
from app.financials_pdf.segment_columns import (best_tables, candidate_pages, column_table, lines_of, page_tables,
                                                revenue_row, words_of)
from app.financials_pdf.segments import merge_tables

W = 5.0  # width of one character


def put(text: str, x: float, top: float, size: float = 8.0) -> list[dict]:
    """Characters of a text starting at x (a space is a space character)."""
    out = []
    for i, ch in enumerate(text):
        out.append({"text": ch, "x0": x + i * W, "x1": x + (i + 1) * W, "top": top, "size": size})
    return out


def right(text: str, x1: float, top: float) -> list[dict]:
    return put(text, x1 - len(text) * W, top)


def bayer_like() -> list[dict]:
    """Key data by segment: three segments with 2024/2025 columns each, a caption line and a table number above."""
    ch = put("The key data by segment is as follows:", 40, 50)
    ch += right("B 4/2", 560, 64)
    ch += put("Crop Science", 210, 78) + put("Pharmaceuticals", 330, 78) + put("Consumer Health", 460, 78)
    ch += put("€ million", 40, 92)
    for i, x in enumerate((240, 290, 360, 410, 490, 540)):
        ch += right("2024" if i % 2 == 0 else "2025", x, 92)
    ch += put("Net sales (external)", 40, 106)
    for x, v in zip((240, 290, 360, 410, 490, 540), ("22,259", "21,622", "18,131", "17,829", "5,870", "5,802")):
        ch += right(v, x, 106)
    ch += put("Intersegment sales", 40, 120)
    for x, v in zip((240, 290, 360, 410, 490, 540), ("47", "56", "38", "5", "5", "6")):
        ch += right(v, x, 120)
    return ch


def test_two_year_columns_per_segment_take_the_fiscal_year():
    t = page_tables(bayer_like(), 2025, 45_253e6)
    assert len(t) == 1
    assert t[0]["members"] == [("Crop Science", 21_622e6), ("Pharmaceuticals", 17_829e6), ("Consumer Health", 5_802e6)]
    assert t[0]["check"] == "group_revenue" and t[0]["axis_kind"] == "segment"


def test_nothing_when_the_sum_does_not_match_or_year_missing():
    assert page_tables(bayer_like(), 2025, 50_000e6) == []
    assert page_tables(bayer_like(), 2023, 45_253e6) == []


def rwe_like() -> list[dict]:
    """German report: single column per segment, a subtotal column, consolidation columns and the group total;
    hyphenated two-line headers; no year header (the sum decides the year)."""
    xs = tuple(340 + 80 * k for k in range(9))
    heads = [("Offshore", "Wind", ""), ("Onshore", "Wind / Solar", ""), ("Flexible", "Erzeugung", ""),
             ("Energie-", "handel", ""), ("Sonstige,", "Konsolidie-", "rung"), ("Kerngeschäft", "", ""),
             ("Ausstiegs-", "technolo-", "gien"), ("Konsolidie-", "rung", ""), ("RWE-", "Konzern", "")]
    ch = put("Segmentberichterstattung", 40, 60)
    for x, h in zip(xs, heads):
        for k, part in enumerate(h):
            if part:
                ch += right(part, x, 60 + 12 * k)
    ch += put("in Mio. €", 40, 84)
    ch += put("Außenumsatz (inkl. Erdgas- / Stromsteuer)", 40, 100)
    for x, v in zip(xs, ("1.083", "2.638", "1.185", "12.150", "2", "17.058", "766", "—", "17.824")):
        ch += right(v, x, 100)
    return ch


def test_subtotal_and_consolidation_columns_are_not_segments():
    t = page_tables(rwe_like(), 2025, 17_628e6)
    assert len(t) == 1
    assert [m for m, _ in t[0]["members"]] == ["Offshore Wind", "Onshore Wind / Solar", "Flexible Erzeugung", "Energiehandel",
                                               "Ausstiegstechnologien"]
    assert t[0]["members"][3] == ("Energiehandel", 12_150e6)


def test_row_with_its_year_and_a_footnote_digit():
    ch = put("Group segment report", 40, 40)
    ch += put("Adhesive", 230, 60) + put("Consumer", 300, 60) + put("Henkel Group", 380, 60)
    ch += put("Technologies", 230, 72) + put("Brands", 300, 72)
    for top, yr, vals in ((90, "2025", ("10,667", "9,677", "20,495")), (104, "2024", ("10,970", "10,467", "21,586"))):
        ch += put(f"Sales {yr}", 40, top)
        for x, v in zip((290, 360, 440), vals):
            ch += right(v, x, top)
    t = page_tables(ch, 2025, 20_495e6)
    assert len(t) == 1 and t[0]["members"] == [("Adhesive Technologies", 10_667e6), ("Consumer Brands", 9_677e6)]
    lines = lines_of(ch)
    assert revenue_row(lines[-1])[3] == 2024 and column_table(lines, len(lines) - 1, 2025, 20_495e6, "segment") is None
    row = revenue_row(lines_of(put("Revenue from external customers 1 13,238 2,247", 40, 10))[0])
    assert row[0] == "Revenue from external customers" and [v for v, _, _ in row[2]] == [13238.0, 2247.0]


def test_fragment_labels_reject_the_table():
    ch = put("Value-Based", 200, 60) + put("Care Care", 255, 72) + put("Enablement", 330, 72)
    ch += put("€ million", 40, 72)
    ch += put("Revenue", 40, 90)
    for x, v in zip((250, 320, 400), ("13,238", "2,247", "15,485")):
        ch += right(v, x, 90)
    assert page_tables(ch, 2025, 15_485e6) == []


def test_words_split_at_spaces_and_gaps_and_kerning_is_joined():
    ws = words_of(lines_of(put("Ready-mixed c", 0, 0) + put("oncrete", 66, 0))[0])
    assert [w["text"] for w in ws] == ["Ready-mixed", "concrete"]


def test_candidate_pages_and_best_table():
    md = ("<!-- page 1 -->\nRevenue 100 200\n<!-- page 2 -->\nSegment reporting\nExternal revenue 1,459.1 1,651.0 3,110.1\n"
          "<!-- page 3 -->\nSegment information\nno figures here\n")
    assert candidate_pages(md) == [2]
    a = {"axis_kind": "segment", "row_label": "Revenue", "members": [("A", 1.0), ("B", 2.0)]}
    b = {"axis_kind": "segment", "row_label": "External revenue", "members": [("A", 1.0), ("B", 2.0)]}
    assert best_tables([a, b]) == [b]
    rows = [{"axis_kind": "geographic", "members": []}]
    assert merge_tables(rows, [b, {"axis_kind": "geographic", "members": [("X", 1.0)]}]) == rows + [b]
