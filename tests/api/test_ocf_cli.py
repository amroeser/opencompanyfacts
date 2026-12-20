"""The ocf command-line client (sdk/python/ocf_cli) with a mocked API, plus one run against the app itself."""
import io
import json
import sys
import tomllib
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "sdk" / "python"))

from ocf_cli import cli  # noqa: E402
from opencompanyfacts import Client  # noqa: E402

ASML = {"id": "11111111-1111-1111-1111-111111111111", "slug": "asml", "name": "ASML Holding N.V.", "lei": "724500Y6DUVHQD6OXN27",
        "country_name": "Netherlands", "isins": ["NL0010273215"], "listing_status": "listed", "filings_count": 3}
FIN = {"currency": "EUR", "rows": [
    {"code": "revenue", "label": "Revenue", "statement": "IS", "values": {
        "2024": {"value": 28262900000.0, "source_filing_id": "f24", "concept": "ifrs-full:Revenue", "known_from": "2025-02-12"},
        "2023": {"value": 27558500000.0, "source_filing_id": "f23", "concept": "ifrs-full:Revenue", "known_from": "2024-02-14"}}},
    {"code": "net_income", "label": "Net income", "statement": "IS", "values": {
        "2024": {"value": 7571600000.0, "source_filing_id": "f24", "concept": "ifrs-full:ProfitLoss", "known_from": "2025-02-12"}}}]}
RATIOS = {"years": [2024, 2023], "ratios": [{"code": "net_margin", "label": "Net margin", "values": {"2024": {"value": 0.268}, "2023": {"value": 0.28}}}]}
seen: list[httpx.Request] = []


def api(request: httpx.Request) -> httpx.Response:
    seen.append(request)
    p, q = request.url.path, dict(request.url.params)
    if p == "/v1/companies/asml":
        return httpx.Response(200, json=ASML)
    if p.startswith("/v1/companies/") and p.count("/") == 3:
        return httpx.Response(404, json={"title": "Not Found", "detail": "Company not found"})
    if p == "/v1/companies":
        if q.get("q") == "724500Y6DUVHQD6OXN27":
            return httpx.Response(200, json={"total": 1, "items": [{"slug": "asml", "name": "ASML Holding N.V.", "lei": ASML["lei"]}]})
        if q.get("q") == "holding":
            return httpx.Response(200, json={"total": 2, "items": [{"slug": "asml", "name": "ASML Holding"}, {"slug": "x", "name": "X Holding"}]})
        if q.get("q") != "asml":
            return httpx.Response(200, json={"total": 0, "items": []})
        return httpx.Response(200, json={"total": 1, "items": [{"slug": "asml", "name": "ASML Holding N.V.", "country_code": "NL",
                                                                "lei": ASML["lei"], "filings": 3}]})
    if p == "/v1/companies/asml/financials":
        return httpx.Response(200, json=FIN)
    if p == "/v1/companies/asml/ratios":
        return httpx.Response(200, json=RATIOS)
    if p == "/v1/companies/asml/peers/industry":
        return httpx.Response(200, json={"basis": "industry", "basis_label": "same industry", "columns": [{"code": "net_margin"}],
                                         "items": [{"slug": "asml", "name": "ASML", "is_self": True, "values": {"net_margin": 0.27}},
                                                   {"slug": "asmi", "name": "ASM International", "is_self": False, "values": {"net_margin": 0.2}}]})
    if p == "/v1/companies/asml/news":
        return httpx.Response(200, json={"total": 1, "attribution": "GDELT", "items": [
            {"published_at": "2026-12-01T08:00:00Z", "source_name": "Reuters", "title": "ASML ships", "url": "https://example.com/a"}]})
    if p == "/v1/companies/asml/prices":
        return httpx.Response(200, json={"symbol": "ASML.AS", "currency": "EUR", "attribution": "Yahoo", "interval": "1d",
                                         "bars": [{"date": "2026-12-01", "close": 700.5}]})
    if p == f"/v1/companies/{ASML['id']}/filings":
        return httpx.Response(200, json=[{"id": "f24", "released_at": "2025-02-12T07:00Z", "type_code": "AR", "fiscal_year": 2024,
                                          "title": "Annual report 2024", "source_name": "filings.xbrl.org"}])
    if p == "/v1/exports":
        return httpx.Response(200, json=[{"date": "2026-12-12", "licence": "CC BY 4.0\n...", "files": [{}, {}]}])
    return httpx.Response(500, json={"detail": f"unexpected {p}"})


def run(*argv: str, transport=None) -> tuple[int, str]:
    seen.clear()
    client = Client(base_url="http://api.test")
    client.set_httpx_client(httpx.Client(base_url="http://api.test", transport=transport or httpx.MockTransport(api)))
    out = io.StringIO()
    code = cli.main(list(argv), client=client, out=out)
    return code, out.getvalue()


def test_search_table_and_options_before_or_after_the_command():
    code, out = run("search", "asml")
    assert code == 0 and out.splitlines()[0].split()[:3] == ["slug", "name", "country_code"] and "asml" in out
    assert json.loads(run("--json", "search", "asml")[1])["total"] == 1
    assert run("search", "asml", "--csv")[1].startswith("slug,name,country_code")


