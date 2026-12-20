"""Download of the presentation and the way its language travels. No database: the router alone with a stand-in for the job."""
from contextlib import contextmanager

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.report_pdf import jobs
from app.routers import report_pdf as R

ID = "3f2b8c1e-0000-4000-8000-000000000001"
HASH = "0123456789abcdef" * 2


@pytest.fixture
def api(monkeypatch, tmp_path):
    app = FastAPI()
    app.include_router(R.router)
    monkeypatch.setattr(R.jobs, "folder", lambda: tmp_path)

    @contextmanager
    def connect():
        yield object()
    monkeypatch.setattr(R, "connect", connect)
    return TestClient(app), tmp_path


def _job(monkeypatch, **kw):
    j = {"id": ID, "slug": "muster-ag", "status": "done", "file": f"{HASH}.pdf", "result": {"presentation": f"{HASH}-de.pptx"}, "error": None, **kw}
    monkeypatch.setattr(jobs, "get", lambda conn, job_id: j if job_id == ID else None)


@pytest.mark.parametrize("lang", ["de", "en"])
def test_presentation_is_sent_with_its_language_in_the_name(api, monkeypatch, lang):
    c, folder = api
    (folder / f"{HASH}-{lang}.pptx").write_bytes(b"PK deck")
    _job(monkeypatch, result={"presentation": f"{HASH}-{lang}.pptx"})
    r = c.get(f"/v1/report-pdf/{ID}/presentation")
    assert r.status_code == 200 and r.content == b"PK deck" and r.headers["content-type"] == R.PPTX
    assert f"praesentation-muster-ag-{lang}.pptx" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "private, no-store" and r.headers["x-robots-tag"] == "noindex"


@pytest.mark.parametrize("kw", [{"status": "running"}, {"status": "failed", "result": None}, {"result": {}}, {"result": {"presentation": None}}, {"result": {"presentation": "../../secret.pptx"}},
                                {"result": {"presentation": f"{HASH}-fr.pptx"}}, {"result": {"presentation": f"{HASH}.pdf"}}])
def test_no_presentation_or_a_strange_name_is_refused(api, monkeypatch, kw):
    _job(monkeypatch, **kw)
    assert api[0].get(f"/v1/report-pdf/{ID}/presentation").status_code == 409


def test_cleaned_up_and_unknown(api, monkeypatch):
    _job(monkeypatch)
    assert api[0].get(f"/v1/report-pdf/{ID}/presentation").status_code == 410
    assert api[0].get("/v1/report-pdf/3f2b8c1e-0000-4000-8000-000000000002/presentation").status_code == 404
    assert api[0].get("/v1/report-pdf/not-an-id/presentation").status_code == 404


def test_language_and_format_go_into_the_job_and_into_the_load(api, monkeypatch):
    seen = {}
    monkeypatch.setattr(R, "_cid", lambda conn, key: "cid")
    monkeypatch.setattr(jobs, "narrative_for", lambda *a: None)
    monkeypatch.setattr(jobs, "create", lambda conn, cid, opt, research=None: seen.update(job=opt) or ID)
    monkeypatch.setattr(R, "_load_first", lambda conn, cid, request, report: None)
    r = api[0].post("/v1/companies/muster-ag/report-pdf", json={"language": "en", "presentation": False})
    assert r.status_code == 202 and r.json() == {"id": ID, "status": "queued"}
    assert seen["job"]["language"] == "en" and seen["job"]["presentation"] is False
    monkeypatch.setattr(R, "_load_first", lambda conn, cid, request, report: seen.update(load=report) or "load-1")
    r = api[0].post("/v1/companies/muster-ag/report-pdf", json={"language": "en"})
    assert r.json() == {"id": None, "status": "loading", "load_id": "load-1"}
    assert seen["load"]["language"] == "en" and seen["load"]["presentation"] is True and "research_job_id" in seen["load"]
    api[0].post("/v1/companies/muster-ag/report-pdf", json={})
    assert seen["load"]["language"] == "de" and seen["load"]["presentation"] is True
    assert api[0].post("/v1/companies/muster-ag/report-pdf", json={"language": "fr"}).status_code == 422


def test_the_report_after_a_load_keeps_language_and_format(monkeypatch):
    from app import company_load
    seen = {}
    monkeypatch.setattr(jobs, "create", lambda conn, cid, opt, research=None: seen.update(opt=opt, research=research) or ID)

    class Conn:
        def execute(self, *a):
            return self

        def fetchone(self):
            return {"report_job_id": ID}

        def commit(self):
            pass
    company_load.make_report(Conn(), {"id": "l", "company_id": "c"}, {"language": "en", "presentation": True, "web": False, "research_job_id": None})
    assert seen["opt"] == {"language": "en", "presentation": True, "web": False} and seen["research"] is None


@pytest.mark.parametrize("old,new,words,side", [(50e6, 51e6, "fast gleich: 51,0 Mio. EUR", "plus"), (50e6, 80e6, "stieg in drei Jahren von 50,0 Mio. EUR auf 80,0 Mio. EUR", "plus"), (200e6, 100e6, "sank in drei Jahren von 200 Mio. EUR auf 100 Mio. EUR", "minus")])
def test_dividend_over_three_years(old, new, words, side):
    from app.report_pdf.findings import findings
    m = {"base": 2025, "fy_base": 2025, "years": [2022, 2023, 2024, 2025], "type": "short", "currency": "EUR", "v": {"dividends_paid": {2022: old, 2023: old, 2024: new, 2025: new}}}
    f = next(x for x in findings(m) if x["key"] == "dividend_trend")
    assert words in f["text"] and f["side"] == side
