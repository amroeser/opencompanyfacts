"""Search routes (hybrid search)

GET /v1/search      hybrid (FTS + vectors, reciprocal rank fusion), text or vector mode, with filters
GET /v1/chunks/{id} one chunk with its neighbours (for citations / "open passage")
"""
import re

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app import fts
from app.db import connect
from app.i18n import tl
from app.main import SearchHit, _uuid_or_none

router = APIRouter(tags=["search"])

RRF_K = 60  # standard reciprocal-rank-fusion constant
CANDIDATES = 60  # per retriever


class SearchHitV3(SearchHit):
    """Backwards compatible: every v2 field stays; v3 adds score, mode and filing metadata."""

    score: float = 0.0
    mode: str = "text"
    filing_type: str | None = None
    released_at: str | None = None
    fiscal_year: int | None = None
    text_rank: int | None = None
    vector_rank: int | None = None


class ChunkOut(BaseModel):
    id: str
    filing_id: str
    ordinal: int
    char_start: int
    char_end: int
    page_from: int | None
    page_to: int | None
    section_path: list[str]
    content: str


class ChunkContext(BaseModel):
    chunk: ChunkOut
    previous: list[ChunkOut]
    next: list[ChunkOut]


FILTER_SQL = """
      and (%(cid)s::uuid is null or ch.company_id = %(cid)s::uuid)
      and (%(type)s::text is null or t.code = %(type)s)
      and (%(countries)s::text[] is null or c.country_code = any(%(countries)s::text[]))
      and (%(from)s::date is null or f.released_at >= %(from)s::date)
      and (%(to)s::date is null or f.released_at < %(to)s::date + 1)
"""
JOINS = """
    from filing_chunks ch
    join filings f on f.id = ch.filing_id
    join companies c on c.id = ch.company_id
    left join filing_types t on t.id = f.filing_type_id
"""
# English-stemmed tsv OR exact-word 'simple' match (German/French terms); expression form, used until the stored
# vectors of app.fts are ready (and by callers that add fts.simple_sql's join themselves)
TEXT_MATCH = """(ch.tsv @@ websearch_to_tsquery('english', %(q)s)
                 or to_tsvector('simple', ch.content) @@ websearch_to_tsquery('simple', %(q)s))"""


def text_match(simple: str) -> str:
    """TEXT_MATCH with the given 'simple' tsvector expression (app.fts.simple_sql)."""
    return f"""(ch.tsv @@ websearch_to_tsquery('english', %(q)s) or {simple} @@ websearch_to_tsquery('simple', %(q)s))"""


def _embeddings_ready(conn) -> bool:
    from app.embed import MODEL

    r = conn.execute(
        "select exists (select 1 from filing_chunks where embedding is not null and embedding_model = %s) as ok", (MODEL,)
    ).fetchone()
    return bool(r["ok"])


def _text_candidates(conn, p) -> list[str]:
    if fts.ready(conn):
        # each retriever ranks its own matches from a stored vector (GIN), then the union keeps the better rank per
        # chunk: the same order as greatest(rank_english, rank_simple) over the OR match, without a vector per hit
        rows = conn.execute(
            f"""with e as (select ch.id, ts_rank_cd(ch.tsv, websearch_to_tsquery('english', %(q)s)) as r from filing_chunks ch
                           where ch.tsv @@ websearch_to_tsquery('english', %(q)s)),
                     s as (select x.chunk_id as id, ts_rank_cd(x.tsv, websearch_to_tsquery('simple', %(q)s)) as r
                           from filing_chunk_fts x where x.tsv @@ websearch_to_tsquery('simple', %(q)s)),
                     m as (select id, max(r) as r from (select * from e union all select * from s) u group by id)
                select ch.id::text as id from m join filing_chunks ch on ch.id = m.id
                join filings f on f.id = ch.filing_id
                join companies c on c.id = ch.company_id
                left join filing_types t on t.id = f.filing_type_id
                where true {FILTER_SQL}
                order by m.r desc, ch.id
                limit %(n)s""",
            p,
        ).fetchall()
        return [r["id"] for r in rows]
    rows = conn.execute(
        f"""select ch.id::text as id {JOINS}
            where {TEXT_MATCH} {FILTER_SQL}
            order by greatest(ts_rank_cd(ch.tsv, websearch_to_tsquery('english', %(q)s)),
                              ts_rank_cd(to_tsvector('simple', ch.content), websearch_to_tsquery('simple', %(q)s))) desc, ch.id
            limit %(n)s""",
        p,
    ).fetchall()
    return [r["id"] for r in rows]