def test_company_by_slug_and_by_lei():
    code, out = run("company", "asml")
    assert code == 0 and "Netherlands" in out and "NL0010273215" in out
    code, out = run("company", "724500Y6DUVHQD6OXN27", "--json")
    assert code == 0 and json.loads(out)["slug"] == "asml"


def test_ambiguous_and_unknown_company():
    assert run("company", "holding")[0] == 3


def test_financials_wide_long_and_as_of():
    code, out = run("financials", "asml", "--as-of", "2024-06-30", "--statement", "IS", "--csv")
    assert code == 0
    req = next(r for r in seen if r.url.path.endswith("/financials"))
    assert req.url.params["as_of"] == "2024-06-30" and req.url.params["statement"] == "IS"
    lines = out.splitlines()
    assert lines[0] == "code,label,statement,2024,2023" and lines[1].startswith("revenue,Revenue,IS,28262900000.0,27558500000.0")
    long = run("financials", "asml", "--long", "--csv")[1].splitlines()
    assert long[0] == "code,label,statement,period,value,source_filing_id,concept,known_from,page"
    assert "revenue,Revenue,IS,2024,28262900000.0,f24,ifrs-full:Revenue,2025-02-12," in long
    assert json.loads(run("financials", "asml", "--json")[1]) == FIN       # the API's JSON unchanged


def test_ratios_peers_news_prices_filings():
    assert run("ratios", "asml", "--csv")[1].splitlines() == ["code,label,2024,2023", "net_margin,Net margin,0.268,0.28"]
    peers = run("peers", "asml", "--csv")[1].splitlines()
    assert peers[0] == "slug,name,country,year,currency,self,net_margin" and peers[1].startswith("asml,ASML,,,,*,0.27")
    assert "ASML ships" in run("news", "asml")[1]
    assert run("prices", "asml", "--from", "2026-11-01", "--csv")[1].splitlines()[1].startswith("2026-12-01,,,,700.5")
    assert next(r for r in seen if r.url.path.endswith("/prices")).url.params["from"] == "2026-11-01"
    code, out = run("filings", "asml", "--type", "AR")
    assert code == 0 and "Annual report 2024" in out and "2025-02-12" in out
    assert next(r for r in seen if r.url.path.endswith("/filings")).url.params["type"] == "AR"


def test_export_writes_files(tmp_path):
    code, out = run("export", "asml", "--out", str(tmp_path / "asml"), "--as-of", "2025-01-01")
    assert code == 0 and "financials.csv" in out
    files = sorted(p.name for p in (tmp_path / "asml").iterdir())
    assert files == ["company.json", "filings.csv", "financials.csv", "ratios.csv"]
    assert "f24" in (tmp_path / "asml" / "financials.csv").read_text()
    assert all(r.url.params.get("as_of") == "2025-01-01" for r in seen if r.url.path.endswith(("/financials", "/ratios")))
    assert run("export", "--snapshots", "--csv")[1].splitlines()[1] == "2026-12-12,2,CC BY 4.0"
    assert run("export", "asml")[0] == 2                                        # no --out


def test_errors_exit_codes():
    def down(request):
        raise httpx.ConnectError("refused", request=request)
    assert run("company", "asml", transport=httpx.MockTransport(down))[0] == 1
    assert run("financials", "nothing-here")[0] == 3
    with pytest.raises(SystemExit) as e:
        run("financials")
    assert e.value.code == 2


def test_key_goes_into_the_header_never_the_url():
    c = cli.make_client("http://api.test/", "of_test_secret", "de")
    h = c.get_httpx_client().headers
    assert h["X-API-Key"] == "of_test_secret" and h["Accept-Language"] == "de" and "User-Agent" in h
    assert "X-API-Key" not in cli.make_client("http://api.test", None).get_httpx_client().headers


def test_entry_point_is_declared():
    meta = tomllib.loads((ROOT / "sdk/python/pyproject.toml").read_text())
    assert meta["project"]["scripts"]["ocf"] == "ocf_cli.cli:main"
    assert "ocf_cli" in meta["tool"]["pdm"]["build"]["includes"]


def test_against_the_app():
    """The CLI against the real API (CI fixture) through the app's test client."""
    from fastapi.testclient import TestClient

    from app.main import app
    client = Client(base_url="http://testserver")
    client.set_httpx_client(TestClient(app))
    out = io.StringIO()
    assert cli.main(["financials", "asml-holding-n-v", "--statement", "IS", "--csv"], client=client, out=out) == 0
    rows = out.getvalue().splitlines()
    assert rows[0].startswith("code,label,statement,") and any(r.startswith("revenue,") for r in rows)
    out = io.StringIO()
    assert cli.main(["company", "724500Y6DUVHQD6OXN27", "--json"], client=client, out=out) == 0
    assert json.loads(out.getvalue())["slug"] == "asml-holding-n-v"
