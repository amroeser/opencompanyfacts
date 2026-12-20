"""table parsing, units, year columns, KPI matching (network-free), plus API smoke tests."""
import pytest
from fastapi.testclient import TestClient

from app.kpis.match import catalog, match_kpi, match_table
from app.tables.extract import md_tables, xhtml_tables
from app.tables.parse import detect_unit, parse_number, text_line_tables, year_columns, year_of
from tests.api.companies import SIEMENS, slug_of


@pytest.mark.parametrize("raw,hint,expected", [
    ("1.234,5", None, 1234.5), ("1,234.5", None, 1234.5), ("(1,234)", None, -1234), ("−12", None, -12),
    ("12.3%", None, 12.3), ("–", None, None), ("n/a", None, None), ("1,234", None, 1234), ("1,234", ",", 1.234),
    ("1.234", ",", 1234), ("0,055", None, 0.055), ("123¹", None, 123), ("1,234 1)", None, 1234), ("(12.5)", None, -12.5),
    ("2.345.678", None, 2345678), ("Revenue", None, None),
])
def test_parse_number(raw, hint, expected):
    assert parse_number(raw, hint) == (pytest.approx(expected) if expected is not None else None)


def test_detect_unit():
    assert detect_unit("in € million") == {"currency": "EUR", "scale": 1e6, "unit_text": "million", "family": "money"}
    assert detect_unit("Mio. €")["scale"] == 1e6
    assert detect_unit("EUR m")["scale"] == 1e6
    assert detect_unit("in thousand t CO2e")["factor"] == 1e3 and detect_unit("in thousand t CO2e")["unit"] == "tCO2e"
    assert detect_unit("GWh")["factor"] == 1e3
    assert detect_unit("in %")["family"] == "percent"
    assert detect_unit("Number of employees") == {"family": "headcount", "unit": "persons", "factor": 1, "unit_text": "employees"}


def test_year_columns():
    assert year_of("FY 2025") == (2025, True)
    assert year_of("2024/25") == (2025, False)
    assert year_of("Base year 2019") == (None, False)
    assert year_columns([["", "2025", "2024"]]) == {2025: (1, True), 2024: (2, True)}


def test_text_line_tables_keep_unit_header():
    txt = "<!-- page 7 -->\nCalculation of EPS\n(in millions of €, shares in thousands) 2025 2024\nNet income 9,620 8,301\nOther 725 659\n(II) Weighted average shares outstanding 785 789\n"
    t = text_line_tables(txt)[0]
    assert t["page"] == 7 and t["header"][0][0].startswith("(in millions of €") and len(t["rows"]) == 3


def test_catalog_loads_and_matches():
    version, kpis = catalog()
    assert version and len(kpis) >= 140
    assert match_kpi("Scope 1 GHG emissions (in ktCO2e)")["code"] == "ghg_scope1"
    assert match_kpi("Percentage of Scope 1 GHG emissions from regulated ETS") is None
    assert match_kpi("Auftragseingang")["code"] == "order_intake"
    assert match_kpi("Umsatzerlöse")["code"] == "revenue_reported"
    assert match_kpi("Revenue growth") is None or match_kpi("Revenue growth")["code"] != "revenue_reported"


def test_match_table_scales_and_picks_year():
    t = {"header": [["in € million", "2025", "2024"]], "rows": [["Revenue", "78,914", "75,930"], ["Order intake", "(1)", "2"]],
         "caption": "Key figures", "heading_path": [], "decimal": None}
    vals = {v["kpi_code"]: v for v in match_table(t, 2025)}
    assert vals["revenue_reported"]["value"] == 78914e6 and vals["revenue_reported"]["unit"] == "EUR"
    # no year column for 2023 -> nothing
    assert match_table(t, 2023) == []


def test_match_table_needs_unit_for_money():
    t = {"header": [["", "2025", "2024"]], "rows": [["Revenue", "78,914", "75,930"]], "caption": "", "heading_path": [], "decimal": None}
    assert match_table(t, 2025) == []


def test_ghg_kilotonnes_and_shares_in_thousands():
    t = {"header": [["", "2025", "2024"]], "rows": [["Scope 1 GHG emissions (in ktCO2e)", "25", "27"]], "caption": "", "heading_path": [], "decimal": None}
    v = match_table(t, 2025)[0]
    assert v["kpi_code"] == "ghg_scope1" and v["value"] == 25000 and v["unit"] == "tCO2e"
    t = {"header": [["(shares in thousands; earnings per share in €)", "2025", "2024"]],
         "rows": [["Weighted average shares outstanding - basic", "785,093", "788,674"]], "caption": "", "heading_path": [], "decimal": None}
    v = match_table(t, 2025)[0]
    assert v["kpi_code"] == "avg_shares" and v["value"] == 785_093_000


def test_xhtml_and_md_tables():
    raw = b"""<html><body><p>Key figures (in EUR million)</p><table>
      <tr><td></td><td>2025</td><td>2024</td></tr>
      <tr><td>Revenue</td><td>1,000</td><td>900</td></tr>
      <tr><td>EBIT</td><td>100</td><td>90</td></tr></table></body></html>"""
    t = xhtml_tables(raw)[0]
    assert t["currency"] == "EUR" and t["scale"] == 1e6 and t["header"] == [["2025", "2024"]] or t["header"][0][-2:] == ["2025", "2024"]
    md = "Energy (MWh)\n\n| | 2025 | 2024 |\n|---|---|---|\n| Total energy consumption (MWh) | 639,585 | 600,000 |\n| Share of renewable energy (%) | 80 | 75 |\n"
    tabs = md_tables(md)
    assert tabs and {v["kpi_code"] for v in match_table(tabs[0], 2025)} >= {"energy_total", "energy_renewable_share"}


def test_api_tables_routes():
    from app.main import app
    c = TestClient(app)
    r = c.get(f"/v1/companies/{slug_of(SIEMENS)}/kpis-reported")
    assert r.status_code == 200
    d = r.json()
    assert "items" in d and "catalog_version" in d
    if d["items"]:
        cell = next(iter(d["items"][0]["values"].values()))
        assert cell["table_id"] and "confidence" in cell
    assert c.get("/v1/tables/not-a-uuid").status_code == 404
    assert c.get("/v1/tables/search", params={"q": "revenue"}).status_code == 200
