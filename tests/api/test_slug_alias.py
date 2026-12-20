"""Company slugs (app/slug_alias.py): ASCII spelling for new companies, the rename rule for old lossy slugs, and the
301 from an old slug to the current one (API) without breaking lookups by the old slug."""
import uuid

from fastapi.testclient import TestClient

from app import slug_alias as sa
from app.db import connect
from app.main import app

client = TestClient(app)


def test_company_slug_transliterates():
    assert sa.company_slug("Deutsche Börse AG") == "deutsche-boerse-ag"
    assert sa.company_slug("Münchener Rückversicherungs-Gesellschaft") == "muenchener-rueckversicherungs-gesellschaft"
    assert sa.company_slug("Łódź Straße & Co.") == "lodz-strasse-co"
    assert sa.company_slug("Société Générale") == "societe-generale"
    assert sa.company_slug("Ørsted A/S") == "orsted-a-s"
    assert sa.slugify("Deutsche Börse AG") == "deutsche-b-rse-ag"        # the old spelling, still matched for old links
    assert len(sa.company_slug("x" * 200)) == 80
    from app.ingest_esef import slugify
    assert slugify("Deutsche Börse AG") == "deutsche-boerse-ag"          # new companies get the ASCII slug


def test_rename_rule_keeps_the_old_slug_as_a_301():
    tag = uuid.uuid4().hex[:6]
    name = f"Prüfwerk Größe {tag} AG"
    old = sa.slugify(name)
    with connect() as conn:
        cid = conn.execute("insert into companies (slug, name, country_code) values (%s, %s, 'DE') returning id::text", (old, name)).fetchone()["id"]
        conn.commit()
        try:
            st = sa.reslug(conn, company_ids=[cid])
            assert st["renamed"] == 1
            new = conn.execute("select slug from companies where id = %s", (cid,)).fetchone()["slug"]
            assert new == f"pruefwerk-groesse-{tag}-ag"
            assert sa.reslug(conn, company_ids=[cid])["renamed"] == 0          # idempotent
            sa._alias_cache.clear()
            r = client.get(f"/v1/companies/{old}?lang=de", follow_redirects=False)
            assert r.status_code == 301 and r.headers["location"] == f"/v1/companies/{new}?lang=de"
            r = client.get(f"/v1/companies/{old}/news", follow_redirects=False)
            assert r.status_code == 301 and r.headers["location"] == f"/v1/companies/{new}/news"
            assert client.get(f"/v1/companies/{old}").json()["slug"] == new       # a client that follows lands on it
            from app.main import _company_id
            assert _company_id(conn, old) == cid                                  # lookups by the old slug (filters, MCP)
        finally:
            conn.rollback()
            conn.execute("delete from companies where id = %s", (cid,))
            conn.commit()
            sa._alias_cache.clear()


def test_rename_skips_a_taken_slug():
    tag = uuid.uuid4().hex[:6]
    with connect() as conn:
        a = conn.execute("insert into companies (slug, name) values (%s, %s) returning id::text", (f"m-ller-{tag}", f"Müller {tag}")).fetchone()["id"]
        b = conn.execute("insert into companies (slug, name) values (%s, %s) returning id::text", (f"mueller-{tag}", f"Mueller {tag}")).fetchone()["id"]
        conn.commit()
        try:
            sa.reslug(conn, company_ids=[a])
            assert conn.execute("select slug from companies where id = %s", (a,)).fetchone()["slug"] == f"m-ller-{tag}"
        finally:
            conn.rollback()
            conn.execute("delete from companies where id = any(%s::uuid[])", ([a, b],))
            conn.commit()
