"""News stories in the database and the API: the clustering job links one story across companies; /v1/news and
/v1/companies/{key}/news carry story, tier, event type and scores, group=story, sort=importance, min_confidence; the story
detail route. Runs against the dev/CI database and removes its rows afterwards."""
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import news_cluster as nc
from app.main import app

client = TestClient(app)


@pytest.fixture()
def stored_story():
    from app.db import connect
    tag = uuid.uuid4().hex[:8]
    now = datetime.now(UTC).replace(microsecond=0)
    with connect() as conn:
        comps = conn.execute("select id::text, slug from companies where merged_into_id is null order by slug limit 2").fetchall()
        if len(comps) < 2:
            pytest.skip("needs two companies in the database")
        (a, b) = comps
        rows = [
            (a["id"], "gdelt", "reuters.com", f"Siemens raises full-year outlook after strong third quarter {tag}",
             f"https://www.reuters.com/{tag}/1", now - timedelta(hours=3), 0.9),
            (a["id"], "gdelt", "handelsblatt.com", f"Siemens raises full-year outlook after strong third quarter {tag} - Handelsblatt",
             f"https://www.handelsblatt.com/{tag}/2", now - timedelta(hours=2), 0.9),
            (b["id"], "gdelt", "faz.net", f"Siemens raises full-year outlook after strong third quarter {tag}",
             f"https://www.faz.net/{tag}/3", now - timedelta(hours=1), 0.7),
            (a["id"], "issuer_rss", "Muster", f"Muster opens office in Lisbon {tag}",
             f"https://muster.example/{tag}/4", now - timedelta(hours=5), 1.0),
        ]
        ids = []
        for cid, key, src, title, url, ts, conf in rows:
            ids.append(conn.execute(
                """insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at, language,
                                           match_confidence) values (%s,%s,%s,%s,%s,%s,%s,'english',%s) returning id::text""",
                (cid, key, src, title, url, f"{title.lower()} {url}", ts, conf)).fetchone()["id"])
        conn.commit()
        nc.run(conn)
        yield {"a": a, "b": b, "ids": ids, "tag": tag}
        sids = [r["story_id"] for r in conn.execute("select story_id from news_items where id = any(%s::uuid[])", (ids,))]
        conn.execute("delete from news_items where id = any(%s::uuid[])", (ids,))
        conn.execute("delete from news_stories where id = any(%s::uuid[])", ([s for s in sids if s],))
        conn.commit()


def test_job_links_one_story_across_companies(stored_story):
    from app.db import connect
    with connect() as conn:
        rows = conn.execute("""select n.id::text, n.story_id, n.tier, n.importance, n.credibility, n.cluster_version,
                                      s.item_count, s.publisher_count, s.company_count, s.phase
                               from news_items n left join news_stories s on s.id = n.story_id
                               where n.id = any(%s::uuid[])""", (stored_story["ids"],)).fetchall()
    by = {r["id"]: r for r in rows}
    s1, s2, s3, s4 = (by[i] for i in stored_story["ids"])
    assert s1["story_id"] and s1["story_id"] == s2["story_id"] == s3["story_id"]
    assert s4["story_id"] and s4["story_id"] != s1["story_id"]
    assert s1["item_count"] == 3 and s1["publisher_count"] == 3 and s1["company_count"] == 2
    assert s1["tier"] == 2 and s1["importance"] is not None and s1["credibility"] is not None
    assert all(r["cluster_version"] == nc.VERSION for r in rows)


def test_api_fields_and_grouping(stored_story):
    slug = stored_story["a"]["slug"]
    r = client.get(f"/v1/companies/{slug}/news?limit=50")
    assert r.status_code == 200
    body = r.json()
    assert body["sort"] == "date" and body["group"] is None and body["activity"] is not None
    mine = [i for i in body["items"] if stored_story["tag"] in i["title"]]
    assert len(mine) == 3
    for i in mine:
        assert {"story_id", "tier", "tier_label", "event_type", "event_label", "importance", "credibility", "publisher_count"} <= set(i)
    assert mine[0]["published_at"] >= mine[-1]["published_at"]  # default stays newest first

    g = client.get(f"/v1/companies/{slug}/news?limit=50&group=story").json()
    stories = [i for i in g["items"] if stored_story["tag"] in i["title"]]
    assert len(stories) == 2
    big = next(i for i in stories if i["story"] and i["story"]["item_count"] == 3)
    assert big["story"]["in_list"] == 2 and big["story"]["publisher_count"] == 3 and big["story"]["company_count"] == 2
    assert len(big["story"]["more"]) == 2  # the other company's article is listed as a further source
    assert g["total"] <= body["total"]


def test_api_sort_and_min_confidence(stored_story):
    slug = stored_story["a"]["slug"]
    r = client.get(f"/v1/companies/{slug}/news?limit=50&sort=importance")
    assert r.status_code == 200
    imps = [i["importance"] for i in r.json()["items"] if i["importance"] is not None]
    assert imps == sorted(imps, reverse=True)
    assert client.get(f"/v1/companies/{slug}/news?sort=loudness").status_code == 422
    n_all = client.get(f"/v1/news?q={stored_story['tag']}").json()["total"]
    n_conf = client.get(f"/v1/news?q={stored_story['tag']}&min_confidence=0.8").json()["total"]
    assert n_all == 4 and n_conf == 3


def test_story_detail(stored_story):
    items = client.get(f"/v1/news?q={stored_story['tag']}&limit=10").json()["items"]
    sid = next(i["story_id"] for i in items if "Siemens" in i["title"])
    r = client.get(f"/v1/news/stories/{sid}")
    assert r.status_code == 200
    assert r.json()["story"]["item_count"] == 3 and len(r.json()["items"]) == 3
    assert client.get(f"/v1/news/stories/{uuid.uuid4()}").status_code == 404
    assert client.get("/v1/news/stories/not-a-uuid").status_code == 404


def test_api_labels_in_german(stored_story):
    items = client.get(f"/v1/news?q={stored_story['tag']}", headers={"Accept-Language": "de"}).json()["items"]
    office = next(i for i in items if "Lisbon" in i["title"])
    assert office["tier_label"] == "Emittent / amtlich"
