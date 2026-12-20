"""Counts in README and docs are generated from the code (tools/inventory_facts.py) and cannot drift."""
import pytest

from tools import inventory_facts as inf


@pytest.fixture(scope="module")
def facts():
    return inf.facts()


def test_documented_counts_match_the_code(facts):
    assert inf.problems(facts) == []


def test_counts_are_positive(facts):
    for name in ("rest_operations", "mcp_tools", "worker_jobs", "migrations", "sources_read", "kpi_catalog", "gold_cases"):
        assert facts[name]["value"] > 0, name


def test_render_fills_markers_and_reports_unknown_names(facts):
    text = "We have <!-- fact:mcp_tools -->1<!-- /fact --> tools and <!-- fact:nope -->7<!-- /fact --> things.\n<!-- facts:table -->\nstale row\n<!-- /facts:table -->"
    new, unknown = inf.render(text, facts)
    assert f"<!-- fact:mcp_tools -->{facts['mcp_tools']['value']}<!-- /fact --> tools" in new
    assert unknown == ["nope"] and "<!-- fact:nope -->7<!-- /fact -->" in new
    assert "| mcp_tools |" in new and "stale row" not in new


def test_a_count_written_by_hand_is_found():
    assert inf.unmarked("43 tools cover companies; 154 REST operations; 12 migrations") == [
        "mcp_tools: '43 tools'", "rest_operations: '154 REST operations'", "migrations: '12 migrations'"]
    assert inf.unmarked("<!-- fact:mcp_tools -->43<!-- /fact --> tools") == []


def test_a_tool_count_in_a_table_header_is_found():
    assert inf.unmarked("| Tools (32) | |") == ["mcp_tools: 'Tools (32)'"]
    assert inf.unmarked("| Tools (<!-- fact:mcp_tools -->45<!-- /fact -->) | |") == []


def test_the_tool_list_names_exactly_the_registered_tools():
    bt = chr(96)
    text = f"<!-- mcp:tools -->\n| A | {bt}get_financials{bt}, {bt}old_tool{bt} |\n<!-- /mcp:tools -->"
    assert inf.tool_list_problems(text, {"get_financials", "search_filings"}) == [
        "MCP tool 'search_filings' is missing from the tool list", "MCP tool 'old_tool' in the tool list does not exist"]
