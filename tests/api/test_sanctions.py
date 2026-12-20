"""Sanctions screening (app/sanctions): normalisation, the five list parsers on small sample files, the versioned store
(delta and removal guard), the matcher (identifier hits, name hints, false-positive protection), and the path from a list
entry to the red flag, the webhook delivery and the API. DB tests use their own list key and company and remove them.
"""
from __future__ import annotations

import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.sanctions import normalize as n
from app.sanctions import parse, screen, store
from app.sanctions.sources import LISTS, ListSpec, selected

client = TestClient(app)
CN = n.Countries([("RU", "Russian Federation"), ("DE", "Germany"), ("GB", "United Kingdom"), ("IR", "Iran"), ("CN", "China")])


def make_lei(prefix18: str) -> str:
    check = 98 - int(n._digits_of(prefix18 + "00")) % 97
    return f"{prefix18}{check:02d}"


# ───────────────────────── normalisation ─────────────────────────

def test_identifiers_are_checked():
    assert n.lei_valid("253400V1H6ART1UQ0N98") and not n.lei_valid("253400V1H6ART1UQ0N97")
    assert n.isin_valid("US0378331005") and not n.isin_valid("US0378331006")
    assert n.imo_valid("9074729") and not n.imo_valid("9074728")
    assert n.id_key("lei", "253400v1h6art1uq0n98") == "lei:253400V1H6ART1UQ0N98"
    assert n.id_key("lei", "253400V1H6ART1UQ0N97") is None
    assert n.id_key("regnum", "6527449", "GB") == "regnum:GB:06527449"
    assert n.id_key("regnum", "1027739609391") is None            # a register number counts only with its country
    assert n.id_key("taxid", "7702070139", "RU") == "taxid:RU:7702070139"
    assert n.find_leis("Legal entity: 253400V1H6ART1UQ0N98; other 253400V1H6ART1UQ0N97") == ["253400V1H6ART1UQ0N98"]


def test_scheme_labels():
    assert n.scheme_of("Legal Entity Number") == "lei"
    assert n.scheme_of("Vessel Registration Identification") == "imo"
    assert n.scheme_of("Tax ID No.") == "taxid"
    assert n.scheme_of("Registration ID") == "regnum"
    assert n.scheme_of("Unified Social Credit Code (USCC)") == "regnum"
    assert n.scheme_of("Passport") == "passport"
    assert n.scheme_of("Gender") is None and n.scheme_of("Website") is None


def test_names_without_legal_forms():
    assert n.core("Siemens Aktiengesellschaft") == n.core("SIEMENS AG") == "siemens"
    assert n.core("VTB Bank Public Joint Stock Company") == n.core("PJSC VTB Bank") == "vtb bank"
    assert n.core("Société Générale S.A.") == "societe generale"
    assert n.core("LLC") == "llc"                                     # nothing left: the words stay
    assert n.generic(n.name_tokens("International Trading Group Ltd"))
    assert n.generic(["abc"]) and not n.generic(["rosneft"])
    assert n.acronym_only(n.name_tokens("MSD Capital, L.P.")) and n.generic(n.name_tokens("Asset Management One Co., Ltd."))
    assert n.similarity("vtb bank", "bank vtb") == 1.0
    assert n.is_latin("Rosneft") and not n.is_latin("Роснефть")


def test_countries():
    assert CN.code("Russia") == "RU" and CN.code("Russian Federation") == "RU" and CN.code("Germany") == "DE"
    assert CN.code("Crimea (occupied)") == "UA" and CN.code("IR") == "IR" and CN.code("Atlantis") is None


def test_list_selection():
    assert [s.key for s in selected("")] == [s.key for s in LISTS if s.key != "un_sc"]    # the UN list only when named
    assert [s.key for s in selected("eu_fsf, un_sc,unknown")] == ["eu_fsf", "un_sc"]


# ───────────────────────── parsers ─────────────────────────

