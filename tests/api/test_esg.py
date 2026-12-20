"""ESG extraction: parser rules (pure) and the /v1/companies/{id}/esg route."""
import pytest
from fastapi.testclient import TestClient

from app.esg.extract import from_lines, from_text, line_header, line_row, match_xbrl_concept, parse_number
from app.main import app

TABLE = """
Energy efficiency and climate action: Metrics table

| Topic |  | Description | Base year  2019 |  | 2024 | 2025 |  | Target year  2025 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Scope 1 GHG emissions (in ktCO2e) |  | Gross scope 1 GHG emissions | 22 |  | 24 | 25 |  |  |
|  | Gross market-based scope 2 GHG emissions | 38 |  | 9 | 1 |  |  |
| Water (in 1,000 m3) |  | Total water consumption | 400 |  | 450 | 508 |  |  |
|  |  | Percentage of scope 1 GHG emissions from regulated emissions trading schemes |  |  | 0% | 0% |  |  |
| Workforce |  | Gender pay gap | | | 10.2% | 9.3% | | |
"""


def test_parse_number_formats():
    assert parse_number("1,876") == 1876
    assert parse_number("1 465") == 1465
    assert parse_number("1.234,5") == 1234.5
    assert parse_number("(12)") == -12
    assert parse_number("9.3%") == 9.3
    assert parse_number("N/A") is None and parse_number("") is None and parse_number("–") is None


def test_table_values_use_the_fiscal_year_column_only():
    got = {f.code: f for f in from_text(TABLE, 2025)}
    assert got["ghg_scope1"].value == 25_000 and got["ghg_scope1"].unit == "tCO2e"   # 25 kt, not base year 22, not 2024's 24
    assert got["ghg_scope1"].confidence == 0.8
    assert got["water_consumption"].value == 508_000                                  # "1,000 m3" scaled
    assert got["gender_pay_gap"].value == 9.3
    # rowspan row (one cell short) shifts left and inherits the table's GHG unit, with lower confidence
    assert got["ghg_scope2_market"].value == 1_000 and got["ghg_scope2_market"].confidence == 0.6
    # percentage-of-scope-1 row must not be read as scope 1
    assert got["ghg_scope1"].reported_value == "25"


def test_no_header_year_means_no_value():
    assert from_text(TABLE, 2023) == []  # 2023 column does not exist: nothing is guessed


def test_unknown_unit_is_skipped():
    md = "| Topic | 2025 |\n| --- | --- |\n| Gross scope 1 GHG emissions | 25 |\n"
    assert from_text(md, 2025) == []  # GHG without unit: skipped


# text layer of a PDF report (no table markup), as app.convert_pdf writes it
LINES = """<!-- page 140 -->
GHG emissions
in t CO2e 2025 2024 Change in %
Gross Scope 1 GHG emissions 30,761.4 36,160.9 (14.9)
Gross market-based Scope 2 GHG emissions 4,882.4 5,947.0 (17.9)
Combined own Scope 1 and market-based Scope 2 GHG emissions 35,643.8 42,107.9 (15.4)
Total GHG emissions (location-based) per net revenue 7.48 6.26
Total waste for recovery 12,000 13,000
Scope 3 GHG emissions 83,781.5 102,629.3 (18.4)
<!-- page 141 -->
Energy consumption
in million MWh 2024 2025
Total energy consumption 19.0 19.2
Share of renewable sources in total energy consumption (%) 47.1 49.4
Share of purchased renewable and recycled materials, in % 28.1 26.0
Employees
As of 31 December 2025 2024
Total employees 155,785 154,346
"""


def test_line_tables_read_the_fiscal_year_column():
    got = {f.code: f for f in from_lines(LINES, 2025)}
    assert got["ghg_scope1"].value == 30_761.4 and got["ghg_scope1"].unit == "tCO2e"  # unit from the header line
    assert got["ghg_scope1"].confidence == 0.6 and got["ghg_scope1"].page == 140
    assert got["ghg_scope2_market"].value == 4_882.4      # the combined Scope 1 + 2 row is not Scope 2
    assert got["ghg_scope3"].value == 83_781.5
    assert got["energy_total"].value == 19_200_000         # "2024 2025" order and "million MWh" scale
    assert got["energy_renewable_share"].value == 49.4     # materials share is not an energy share
    assert got["headcount"].value == 155_785               # "As of 31 December 2025 2024" is a year header
    assert "ghg_total_location" not in got                 # an intensity per revenue is not a total
    assert "waste_total" not in got                        # waste for recovery is a part, not the total


def test_line_header_and_row_rules():
    assert line_header("in t CO2e 2025 2024 Change in %") == [2025, 2024]
    assert line_header("(in MWh) 2025") == [2025]
    assert line_header("2025") is None                                   # a lone year (page footer) heads nothing
    assert line_header("2025 2024 2025 2024") is None                    # column groups: the first is not the total
    assert line_header("Reduce Scope 3 emissions by 30% 2019 2030") is None  # other numbers: a data line
    assert line_row("Scope 1 9,689 10,000") == ("Scope 1", ["9,689", "10,000"])
    assert line_row("Scope 2 (market-based)2 41,838 21,942") == ("Scope 2 (market-based)", ["41,838", "21,942"])
    assert line_row("Total GHG emissions (tCO2e) 6,750,933 6,045,8011)")[1] == ["6,750,933", "6,045,801"]


def test_base_year_before_the_fiscal_year_is_ambiguous():
    md = "in t CO2e Base year 2025 2024\nGross Scope 1 GHG emissions 45,755.7 53,884.6 (15.1)\n"
    assert from_lines(md, 2025) == []


def test_xbrl_concept_patterns():
    assert match_xbrl_concept("GrossScope1GreenhouseGasEmissions").code == "ghg_scope1"
    assert match_xbrl_concept("GrossMarketBasedScope2GreenhouseGasEmissions").code == "ghg_scope2_market"
    assert match_xbrl_concept("Revenue") is None


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


def test_esg_route_asml(client):
    r = client.get("/v1/companies/asml-holding-n-v/esg")
    if r.status_code == 404:
        pytest.skip("no ESG values in this DB (run python -m app.esg)")
    d = r.json()
    assert d["fiscal_year"] >= 2024 and d["items"]
    s1 = next(i for i in d["items"] if i["code"] == "ghg_scope1")
    assert s1["unit"] == "tCO2e" and s1["value"] > 0 and s1["source_filing_id"] and s1["evidence"]


def test_esg_route_404_for_company_without_values(client):
    r = client.get("/v1/companies/autocomplete?q=zzzz")
    assert r.status_code == 200
    assert client.get("/v1/companies/does-not-exist/esg").status_code == 404
