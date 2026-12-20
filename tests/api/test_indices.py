"""Stock market indices: parsing of constituent tables, name matching, API"""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.indices import BY_CODE, INDICES, IndexDef, clean_isin, clean_ticker, name_key, parse_table, source_url, wiki_title
from app.main import app

client = TestClient(app)

TABLE = """<html><body>
<table><tr><th>Other</th></tr><tr><td>not this one</td></tr></table>
<table class="wikitable">
<tr><th>Ticker</th><th>Company</th><th>ICB Sector<sup class="mw-ref reference"><a>[3]</a></sup></th><th>ISIN</th></tr>
<tr><td>ADS.DE</td><td><a rel="mw:WikiLink" href="./Adidas" title="Adidas">Adidas</a><sup class="mw-ref reference"><a>[4]</a></sup></td><td>Apparel</td><td>DE000A1EWWW0</td></tr>
<tr><td>XETR:SIE</td><td><a rel="mw:WikiLink" href="./Siemens" title="Siemens">Siemens</a></td><td>Industrials</td><td>DE0007236101 [5]</td></tr>
<tr><td>VOW3</td><td>Volkswagen Group (pref.)</td><td>Automobiles</td><td></td></tr>
<tr><td>VOW3</td><td>Volkswagen Group (pref.)</td><td>Automobiles</td><td></td></tr>
</table></body></html>"""

TINY = IndexDef("TEST", "Test", "DE", "EUR", None, 3, "en", "Test", ("DE",), ("XETR",))


def test_parse_table_picks_constituent_table_and_cleans_cells():
    rows = parse_table(TINY, TABLE)
    assert [r["name"] for r in rows] == ["Adidas", "Siemens", "Volkswagen Group (pref.)"]   # duplicate row dropped
    assert rows[0]["ticker"] == "ADS" and rows[0]["mic"] == "XETR" and rows[0]["isin"] == "DE000A1EWWW0"
    assert rows[1]["ticker"] == "SIE" and rows[1]["isin"] == "DE0007236101"
    assert rows[0]["wiki"] == "Adidas" and rows[2]["wiki"] is None
    assert rows[0]["sector"] == "Apparel" and rows[0]["country"] == "DE"


def test_parse_table_rejects_wrong_size():
    with pytest.raises(ValueError):
        parse_table(IndexDef("BIG", "Big", "DE", "EUR", None, 40, "en", "Big", ("DE",)), TABLE)


def test_cleaners():
    assert clean_ticker("BRK.B", us=True) == "BRK-B"
    assert clean_ticker("SAP.DE") == "SAP"
    assert clean_isin("ISIN: NL0010273215[1]") == "NL0010273215"
    assert clean_isin("n/a") is None
    assert wiki_title("./Puig_(company)#History") == "Puig_(company)"
    assert wiki_title("./File:Logo.svg") is None and wiki_title("https://example.org") is None


def test_name_key_ignores_legal_form_share_class_and_spacing():
    assert name_key("Akzo Nobel N.V.") == name_key("AkzoNobel")
    assert name_key("ING Groep N.V.") == name_key("ING Group")
    assert name_key("Koninklijke Ahold Delhaize N.V.") == name_key("Ahold Delhaize")
    assert name_key("Ericsson B") == name_key("Ericsson")
    assert name_key("Alphabet Inc. (Class A)") == name_key("Alphabet Inc.")
    assert name_key("Merck KGaA") == name_key("Merck")          # same key: the matcher must use country rules


def test_definitions_cover_the_plan():
    codes = {d.code for d in INDICES}
    assert {"DAX", "MDAX", "SDAX", "TECDAX", "SX5E", "SX5P", "CAC", "AEX", "IBEX", "FTSEMIB", "SMI", "OMXS30", "UKX",
            "SPX", "NDX", "DJI"} <= codes
    assert source_url(BY_CODE["DAX"], "123") == "https://en.wikipedia.org/w/index.php?title=DAX&oldid=123"