OFAC = b"""<?xml version="1.0" standalone="yes"?>
<sdnList xmlns="https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/XML">
  <publshInformation><Publish_Date>12/12/2026</Publish_Date><Record_Count>2</Record_Count></publshInformation>
  <sdnEntry><uid>17013</uid><lastName>VTB BANK PUBLIC JOINT STOCK COMPANY</lastName><sdnType>Entity</sdnType>
    <programList><program>RUSSIA-EO14024</program></programList>
    <idList><id><uid>1</uid><idType>Registration ID</idType><idNumber>1027739609391</idNumber><idCountry>Russia</idCountry></id>
      <id><uid>2</uid><idType>Legal Entity Number</idType><idNumber>253400V1H6ART1UQ0N98</idNumber></id>
      <id><uid>3</uid><idType>Secondary sanctions risk:</idType><idNumber>See Section 11</idNumber></id></idList>
    <akaList><aka><uid>4</uid><type>a.k.a.</type><category>strong</category><lastName>JSC VTB BANK</lastName></aka></akaList>
    <addressList><address><uid>5</uid><city>Moscow</city><country>Russia</country></address></addressList>
  </sdnEntry>
  <sdnEntry><uid>9640</uid><firstName>Mohammed</firstName><lastName>ABU TEIR</lastName><sdnType>Individual</sdnType>
    <programList><program>NS-PLC</program></programList></sdnEntry>
</sdnList>"""

CSL = ("_id,source,entity_number,type,programs,name,title,addresses,federal_register_notice,start_date,end_date,standard_order,"
       "license_requirement,license_policy,call_sign,vessel_type,gross_tonnage,gross_registered_tonnage,vessel_flag,vessel_owner,"
       "remarks,source_list_url,alt_names,citizenships,dates_of_birth,nationalities,places_of_birth,source_information_url,ids\n"
       "abc123,Entity List (EL) - Bureau of Industry and Security,,Entity,,Example Microelectronics Co Ltd,,\"1 Road, Shenzhen, CN\","
       "85 FR 1,2020-01-01,,,For all items,Presumption of denial,,,,,,,,https://www.bis.gov/el,Example Micro; EMC,,,,,,\n"
       "def456,Denied Persons List (DPL) - Bureau of Industry and Security,,Individual,,Old Order,,,,2010-01-01,2015-01-01,,,,,,,,,,,,,,,,,,\n"
       "17013,Sectoral Sanctions Identifications List (SSI) - Treasury Department,17013,Entity,UKRAINE-EO13662,VTB BANK,,,,,,,,,,,,,,,,,,,,,,,\n"
       ).encode()

EU = """<?xml version="1.0" encoding="UTF-8"?>
<export xmlns="http://eu.europa.ec/fpi/fsd/export" generationDate="2026-12-10T15:54:36">
  <sanctionEntity designationDate="2022-02-28" euReferenceNumber="EU.1.2" logicalId="7001" unitedNationId="">
    <regulation programme="RUS" publicationDate="2022-02-28"/>
    <subjectType code="enterprise" classificationCode="E"/>
    <nameAlias wholeName="Rosneft Oil Company" nameLanguage="EN" strong="true"/>
    <nameAlias wholeName="Роснефть" nameLanguage="RU" strong="true"/>
    <identification identificationTypeCode="regnumber" number="1027700043502" countryIso2Code="RU"/>
    <identification identificationTypeCode="taxid" number="7706107510" countryIso2Code="RU"/>
    <address countryIso2Code="RU"/>
  </sanctionEntity>
</export>""".encode()

UK = """<?xml version="1.0" encoding="utf-8"?>
<Designations><DateGenerated>11/12/2026</DateGenerated>
  <Designation><DateDesignated>31/12/2020</DateDesignated><UniqueID>BEL0107</UniqueID>
    <Names><Name><Name6>BNK (UK) Ltd</Name6><NameType>Primary name</NameType></Name><Name><Name6>BNK UK Limited</Name6><NameType>Alias</NameType></Name></Names>
    <RegimeName>The Republic of Belarus (Sanctions) (EU Exit) Regulations 2019</RegimeName><IndividualEntityShip>Entity</IndividualEntityShip>
    <Addresses><Address><AddressCountry>United Kingdom</AddressCountry></Address></Addresses>
    <Entity><BusinessRegistrationNumbers><BusinessRegistrationNumber>UK Company no. 06527449</BusinessRegistrationNumber></BusinessRegistrationNumbers></Entity>
  </Designation>
  <Designation><DateDesignated>01/02/2023</DateDesignated><UniqueID>RUS9999</UniqueID>
    <Names><Name><Name1>Ivan</Name1><Name6>Petrov</Name6><NameType>Primary Name</NameType></Name></Names>
    <IndividualEntityShip>Individual</IndividualEntityShip><Nationality>Russia</Nationality></Designation>
</Designations>""".encode()

