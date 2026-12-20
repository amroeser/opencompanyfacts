"""Source inventory (tools/source_inventory.py, docs/sources.md): every host in the code is listed, every read host has its
licence and conditions, and the generated page is current."""
import json

from tools import source_inventory as si


def test_every_host_in_the_code_is_listed_with_terms():
    assert si.problems() == []


def test_sources_page_is_generated_and_current():
    assert si.DOC.read_text("utf-8") == si.render(), "run python tools/source_inventory.py"


def test_an_unknown_host_fails(monkeypatch):
    inv = si.inventory()
    monkeypatch.setattr(si, "code_hosts", lambda dirs=("app", "tools"): {"new-source.example.org": ["app/x.py"]})
    assert any("new-source.example.org in app/x.py" in p for p in si.problems(inv))


def test_a_read_host_without_terms_fails():
    inv = si.inventory()
    host = next(iter(inv["hosts"]))
    inv["hosts"][host] = {**inv["hosts"][host], "terms": None}
    assert any(p.startswith(f"{host}: no licence") for p in si.problems(inv))


def test_suffix_terms_and_exact_terms():
    terms = {".europa.eu": {"licence": "EU"}, "eur-lex.europa.eu": {"licence": "EUR-Lex"}}
    assert si.terms_for("www.eba.europa.eu", terms)["licence"] == "EU"
    assert si.terms_for("eur-lex.europa.eu", terms)["licence"] == "EUR-Lex"
    assert si.terms_for("example.org", terms) is None


def test_the_local_model_download_is_listed():
    listed = json.loads((si.APP / "source_targets.json").read_text("utf-8"))
    assert any(t["url"].startswith("https://huggingface.co/") for t in listed["targets"])
    assert "huggingface.co" in si.inventory()["hosts"]
