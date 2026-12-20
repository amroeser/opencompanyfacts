"""Relevance floor of /v1/search for passages found only by meaning (app/routers/search.py), in-process."""
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from app.routers import search as S

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def _embeddings():
    with connect() as conn:
        if not S._embeddings_ready(conn):
            pytest.skip("no passage embeddings stored")


def hits(q: str, mode: str = "hybrid", k: int = 20) -> list[dict]:
    r = client.get("/v1/search", params={"q": q, "mode": mode, "k": k})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("q", ["kjhgf lkjh", "qwertyuiop", "blorptastic frumble"])
@pytest.mark.parametrize("mode", ["hybrid", "vector"])
def test_random_letters_find_nothing(q, mode):
    """Nearest neighbours exist for any string; a query whose words occur in no filing returns the empty state."""
    assert hits(q, mode) == []


def test_a_question_without_a_full_word_match_still_finds_passages_by_meaning():
    h = hits("how much did the company spend buying back its own shares")
    assert h and all(x["text_rank"] is None for x in h)


def test_meaning_only_hits_are_at_least_as_close_as_the_closest_word_match():
    from app.embed import MODEL, embed_query, to_pgvector

    q = "share repurchase program"
    h = hits(q, k=50)
    assert any(x["text_rank"] for x in h)
    only_meaning = [x["chunk_id"] for x in h if x["text_rank"] is None]
    if not only_meaning:
        return
    p = {"q": q, "cid": None, "type": None, "countries": None, "from": None, "to": None, "n": S.CANDIDATES}
    with connect() as conn:
        qv = to_pgvector(embed_query(q))
        floor = S._lexical_floor(conn, qv, S._text_candidates(conn, p))
        sims = conn.execute("select 1 - (embedding <=> %s::vector) as s from filing_chunks where id = any(%s::uuid[]) and embedding_model = %s",
                            (qv, only_meaning, MODEL)).fetchall()
    assert floor is not None and min(r["s"] for r in sims) >= floor - 1e-6


def test_any_word_known():
    with connect() as conn:
        assert S._any_word_known(conn, "revenue kjhgf")
        assert not S._any_word_known(conn, "kjhgf lkjh")