UN = b"""<?xml version="1.0" encoding="UTF-8"?>
<CONSOLIDATED_LIST dateGenerated="2026-12-13T00:00:05Z"><INDIVIDUALS/>
  <ENTITIES><ENTITY><DATAID>6908402</DATAID><FIRST_NAME>EXAMPLE TRADING NETWORK</FIRST_NAME><UN_LIST_TYPE>DRC</UN_LIST_TYPE>
    <REFERENCE_NUMBER>CDe.001</REFERENCE_NUMBER><LISTED_ON>2014-06-30</LISTED_ON><COMMENTS1>Note</COMMENTS1>
    <ENTITY_ALIAS><QUALITY>a.k.a.</QUALITY><ALIAS_NAME>ETN</ALIAS_NAME></ENTITY_ALIAS>
    <ENTITY_ADDRESS><COUNTRY>Iran</COUNTRY></ENTITY_ADDRESS></ENTITY></ENTITIES>
</CONSOLIDATED_LIST>"""


def test_parse_ofac():
    recs = list(parse.parse_ofac(OFAC, CN))
    assert [r["source_id"] for r in recs] == ["17013", "9640"]
    vtb = recs[0]
    assert vtb["entity_type"] == "entity" and vtb["countries"] == ["RU"] and vtb["aliases"] == ["JSC VTB BANK"]
    assert {(i["scheme"], i["country"]) for i in vtb["identifiers"]} == {("regnum", "RU"), ("lei", None)}
    assert set(store.id_keys(vtb)) == {"lei:253400V1H6ART1UQ0N98", "regnum:RU:1027739609391"}
    assert recs[1]["entity_type"] == "individual" and recs[1]["name"] == "Mohammed ABU TEIR"
    assert vtb["source_url"].endswith("id=17013")


def test_parse_csl_keeps_non_treasury_lists_only():
    recs = list(parse.parse_csl(CSL, CN, today=date(2026, 12, 13)))
    assert [r["source_id"] for r in recs] == ["EL:abc123"]                   # SSI (Treasury) and an expired order left out
    r = recs[0]
    assert r["countries"] == ["CN"] and r["programs"][0] == "EL" and r["aliases"] == ["Example Micro", "EMC"]
    assert r["listed_on"] == date(2020, 1, 1)


def test_parse_eu():
    (r,) = list(parse.parse_eu(EU, CN))
    assert r["source_id"] == "7001" and r["name"] == "Rosneft Oil Company" and r["aliases"] == ["Роснефть"]
    assert r["programs"] == ["EU-RUS"] and r["listed_on"] == date(2022, 2, 28) and r["countries"] == ["RU"]
    assert store.id_keys(r) == ["regnum:RU:1027700043502", "taxid:RU:7706107510"]
    assert store.name_keys(r) == ["rosneft oil"]                              # Cyrillic spelling kept, not compared


def test_parse_uk():
    bnk, person = list(parse.parse_uk(UK, CN))
    assert bnk["name"] == "BNK (UK) Ltd" and bnk["countries"] == ["GB"] and store.id_keys(bnk) == ["regnum:GB:06527449"]
    assert bnk["listed_on"] == date(2020, 12, 31)
    assert person["entity_type"] == "individual" and person["name"] == "Ivan Petrov" and person["countries"] == ["RU"]


def test_parse_un():
    (r,) = list(parse.parse_un(UN, CN))
    assert r["source_id"] == "CDe.001" and r["programs"] == ["UN-DRC"] and r["countries"] == ["IR"] and r["aliases"] == ["ETN"]


# ───────────────────────── matcher (pure) ─────────────────────────

def _entry(i, name, etype="entity", countries=(), keys=()):
    return {"id": i, "list_key": "t", "entity_type": etype, "name": name, "countries": list(countries), "id_keys": list(keys),
            "name_keys": [n.core(name)]}


