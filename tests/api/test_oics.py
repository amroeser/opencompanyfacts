"""OICS taxonomy, crosswalks, classifier rules and API routes."""
import csv

from fastapi.testclient import TestClient

from app.main import app
from app.oics import HERE, node_map, nodes, taxonomy
from app.oics.__main__ import (TEXT_MARGIN, best_rule, best_text_rule, classify, keyword_index, sic_rules, text_rules,
                               wikidata_refine_rules, wikidata_rules)

client = TestClient(app)
NAMES = {c: n["name"] for c, n in node_map().items()}


def test_taxonomy_shape_and_licence():
    tax = taxonomy()
    assert tax["license"]["id"] == "CC-BY-4.0"
    ns = nodes()
    levels = [n["level"] for n in ns]
    assert levels.count("sector") == 11 and levels.count("class") == 160
    # parents always precede children (needed for FK-safe inserts)
    seen = set()
    for n in ns:
        assert n["parent_code"] is None or n["parent_code"] in seen
        seen.add(n["code"])


def test_crosswalk_targets_exist():
    codes = set(node_map())
    for f in ("sic_crosswalk.csv", "wikidata_crosswalk.csv", "sic_refine.csv", "wikidata_refine.csv", "text_rules.csv"):
        with open(HERE / f, newline="") as fh:
            for r in csv.DictReader(fh):
                assert r["oics_code"] in codes, (f, r)


def test_sic_longest_prefix_and_confidence():
    sics, wd, kw = sic_rules(), wikidata_rules(), keyword_index()
    code, conf, method, basis = classify("3674", "Semiconductors & Related Devices", None, sics, wd, kw, NAMES)
    assert code == "TC.SC.SEM.CHP" and conf == 0.9 and method == "sic_crosswalk" and "SIC 3674" in basis
    code, conf, *_ = classify("2899", "Chemicals NEC", None, sics, wd, kw, NAMES)  # only 2-digit '28' matches
    assert code == "MA.CH.SAC.PFC" and conf == 0.7


def test_wikidata_and_keyword_and_none():
    sics, wd, kw = sic_rules(), wikidata_rules(), keyword_index()
    code, conf, method, _ = classify(None, None, "Iron and steel industry", sics, wd, kw, NAMES)
    assert code == "MA.MM.STL.STL" and method == "wikidata_crosswalk" and conf >= 0.5
    assert classify(None, None, "Activities of head offices", sics, wd, kw, NAMES) is None  # too broad: stay null
    assert classify(None, None, None, sics, wd, kw, NAMES) is None


def test_wikidata_text_refinement_picks_the_strongest_rule():
    rules = {r["oics_code"]: r for r in wikidata_refine_rules() if r["wikidata_label"] == "Financial services"}
    bank, exch, reins = rules["FI.BK.BNK.UNV"], rules["FI.MK.MKI.EXC"], rules["FI.IS.INS.REI"]
    # an exchange operator mentions deposits now and then (3 %), below the bank rule's share; the exchange rule wins
    assert best_rule([(bank, 16, 521), (exch, 25, 521), (reins, 0, 521)])[0] is exch
    # a bank: both bank and exchange rules apply, the one with more matching passages wins
    assert best_rule([(bank, 182, 1104), (exch, 40, 1104)])[0] is bank
    assert best_rule([(bank, 4, 20)]) is None             # fewer than REFINE_MIN_HITS passages: no refinement
    assert best_rule([(reins, 3, 1000), (bank, 2, 1000)]) is None
    labels = {r["wikidata_label"] for r in wikidata_refine_rules()}
    assert "Financial service activities, except insurance and pension funding" in labels  # quoted CSV field


def test_api_tree_node_and_company():
    r = client.get("/v1/oics")
    assert r.status_code == 200
    d = r.json()
    assert d["version"] == "0.4.0" and "CC BY 4.0" in d["attribution"] and len(d["sectors"]) == 11
    r = client.get("/v1/oics/TC.SC")
    assert r.status_code == 200 and r.json()["node"]["name"]
    assert client.get("/v1/oics/ZZ").status_code == 404
    r = client.get("/v1/companies/asml-holding-n-v/oics")
    if r.status_code == 200:  # classified in this DB
        j = r.json()
        assert j["code"].startswith("TC.SC") and j["basis"] and j["path"][0]["level"] == "sector"


def test_tree_search_keeps_ancestors():
    d = client.get("/v1/oics", params={"q": "reinsurance"}).json()
    assert [s["code"] for s in d["sectors"]] == ["FI"]

def test_report_text_rules_need_a_clear_winner():
    rules = {r["oics_code"]: r for r in text_rules()}
    ren, cln = rules["UT.UT.ELY.REN"], rules["IN.EQ.ELE.CLN"]
    # a wind-farm developer: wind farms in 46 % of 1,248 passages
    assert best_text_rule([(ren, 582, 1248)])[0] is ren
    # a turbine maker mentions wind farms in 17 % of its passages: below the 30 % of the generation rule, nothing applies
    assert best_text_rule([(ren, 87, 500)]) is None
    # two classes about as strong: no class rather than a guess
    assert best_text_rule([(ren, 400, 1000), (cln, 400 / TEXT_MARGIN + 1, 1000)]) is None
    assert best_text_rule([(ren, 400, 1000), (cln, 150, 1000)])[0] is ren
    assert best_text_rule([(cln, 4, 20)]) is None  # fewer than REFINE_MIN_HITS passages


def test_text_rules_are_valid_simple_tsqueries():
    from app.db import connect

    with connect() as conn:
        for r in text_rules() + [r for r in wikidata_refine_rules() if r.get("tsquery_simple")]:
            q = r["tsquery"] if "wikidata_label" not in r else r["tsquery_simple"]
            assert conn.execute("select to_tsquery('simple', %s)::text <> '' as ok", (q,)).fetchone()["ok"], r
            assert 0 < float(r["min_share"]) < 1 and r["note"]


def test_it_services_from_report_text_and_sic_7370_is_an_online_platform():
    rules = {r["oics_code"]: r for r in text_rules()}
    it = rules["TC.IT.ITS.ITC"]
    assert best_text_rule([(it, 160, 809)])[0] is it      # adesso: a fifth of the passages
    assert best_text_rule([(it, 35, 1206)]) is None       # a software maker that mentions IT services now and then
    sics, names = sic_rules(), {c: c for c in ("CM.OL.OLP.OLP", "TC.IT.ITS.ITC")}
    assert classify("7370", "", None, sics, {}, [], names)[0] == "CM.OL.OLP.OLP"
    assert classify("7371", "", None, sics, {}, [], names)[0] == "TC.IT.ITS.ITC"
