"""Identifier enrichment: pure helpers + what the DB holds after a run (skips when not yet enriched)."""
import pytest

from app.db import connect
from app.identifiers import EXCH_TO_MIC, HOME_EXCH, pick_primary


def listing(exch, sector="Equity", st2="Common Stock", ticker="X", figi="BBG000000001"):
    return {"exchCode": exch, "marketSector": sector, "securityType2": st2, "ticker": ticker, "figi": figi, "compositeFIGI": "BBG000000002"}


def test_pick_primary_prefers_home_exchange():
    data = [listing("GR", ticker="SIE1"), listing("GY", ticker="SIE"), listing("LN", ticker="0P6M")]
    assert pick_primary(data, "DE")["ticker"] == "SIE"


def test_pick_primary_ignores_bonds_and_falls_back_to_mapped_exchange():
    data = [listing("GY", sector="Corp", st2="EURO-ZONE"), listing("XH", ticker="EUR1"), listing("NA", ticker="ASML")]
    assert pick_primary(data, "FR")["ticker"] == "ASML"  # no Paris listing: first equity on a mapped exchange
    assert pick_primary([listing("GY", sector="Corp")], "DE") is None


def test_every_home_exchange_has_a_mic():
    for codes in HOME_EXCH.values():
        for c in codes:
            assert c in EXCH_TO_MIC, c
    assert all(len(m) == 4 for m in EXCH_TO_MIC.values())


def _has(scheme: str, slug: str) -> list[dict]:
    with connect() as conn:
        return conn.execute(
            """select i.value, i.mic, i.is_primary from company_identifiers i join companies c on c.id = i.company_id
               where c.slug = %s and i.scheme = %s order by i.is_primary desc""", (slug, scheme)).fetchall()


def test_isins_loaded_and_capped():
    with connect() as conn:
        n = conn.execute("select count(*) as n from company_identifiers where scheme = 'isin'").fetchone()["n"]
        worst = conn.execute(
            "select max(c) as m from (select count(*) as c from company_identifiers where scheme = 'isin' group by company_id) x").fetchone()["m"]
    if n == 0:
        pytest.skip("ISINs not loaded yet (run python -m app.identifiers)")
    assert worst <= 200


def test_figi_rows_have_primary_and_valid_format():
    with connect() as conn:
        rows = conn.execute("select value, is_primary from company_identifiers where scheme = 'figi'").fetchall()
    if not rows:
        pytest.skip("no FIGIs yet")
    assert all(r["value"].startswith("BBG") and len(r["value"]) == 12 for r in rows)
    assert any(r["is_primary"] for r in rows)


def test_tickers_always_carry_a_mic():
    with connect() as conn:
        bad = conn.execute("select count(*) as n from company_identifiers where scheme = 'ticker' and mic is null").fetchone()["n"]
    assert bad == 0


def test_one_primary_per_scheme_and_company():
    with connect() as conn:
        dup = conn.execute(
            """select count(*) as n from (select company_id, scheme from company_identifiers where is_primary
               group by 1, 2 having count(*) > 1) x""").fetchone()["n"]
    assert dup == 0


def test_pick_equity_isin_prefers_stored_figi_and_skips_bonds():
    from app.identifiers import pick_equity_isin
    bond = ("DE000A1ZZ001", [{"marketSector": "Corp", "securityType": "EURO-ZONE", "figi": "BBGBOND"}])
    other = ("DE000ENAG000", [{"marketSector": "Equity", "securityType": "Common Stock", "exchCode": "GY", "figi": "BBGX"}])
    share = ("DE000ENAG999", [{"marketSector": "Equity", "securityType": "Common Stock", "exchCode": "GY", "figi": "BBG1",
                               "compositeFIGI": "BBGC"}])
    assert pick_equity_isin([bond, other, share], {"BBGC"}, "DE") == ("DE000ENAG999", "figi")
    assert pick_equity_isin([bond, other], set(), "DE") == ("DE000ENAG000", "home exchange")
    assert pick_equity_isin([bond, ("X", [])], set(), "DE") is None
    paris = ("NL0000235190", [{"marketSector": "Equity", "securityType": "Common Stock", "exchCode": "FP", "figi": "BBGA"}])
    assert pick_equity_isin([bond, paris], set(), "NL") is None
    assert pick_equity_isin([bond, paris], set(), "NL", frozenset({"XPAR"})) == ("NL0000235190", "home exchange")