def test_identifier_hit_and_name_hints(monkeypatch):
    lei = make_lei("5299000TESTR3SANC1")
    entries = [_entry(1, "Alpha Widgets AG", keys=[f"lei:{lei}"]), _entry(2, "Borealis Turbine Works", countries=["RU"]),
               _entry(3, "International Trading Group"), _entry(4, "Borealis Turbine Works", countries=["DE"]),
               _entry(5, "Ivan Petrov", "individual", ["RU"]), _entry(6, "Something Else Entirely")]
    subjects = [screen.Subject("c1", "company", "Alpha Widgets", "company", ["Alpha Widgets"], {"DE"}, {f"lei:{lei}"}),
                screen.Subject("c2", "company", "Borealis Turbine Works GmbH", "company", ["Borealis Turbine Works GmbH"], {"DE"}),
                screen.Subject("c3", "supplier", "International Trading Group Ltd", "name:x", ["International Trading Group Ltd"], {"DE"}),
                screen.Subject("c4", "person", "Petrov", "person:p", ["Petrov"], {"DE"}),
                screen.Subject("c5", "person", "Ivan Petrov", "person:q", ["Petrov Ivan"], {"RU"})]
    rows = screen.screen(subjects, entries)
    by = {(r["company_id"], r["entry_id"]): r for r in rows}
    assert by[("c1", 1)]["match_kind"] == "identifier" and by[("c1", 1)]["identifier"] == f"lei:{lei}"
    assert ("c1", 1) in by and sum(1 for r in rows if r["company_id"] == "c1") == 1   # no extra name hint for the same entry
    # same name: the entry with the company's country scores higher than the one with another country
    assert by[("c2", 4)]["score"] == 1.0 and by[("c2", 2)]["score"] == pytest.approx(0.9)
    assert any(x["code"] == "country_mismatch" for x in by[("c2", 2)]["reasons"])
    assert not any(r["company_id"] == "c3" for r in rows)                  # generic name: never compared
    assert not any(r["company_id"] == "c4" for r in rows)                  # one name word: no person hint
    assert not any(r["company_id"] == "c5" for r in rows)                  # people: no name hints by default
    monkeypatch.setenv("SANCTIONS_PERSON_HINTS", "1")
    by = {(r["company_id"], r["entry_id"]): r for r in screen.screen(subjects, entries)}
    assert by[("c5", 5)]["match_kind"] == "name" and by[("c5", 5)]["score"] == 1.0   # word order does not matter


def test_acronym_names_need_the_same_words_and_no_country_conflict():
    entries = [_entry(1, "VTB BANK PUBLIC JOINT STOCK COMPANY", countries=["RU"]), _entry(2, "YSX Tech Co., Limited", countries=["CN"]),
               _entry(3, "VTC Bank", countries=["RU"])]
    subjects = [screen.Subject("a", "holder", "JSC VTB Bank", "h", ["JSC VTB Bank"], set()),
                screen.Subject("b", "company", "YSX Tech Co., Ltd", "company", ["YSX Tech Co., Ltd"], {"US"})]
    assert [(r["company_id"], r["entry_id"]) for r in screen.screen(subjects, entries)] == [("a", 1)]


def test_similar_but_different_name_is_no_hint():
    entries = [_entry(1, "Rosneft Oil Company", countries=["RU"]), _entry(2, "HASA NEDERLAND B.V.", countries=["NL"]),
               _entry(3, "COSTAR GROUP CO., LTD.", countries=["CN"]), _entry(4, "OOO EVEREST GRUP", countries=["RU"])]
    subjects = [screen.Subject("a", "company", "Rosneft Deutschland GmbH", "company", ["Rosneft Deutschland GmbH"], {"DE"}),
                screen.Subject("b", "company", "ASR Nederland N.V.", "company", ["ASR Nederland N.V."], {"NL"}),   # other word
                screen.Subject("c", "company", "CoStar Group, Inc.", "company", ["CoStar Group, Inc."], {"US"}),   # one word, other country
                screen.Subject("d", "company", "Everest Group, Ltd.", "company", ["Everest Group, Ltd."], set())]
    rows = screen.screen(subjects, entries)
    assert rows == []                                                       # 'grup' is not 'group': short words must be equal
    assert screen.words_covered(["borealis", "turbine"], ["borealis", "turbines"]) and not screen.words_covered(["asr", "nederland"], ["hasa", "nederland"])
    assert not screen.words_covered(["sbi", "securities"], ["sb", "securities"])           # short words must be equal


# ───────────────────────── database ─────────────────────────

SPEC = ListSpec("t_r3s", "TEST", "Test list", "https://example.org/list.xml", "ofac", "test", "https://example.org")