def _loaded() -> bool:
    try:
        with connect() as conn:
            return conn.execute("select count(*) as n from index_members").fetchone()["n"] > 0
    except Exception:
        return False


needs_data = pytest.mark.skipif(not _loaded(), reason="index members not loaded (run python -m app.indices)")


@needs_data
def test_list_indices_has_sources_and_counts():
    r = client.get("/v1/indices")
    assert r.status_code == 200
    by = {i["code"]: i for i in r.json()}
    dax = by["DAX"]
    assert dax["members"] == 40 and dax["source_licence"].startswith("CC BY-SA")
    assert dax["source_url"].startswith("https://") and dax["members_as_of"]
    assert by["SPX"]["members"] >= 495   # 503 share lines, about 500 companies


@needs_data
def test_index_detail_and_members():
    d = client.get("/v1/indices/dax").json()
    assert d["code"] == "DAX" and sum(s["companies"] for s in d["sectors"]) == d["members"]
    assert set(d["medians"]) >= {"operating_margin", "roe"} and sum(d["match_methods"].values()) == d["members"]
    m = client.get("/v1/indices/DAX/companies", params={"sort": "revenue", "order": "desc", "limit": 5}).json()
    assert m["total"] == 40 and len(m["items"]) == 5
    names = {x["name_as_listed"] for x in client.get("/v1/indices/DAX/companies", params={"limit": 100}).json()["items"]}
    assert {"SAP", "Siemens", "Allianz"} <= names
    merck = client.get("/v1/indices/DAX/companies", params={"q": "Merck"}).json()["items"]
    assert merck and all(x["country_code"] != "US" for x in merck)     # never Merck & Co.
    assert client.get("/v1/indices/NOPE").status_code == 404
    assert client.get("/v1/indices/DAX/companies", params={"sort": "drop table"}).status_code == 422


@needs_data
def test_screener_index_filter_limits_to_members():
    r = client.get("/v1/screener", params={"index": "DAX", "limit": 500, "columns": ["revenue"]}).json()
    with connect() as conn:
        members = {x["id"] for x in conn.execute("select company_id::text as id from index_members where index_code = 'DAX'").fetchall()}
    assert r["total"] <= 40 and all(x["company_id"] in members for x in r["items"])


@needs_data
def test_levels_endpoint_shape():
    r = client.get("/v1/indices/DAX/levels", params={"from": "2024-01-01", "interval": "week"})
    assert r.status_code == 200
    j = r.json()
    assert j["code"] == "DAX" and isinstance(j["bars"], list)
    if j["bars"]:
        assert j["provider"] and "not redistributed" in (j["attribution"] or "")
        dates = [b["date"] for b in j["bars"]]
        assert dates == sorted(dates)


@needs_data
def test_company_indices():
    with connect() as conn:
        slug = conn.execute("""select c.slug from index_members m join companies c on c.id = m.company_id
                               where m.index_code = 'DAX' limit 1""").fetchone()["slug"]
    codes = {i["code"] for i in client.get(f"/v1/companies/{slug}/indices").json()}
    assert "DAX" in codes


def test_member_isin_prefers_home_country_line():
    """Without a primary ISIN the member list showed any ISIN, e.g. a Swiss bond for E.ON (CH1227937708)."""
    items = client.get("/v1/indices/DAX/companies", params={"limit": 600}).json()["items"]
    if not items:
        pytest.skip("DAX not loaded")
    with connect() as conn:
        home = {r["id"] for r in conn.execute(
            """select c.id::text as id from companies c where exists (select 1 from company_identifiers i
               where i.company_id = c.id and i.scheme = 'isin' and left(i.value, 2) = c.country_code)""").fetchall()}
    wrong = [(i["name"], i["isin"]) for i in items
             if i["company_id"] in home and i["isin"] and i["country_code"] and not i["isin"].startswith(i["country_code"])]
    assert wrong == []
