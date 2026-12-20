"""Revenue breakdowns from the text layer of PDF annual reports (pure; no database)."""
from app.financials_pdf.segments import axis_key, clean_member, segment_tables

REPORT = """<!-- page 16 -->
Revenue (location of customer)
Fiscal year % Change
(in millions of €) 2025 2024 Actual Comp.
Europe, C.I.S., Africa, Middle East 36,933 35,012 5% 4%
therein: Germany 11,446 11,289 1% 1%
Americas 25,758 24,120 7% 9%
Asia, Australia 16,224 16,728 (3%) 1%
Siemens (continuing operations) 78,914 75,860 4% 5%

Orders by region
(in millions of €) 2025 2024
Europe 40,967 39,175
Americas 30,351 27,837

<!-- page 17 -->
Net sales by product division2,4 (€ in millions)
Footwear3,4 14,232 13,977 2% 7%
Apparel 8,764 7,937 10% 15%
Accessories 1,815 1,779 2% 6%
Total net sales 24,811 23,693 5% 10%
"""


def test_members_must_add_up_to_group_revenue():
    got = segment_tables(REPORT, 78_914e6)
    assert len(got) == 1  # orders do not add up to revenue; the product table belongs to another company's total
    t = got[0]
    assert t["axis_kind"] == "geographic" and t["check"] == "group_revenue" and t["page"] == 16
    assert [m for m, _ in t["members"]] == ["Europe, C.I.S., Africa, Middle East", "Americas", "Asia, Australia"]
    assert t["members"][0][1] == 36_933e6  # fiscal-year column, printed scale; "therein: Germany" and the total row left out


def test_total_row_is_the_reference_without_stored_revenue():
    got = segment_tables(REPORT, None)
    prod = next(t for t in got if t["caption"].startswith("Net sales by product division"))
    assert prod["check"] == "total_row" and prod["members"][0] == ("Footwear", 14_232e6)
    assert len(prod["members"]) == 3


def test_nothing_without_a_matching_total():
    assert segment_tables(REPORT, 50_000e6) == []


def test_labels_and_axis_keys():
    assert clean_member("Footwear3,4") == "Footwear" and clean_member("Asia Pacific Japan²") == "Asia Pacific Japan"
    assert axis_key("Revenue (location of customer)") == "report:revenue_location_of_customer"