def _vector_candidates(conn, p) -> list[tuple[str, float]]:
    """The nearest passages by meaning, with their cosine similarity to the query (p["qv"])."""
    from app.embed import MODEL

    p = {**p, "model": MODEL}
    # ef_search above the candidate count so filtered HNSW scans still return enough rows
    conn.execute("set local hnsw.ef_search = 200")
    rows = conn.execute(
        f"""select ch.id::text as id, 1 - (ch.embedding <=> %(qv)s::vector) as sim {JOINS}
            where ch.embedding is not null and ch.embedding_model = %(model)s {FILTER_SQL}
            order by ch.embedding <=> %(qv)s::vector
            limit %(n)s""",
        p,
    ).fetchall()
    return [(r["id"], r["sim"]) for r in rows]


def _any_word_known(conn, q: str) -> bool:
    """Does any word of the query occur anywhere in the filing text (English stems or exact words)?

    A nearest-neighbour search always returns neighbours, even for a string of random letters, and its similarities
    do not tell such a string apart from a real question (measured: "kjhgf lkjh" reaches 0.71 at rank 1, a real
    question in Spanish 0.61). What tells them apart is the words: a query none of whose words appear in any passage
    has nothing for a meaning match to stand on."""
    tables = [("english", "filing_chunks")] + ([("simple", "filing_chunk_fts")] if fts.ready(conn) else [])
    # an existence probe on the GIN index: the planner would scan the table for EXISTS (it expects an early match),
    # which takes seconds exactly when no word matches
    conn.execute("set local enable_seqscan = off")
    try:
        for cfg, table in tables:
            any_of = conn.execute("select replace(websearch_to_tsquery(%s::regconfig, %s)::text, '&', '|') as t", (cfg, q)).fetchone()["t"]
            if any_of and conn.execute(f"select exists (select 1 from {table} where tsv @@ %s::tsquery) as ok", (any_of,)).fetchone()["ok"]:
                return True
        return False
    finally:
        conn.execute("set local enable_seqscan = on")


def _lexical_floor(conn, qv: str, text_ids: list[str]) -> float | None:
    """The similarity of the closest passage that contains the query's words. A passage found only by meaning is kept
    when it is at least that close: a meaning match weaker than every word match adds noise, not recall."""
    from app.embed import MODEL

    if not text_ids:
        return None
    r = conn.execute("""select max(1 - (embedding <=> %s::vector)) as s from filing_chunks
                        where id = any(%s::uuid[]) and embedding is not null and embedding_model = %s""", (qv, text_ids, MODEL)).fetchone()
    return r["s"]


