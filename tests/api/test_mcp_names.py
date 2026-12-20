"""Company names in MCP tools: one clear match or none, never a guess. No database."""
from app.mcp_server import name_core, pick_company


def row(name, filings=5, legal=None):
    return {"name": name, "legal_name": legal, "filings": filings}


def test_siemens_ag_is_not_siemens_energy():
    rows = [row("Siemens Energy AG"), row("Siemens Healthineers AG"), row("Siemens Aktiengesellschaft")]
    for q in ("Siemens AG", "siemens", "Siemens Aktiengesellschaft"):
        assert pick_company(q, rows)["name"] == "Siemens Aktiengesellschaft"


def test_ambiguous_or_unknown_names_are_refused():
    rows = [row("Siemens Energy AG"), row("Siemens Healthineers AG")]
    assert pick_company("Siemens AG", rows) is None
    assert pick_company("Porsche", [row("Porsche SE"), row("Porsche AG")]) is None
    assert pick_company("Porsche SE", [row("Porsche SE"), row("Porsche AG")])["name"] == "Porsche SE"
    assert pick_company("Nonsense", rows) is None


def test_short_names_legal_names_and_empty_shells():
    assert pick_company("Mercedes-Benz", [row("Mercedes-Benz Group AG")])["name"] == "Mercedes-Benz Group AG"
    assert pick_company("BMW", [row("BMW", legal="Bayerische Motoren Werke AG")])["name"] == "BMW"
    assert pick_company("SAP SE", [row("SAP SE", 96), row("SAP SE", 0)])["filings"] == 96
    assert name_core("E.ON SE") == "e on"


def test_index_list_names():
    from app.mcp_server import listed_company
    bmw = {**row("Bayerische Motoren Werke AG"), "id": "1"}
    assert listed_company("BMW", [bmw], [{**row("BMW Vehicle Lease Trust"), "id": "2"}]) == bmw
    merck = {**row("MERCK KGaA"), "id": "1"}
    assert listed_company("Merck", [merck], [{**row("Merck & Co., Inc."), "id": "2"}]) is None
    db = {**row("DEUTSCHE BANK AKTIENGESELLSCHAFT"), "id": "1"}
    assert listed_company("Deutsche Bank", [db], [{**row("DEUTSCHE BANK AKTIENGESELLSCHAFT"), "id": "2"}]) == db
    dhl = {**row("DHL AG"), "id": "1"}
    assert listed_company("Deutsche Post", [dhl], [{**row("Deutsche Post", 0), "id": "2"}]) == dhl