def _rec(sid, name, keys_lei=None, etype="entity"):
    idents = [{"scheme": "lei", "value": keys_lei, "country": None, "label": "LEI"}] if keys_lei else []
    return {"source_id": sid, "entity_type": etype, "name": name, "aliases": [], "countries": ["DE"], "programs": ["TEST"],
            "identifiers": idents, "listed_on": date(2026, 1, 2), "remarks": None, "source_url": None}


@pytest.fixture
def db():
    with connect() as conn:
        yield conn
        conn.rollback()
        conn.execute("delete from sanctions_lists where list_key = %s", (SPEC.key,))
        conn.execute("delete from webhook_endpoints where description = 'r3-sanctions test'")
        conn.execute("delete from companies where slug like 'r3s-test-%%'")
        conn.commit()


def test_store_writes_the_delta_and_guards_removals(db):
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    r1 = store.apply(db, SPEC, [_rec("a", "Alpha One"), _rec("b", "Beta Two"), _rec("c", "Gamma Three")], d1, "x" * 64)
    assert r1["added"] == 3 and r1["active"] == 3
    r2 = store.apply(db, SPEC, [_rec("a", "Alpha One"), _rec("b", "Beta Two Renamed"), _rec("d", "Delta Four")], d2, "y" * 64)
    assert (r2["added"], r2["modified"], r2["removed"], r2["unchanged"]) == (1, 1, 1, 1)
    ch = {(r["source_id"], r["change"], r["changed_on"]) for r in db.execute(
        "select source_id, change, changed_on from sanctions_changes where list_key = %s", (SPEC.key,)).fetchall()}
    assert {("d", "added", d2), ("b", "modified", d2), ("c", "removed", d2)} <= ch
    r3 = store.apply(db, SPEC, [_rec("a", "Alpha One"), _rec("b", "Beta Two Renamed"), _rec("c", "Gamma Three"), _rec("d", "Delta Four")],
                     date(2026, 12, 3))
    assert r3["relisted"] == 1
    # a file that loses most of a long list: additions applied, removals withheld
    many = [_rec(f"m{i}", f"Member Name {i}") for i in range(60)]
    store.apply(db, SPEC, many, date(2026, 12, 4), force=True)
    r5 = store.apply(db, SPEC, many[:10] + [_rec("new", "Newcomer Entity")], date(2026, 12, 5))
    assert r5["status"] == "withheld" and r5["withheld"] == 50 and r5["added"] == 1
    assert db.execute("select status from sanctions_lists where list_key = %s", (SPEC.key,)).fetchone()["status"] == "withheld"


def test_hit_gives_red_flag_webhook_and_api(db):
    from app.sanctions import run_screen
    lei = make_lei("5299000TESTR3SANC2")
    slug = f"r3s-test-{uuid.uuid4().hex[:8]}"
    cid = db.execute("insert into companies (slug, name, country_code, lei) values (%s, 'R3S Testwerke AG', 'DE', %s) returning id::text",
                     (slug, lei)).fetchone()["id"]
    db.execute("""insert into webhook_endpoints (url, secret, events, description, created_by)
                  values ('https://example.org/hook', 'whsec_test', '{sanctions.match}', 'r3-sanctions test', 'test')""")
    db.commit()
    store.apply(db, SPEC, [_rec("hit", "R3S Testwerke", lei), _rec("hint", "R3S Testwerke Aktiengesellschaft International")],
                date(2026, 12, 1))
    res = run_screen([cid])
    assert res["identifier"] == 1 and cid in res["changed"] and res["webhook_deliveries"] >= 1
    flags = db.execute("select flag, severity from red_flags where company_id = %s", (cid,)).fetchall()
    assert {"flag": "sanctions_listed", "severity": "high"} in flags
    d = db.execute("""select d.payload from webhook_deliveries d join webhook_endpoints e on e.id = d.endpoint_id
                      where e.description = 'r3-sanctions test'""").fetchone()["payload"]
    assert d["type"] == "sanctions.match" and d["data"]["identifier"] == f"lei:{lei}"
    assert run_screen([cid])["webhook_deliveries"] == 0                       # the same hit is not sent again
    j = client.get(f"/v1/companies/{slug}/sanctions-screening").json()
    assert j["status"] == "hit" and j["hits"][0]["entry"]["source_id"] == "hit" and "not legal advice" in j["note"]
    de = client.get(f"/v1/companies/{slug}/sanctions-screening", headers={"Accept-Language": "de"}).json()
    assert "keine Rechtsberatung" in de["note"]
    rf = client.get(f"/v1/companies/{slug}/red-flags", headers={"Accept-Language": "de"}).json()
    assert any(f["flag"] == "sanctions_listed" and "Sanktions" in f["title"] for f in rf["flags"])
    ch = client.get("/v1/sanctions/changes", params={"list": SPEC.key}).json()
    assert ch["total"] == 0                                                    # the list's first import is no change of the list
    ch = client.get("/v1/sanctions/changes", params={"list": SPEC.key, "include_initial": "true"}).json()
    assert ch["total"] == 2 and {i["change"] for i in ch["items"]} == {"initial_import"}
    assert "First import" in ch["items"][0]["label"]
    # the entry leaves the list: the match closes and the red flag goes
    store.apply(db, SPEC, [_rec("hint", "R3S Testwerke Aktiengesellschaft International")], date(2026, 12, 2), force=True)
    assert client.get(f"/v1/companies/{slug}/sanctions-screening").json()["status"] != "hit"   # removed: hidden before the next screening
    assert client.get("/v1/sanctions/changes", params={"list": SPEC.key}).json()["items"][0]["change"] == "removed"
    run_screen([cid])
    assert not db.execute("select 1 from red_flags where company_id = %s and flag like 'sanctions%%'", (cid,)).fetchall()
    assert client.get(f"/v1/companies/{slug}/sanctions-screening").json()["status"] != "hit"


