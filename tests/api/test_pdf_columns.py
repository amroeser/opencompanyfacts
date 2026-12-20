"""Column parser helpers: header years with footnotes/dates, split numbers, repeated year groups."""
from app.financials_pdf.parse import _W, _groups, _header, _merge_numbers


def w(text, x0, x1, top=100.0):
    return _W(text, x0, x1, top)


def test_header_years_with_footnote_and_dates():
    # Daimler Truck: "Note 2025 2024²" printed as "20242"; Rheinmetall: "12/31/2025 12/31/2024"
    assert [y for y, _ in _header([w("Note", 300, 320), w("2025", 400, 420), w("20242", 460, 485)])] == [2025, 2024]
    assert [y for y, _ in _header([w("€", 50, 55), w("million", 57, 80), w("12/31/2025", 380, 420), w("12/31/2024", 440, 480)])] == [2025, 2024]
    # a data row with years in its label is not a header
    assert _header([w("Bond", 50, 70), w("2025", 80, 95), w("2030", 100, 115), w("1,000", 400, 420), w("900", 460, 475), w("12", 300, 310)]) is None


def test_merge_space_thousands_and_detached_sign():
    out = _merge_numbers([w("Revenue", 50, 90), w("–", 400, 404), w("112,858", 407, 440), w("1", 460, 464), w("354", 466, 480)])
    assert [x.text for x in out] == ["Revenue", "-112,858", "1 354"]


def test_side_by_side_vs_segment_columns():
    years = [(2025, w("2025", 200, 220)), (2024, w("2024", 240, 260)), (2025, w("2025", 500, 520)), (2024, w("2024", 540, 560))]
    labelled = [[w("Goodwill", 50, 90), w("1,354", 200, 220), w("Share", 300, 330), w("capital", 332, 360), w("118", 500, 520)]] * 6
    assert len(_groups(years, labelled)) == 2  # Rheinmetall: equity and liabilities printed right of the assets
    numbers_only = [[w("Revenues", 50, 90), w("133,453", 200, 220), w("117,557", 500, 520)]] * 6
    assert [[y for y, _ in g] for g in _groups(years, numbers_only)] == [[2025, 2024]]  # BMW: group + segments


# ───────── per-layout regression fixtures (word positions cut from the stored annual reports) ─────────
import json  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

from app.financials_pdf.parse import parse_words  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "pdf_layouts"
CASES = sorted(p.stem for p in FIX.glob("*.json"))

# figures read by hand from the printed pages
HAND = {
    "rheinmetall_side_by_side_sidebar": ([2025, 2024], {"Total assets": [16772, 14344], "Total equity and liabilities": [16772, 14344], "Goodwill": [1354, 1426]}),
    "henkel_percent_change_columns": ([2024, 2025], {"Sales": [21586, 20495], "Cost of sales": [-10765, -10074]}),
    "daimler_truck_footnote_year": ([2025, 2024], {"Revenue": [45530, 50173]}),
    "bmw_group_and_segments": ([2025, 2024], {"Revenues": [133453, 142380], "Cost of sales": [-112858, -119485]}),
    "krones_offset_years_notes_teur": ([2025, 2024], {"Intangible assets": [600564, 587017]}),
    "munich_re_prev_year_insurer": ([2025, 2024], {"Total assets": [279934, 286442], "A. Intangible assets": [5872, 4262]}),
    "verbio_glyph_period_header": ([2026, 2025], {"1. Umsatzerlöse": [1872665, 1579832]}),
    "sgl_two_digit_years_side_by_side": ([2025, 2024], {"Geschäftswerte": [21.4, 23.6], "Summe Eigenkapital": [467.0, 564.6]}),
    "salzgitter_bilanzsumme_both_sides": ([2025, 2024], {"Bilanzsumme": [10480.8, 10465.3]}),
}


def _parse(name: str):
    fx = json.loads((FIX / f"{name}.json").read_text())
    words = [w(t, x0, x1, top) for t, x0, x1, top in fx["words"]]
    return fx, parse_words(words, fx["width"], fx["text"])


@pytest.mark.parametrize("name", CASES)
def test_layout_fixture_matches_snapshot(name):
    fx, p = _parse(name)
    assert p.years == fx["expect"]["years"]
    got = {r.label: r.values for r in p.rows if r.label}
    for label, vals in fx["expect"]["rows"].items():
        assert got.get(label) == vals, label


@pytest.mark.parametrize("name", sorted(HAND))
def test_layout_fixture_hand_checked(name):
    years, rows = HAND[name]
    _, p = _parse(name)
    assert p.years == years
    got = {r.label: r.values for r in p.rows}
    for label, vals in rows.items():
        assert got[label] == [float(v) for v in vals], label
