"""The bulk export leaves out internal bookkeeping (schema_migrations, pdf_extract_state) and empty tables."""
from __future__ import annotations

from app import exports
from app.routers.data import _listed


def test_internal_tables_are_not_exported():
    from app.db import connect
    with connect() as conn:
        tables = exports._tables(conn)
    assert "schema_migrations" not in tables and "pdf_extract_state" not in tables
    assert "companies" in tables and "holdings_13f" in tables


def test_price_and_news_derivatives_are_not_exported():
    """Tables of the price and news pipeline: provider-derived, third-party headlines or operational state."""
    from app.db import connect
    with connect() as conn:
        tables = exports._tables(conn)
    for t in ("price_providers", "price_runs", "price_move_events", "price_move_state", "news_stories", "news_target_health",
              "news_items", "index_levels", "exchange_closures", "exchange_calendar_state", "news_story_aliases", "news_cluster_state",
              "market_breadth", "market_sector_returns", "market_member_returns", "webhook_signal_state"):
        assert t not in tables, t


def test_old_snapshots_are_listed_by_the_same_rule():
    assert not _listed({"table": "schema_migrations", "rows": 75})
    assert not _listed({"table": "universes", "rows": 0})
    assert _listed({"table": "companies", "rows": 10})
    assert _listed({"table": None, "rows": None, "name": "LICENSE.txt"})


def test_every_table_is_classified_for_the_export():
    """Allowlist: a new table must be listed in EXPORTED_TABLES (with its terms) or kept out, before any export takes it."""
    from app.db import connect
    with connect() as conn:
        assert exports.unclassified(conn) == []


def test_third_party_content_is_not_exported():
    from app.db import connect
    with connect() as conn:
        tables = exports._tables(conn)
    for t in ("trend_media_items", "trend_signal_evidence", "trend_names", "fund_ai_texts", "reg_items", "rendered_pages",
              "cusip_map", "news_targets", "news_hosts"):
        assert t not in tables, t
    assert set(tables) <= set(exports.EXPORTED_TABLES)
    assert all(exports.EXPORTED_TABLES[t] in exports.EXPORT_TERMS for t in exports.EXPORTED_TABLES)


def test_licence_names_the_terms_of_each_exported_table():
    text = exports.licence_text(["index_members", "indices", "companies", "short_positions"])
    assert "CC BY-SA 4.0" in text and "index_members, indices" in text
    assert "Licence Ouverte" in text and "tables: short_positions" in text
    assert "[macro]" not in text  # terms of tables that are not in the export are not listed


def test_quotes_of_issuer_documents_are_blanked():
    expr = exports._column_expr("guidance_statements", "sentence", "text")
    assert expr.startswith('case when "filing_id" in') and "de_issuer_ir" in expr and expr.endswith('as "sentence"')
    assert exports._column_expr("guidance_statements", "metric", "text") == '"metric"'