def test_tables_are_not_exported():
    from app import exports
    assert "sanctions_".startswith(exports.EXCLUDED_PREFIXES) or any(p == "sanctions_" for p in exports.EXCLUDED_PREFIXES)



def test_one_word_names_need_a_matching_country():
    entries = [_entry(1, "Borealis", countries=["DE"]), _entry(2, "Borealis", countries=["RU"]), _entry(3, "Borealis"),
               _entry(4, "Nordwind Logistik", countries=["UK"])]
    subjects = [screen.Subject("a", "company", "Borealis GmbH", "company", ["Borealis GmbH"], {"DE"}),
                screen.Subject("b", "company", "Borealis Inc.", "company", ["Borealis Inc."], set()),
                screen.Subject("c", "company", "Nordwind Logistik Ltd", "company", ["Nordwind Logistik Ltd"], {"GB"})]
    by = {(r["company_id"], r["entry_id"]): r for r in screen.screen(subjects, entries)}
    assert any(x["code"] == "country_match" for x in by[("a", 1)]["reasons"])  # same country
    assert by[("a", 1)]["score"] > by[("a", 3)]["score"]
    assert ("a", 2) not in by                                                 # another country: no hint at all
    assert by[("a", 3)]["score"] < 1.0 and any(x["code"] == "country_unknown" for x in by[("a", 3)]["reasons"])
    assert all(r["score"] < 1.0 for k, r in by.items() if k[0] == "b")        # no country on our side: never 1.0
    assert any(x["code"] == "country_match" for x in by[("c", 4)]["reasons"])  # UK on the list is GB


def test_country_codes_uk_and_case():
    from app import webhooks

    assert n.Countries([]).code("UK") == "GB" and n.Countries([]).code("de") == "DE" and n.iso2("el") == "GR"
    assert webhooks.matches({"countries": ["de"]}, {"countries": {"DE"}})
    assert webhooks.matches({"countries": ["UK"]}, {"countries": {"GB"}})
    assert not webhooks.matches({"countries": ["fr"]}, {"countries": {"DE"}})


def test_first_import_is_initial_and_later_additions_are_added(db):
    r1 = store.apply(db, SPEC, [_rec("a", "Alpha One"), _rec("b", "Beta Two")], date(2026, 12, 1))
    r2 = store.apply(db, SPEC, [_rec("a", "Alpha One"), _rec("b", "Beta Two"), _rec("c", "Gamma Three")], date(2026, 12, 2))
    assert r1["initial_import"] and not r2["initial_import"]
    ch = {(r["source_id"], r["change"]) for r in db.execute("select source_id, change from sanctions_changes where list_key = %s", (SPEC.key,))}
    assert ch == {("a", "initial_import"), ("b", "initial_import"), ("c", "added")}