@router.get("/v1/search", response_model=list[SearchHitV3])
def search(
    q: str = Query(min_length=2, max_length=200),
    mode: str = Query("hybrid", pattern="^(hybrid|text|vector)$"),
    company: str | None = None,
    type: str | None = Query(None, max_length=20),
    country: list[str] | None = Query(None),
    from_: str | None = Query(None, alias="from"),
    to: str | None = None,
    k: int = Query(10, ge=1, le=50),
):
    """Passage search over filing text.

    - `hybrid` (default): full-text (English stemming + exact words) and multilingual vectors, fused by
      reciprocal rank (RRF, k=60). Falls back to `text` while no embeddings exist.
    - `text`: full-text only. `vector`: semantic only (finds paraphrases and other languages).
    A passage found only by meaning must be at least as close to the query as the closest passage with the query's
    words (hybrid), and none is returned when no word of the query occurs in any filing (random letters).
    Filters: company (UUID), type (code, e.g. AR), country (ISO-2, repeat or comma list), from/to (release date).
    """
    countries = [c.strip().upper() for v in (country or []) for c in v.split(",") if c.strip()] or None
    p = {"q": q, "cid": _uuid_or_none(company) if company else None, "type": type, "countries": countries,
         "from": from_, "to": to, "n": CANDIDATES}
    with connect() as conn:
        effective = mode
        if mode != "text" and not _embeddings_ready(conn):
            effective = "text"
        text_ids = _text_candidates(conn, p) if effective in ("hybrid", "text") else []
        vec_ids: list[str] = []
        if effective in ("hybrid", "vector") and (text_ids or _any_word_known(conn, q)):
            from app.embed import embed_query, to_pgvector

            p["qv"] = to_pgvector(embed_query(q))
            vec = _vector_candidates(conn, p)
            # relevance floor for meaning-only hits, from this query's own word matches (none without word matches)
            floor = _lexical_floor(conn, p["qv"], text_ids) if effective == "hybrid" else None
            text_set = set(text_ids)
            vec_ids = [cid for cid, sim in vec if floor is None or cid in text_set or sim >= floor]

        scores: dict[str, float] = {}
        t_rank = {cid: i + 1 for i, cid in enumerate(text_ids)}
        v_rank = {cid: i + 1 for i, cid in enumerate(vec_ids)}
        for cid in set(text_ids) | set(vec_ids):
            s = 0.0
            if cid in t_rank:
                s += 1.0 / (RRF_K + t_rank[cid])
            if cid in v_rank:
                s += 1.0 / (RRF_K + v_rank[cid])
            scores[cid] = s
        top = sorted(scores, key=lambda c: scores[c], reverse=True)[:k]
        if not top:
            return []
        rows = conn.execute(
            """select ch.id::text as chunk_id, ch.filing_id::text, f.title as filing_title, c.name as company_name,
                      c.slug as company_slug, coalesce(ch.section_path, '{}') as section_path, ch.char_start,
                      ch.page_from, ch.page_to, t.code as filing_type, f.fiscal_year,
                      to_char(f.released_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"') as released_at,
                      case when ch.tsv @@ websearch_to_tsquery('english', %(q)s)
                           then ts_headline('english', ch.content, websearch_to_tsquery('english', %(q)s),
                                            'StartSel=<<,StopSel=>>,MaxWords=40,MinWords=15,MaxFragments=1')
                           when to_tsvector('simple', ch.content) @@ websearch_to_tsquery('simple', %(q)s)
                           then ts_headline('simple', ch.content, websearch_to_tsquery('simple', %(q)s),
                                            'StartSel=<<,StopSel=>>,MaxWords=40,MinWords=15,MaxFragments=1')
                           else left(regexp_replace(ch.content, '<!-- page \\d+ -->', ' ', 'g'), 320) end as snippet
               from filing_chunks ch join filings f on f.id = ch.filing_id join companies c on c.id = ch.company_id
               left join filing_types t on t.id = f.filing_type_id
               where ch.id = any(%(ids)s::uuid[])""",
            {"q": q, "ids": top},
        ).fetchall()
    by_id = {r["chunk_id"]: r for r in rows}
    out = []
    for cid in top:
        r = by_id[cid]
        snippet = re.sub(r"<!-- page \d+ -->", " ", r["snippet"])
        snippet = re.sub(r"\s+", " ", snippet).strip()
        if "<<" not in snippet:  # vector-only hit: no highlighted term, show the passage start
            snippet = snippet + " …"
        out.append(SearchHitV3(
            chunk_id=cid, filing_id=r["filing_id"], filing_title=r["filing_title"], company_name=r["company_name"],
            company_slug=r["company_slug"], section_path=r["section_path"], char_start=r["char_start"],
            page_from=r["page_from"], page_to=r["page_to"], snippet=snippet, rank=scores[cid], score=scores[cid],
            mode=effective, filing_type=r["filing_type"], released_at=r["released_at"], fiscal_year=r["fiscal_year"],
            text_rank=t_rank.get(cid), vector_rank=v_rank.get(cid),
        ))
    return out


def _chunk_row(r) -> ChunkOut:
    return ChunkOut(id=r["id"], filing_id=r["filing_id"], ordinal=r["ordinal"], char_start=r["char_start"],
                    char_end=r["char_end"], page_from=r["page_from"], page_to=r["page_to"],
                    section_path=list(r["section_path"] or []), content=r["content"])


@router.get("/v1/chunks/{chunk_id}", response_model=ChunkContext)
def chunk(chunk_id: str, context: int = Query(1, ge=0, le=3)):
    """One passage plus `context` neighbouring passages on each side (same converted text version)."""
    cid = _uuid_or_none(chunk_id)
    if not cid:
        raise HTTPException(404, tl("Passage not found", "Textstelle nicht gefunden"))
    cols = "id::text, filing_id::text, ordinal, char_start, char_end, page_from, page_to, section_path, content"
    with connect() as conn:
        c = conn.execute(f"select {cols}, filing_text_id from filing_chunks where id = %s", (cid,)).fetchone()
        if not c:
            raise HTTPException(404, tl("Passage not found", "Textstelle nicht gefunden"))
        around = conn.execute(
            f"""select {cols} from filing_chunks where filing_text_id = %s
                and ordinal between %s and %s and ordinal <> %s order by ordinal""",
            (c["filing_text_id"], c["ordinal"] - context, c["ordinal"] + context, c["ordinal"]),
        ).fetchall()
    return ChunkContext(chunk=_chunk_row(c), previous=[_chunk_row(r) for r in around if r["ordinal"] < c["ordinal"]],
                        next=[_chunk_row(r) for r in around if r["ordinal"] > c["ordinal"]])
