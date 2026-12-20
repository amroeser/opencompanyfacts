"""Batch routes: resolve many identifiers at once, and search one query across many filings.

  POST /v1/companies/resolve   1-500 rows of LEI / ISIN / ticker / CIK / FIGI / name -> company (or candidates)
  POST /v1/search/batch        one query across up to 50 filings, best passages per filing (citations as in /v1/search)

Both are set-based (a fixed number of SQL statements per request, not one per row).
"""
from __future__ import annotations

import re
import uuid
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import connect

router = APIRouter()

IdType = Literal["auto", "lei", "isin", "ticker", "cik", "figi", "name"]
LEI_RE = re.compile(r"^[A-Z0-9]{18}[0-9]{2}$")
ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
FIGI_RE = re.compile(r"^BBG[A-Z0-9]{9}$")
CIK_RE = re.compile(r"^[0-9]{1,10}$")
TICKER_RE = re.compile(r"^[A-Z0-9][A-Z0-9.\-]{0,9}$")
NAME_MIN_SIMILARITY = 0.45


class ResolveItem(BaseModel):
    value: str = Field(min_length=1, max_length=200)
    id_type: IdType = "auto"
    mic: str | None = Field(None, max_length=4, description="optional exchange MIC to narrow a ticker")


class ResolveRequest(BaseModel):
    items: list[ResolveItem] = Field(min_length=1, max_length=500)


class CompanyRef(BaseModel):
    id: str
    slug: str
    name: str
    country_code: str | None
    lei: str | None
    cik: str | None


class ResolveResult(BaseModel):
    index: int
    input: str
    id_type: str
    status: Literal["matched", "ambiguous", "not_found", "invalid"]
    method: str | None = None
    score: float | None = None
    company: CompanyRef | None = None
    candidates: list[CompanyRef] = Field(default_factory=list)


class ResolveResponse(BaseModel):
    matched: int
    ambiguous: int
    not_found: int
    invalid: int
    results: list[ResolveResult]


def detect(value: str) -> str:
    v = value.strip().upper()
    if LEI_RE.match(v):
        return "lei"
    if FIGI_RE.match(v):  # before ISIN: "BBG..." also fits the ISIN pattern
        return "figi"
    if ISIN_RE.match(v):
        return "isin"
    if CIK_RE.match(v):
        return "cik"
    if TICKER_RE.match(v) and len(v) <= 6 and value.strip() == v:
        return "ticker"
    return "name"


def normalise(id_type: str, value: str) -> str | None:
    v = value.strip()
    if id_type == "name":
        return v if len(v) >= 2 else None
    v = v.upper()
    if id_type == "cik":
        return v.zfill(10) if CIK_RE.match(v) else None
    pattern = {"lei": LEI_RE, "isin": ISIN_RE, "figi": FIGI_RE, "ticker": TICKER_RE}[id_type]
    return v if pattern.match(v) else None


CREF = "c.id::text as id, c.slug, c.name, c.country_code, c.lei, c.cik"


def _ref(r: dict) -> CompanyRef:
    return CompanyRef(id=r["id"], slug=r["slug"], name=r["name"], country_code=r["country_code"], lei=r["lei"], cik=r["cik"])


@router.post("/v1/companies/resolve", response_model=ResolveResponse, tags=["companies"])
def resolve_companies(body: ResolveRequest) -> ResolveResponse:
    """Map 1-500 identifiers to companies.

    `id_type` auto detects LEI, ISIN, FIGI, CIK (digits), ticker (short upper-case) and otherwise treats the value
    as a name. Tickers can be shared by several companies: those rows come back as `ambiguous` with candidates
    (pass `mic` to narrow). Names match exactly (case-insensitive) first, then by trigram similarity (`score`).
    """
    rows: list[tuple[int, str, str, str | None, str | None]] = []  # index, input, type, normalised, mic
    for i, it in enumerate(body.items):
        t = detect(it.value) if it.id_type == "auto" else it.id_type
        rows.append((i, it.value, t, normalise(t, it.value), (it.mic or "").upper() or None))
    found: dict[int, list[dict]] = {}
    method: dict[int, str] = {}
    score: dict[int, float] = {}

    def ids_of(t: str) -> list[tuple[int, str, str | None]]:
        return [(i, n, m) for i, _, tt, n, m in rows if tt == t and n]

    with connect() as conn:
        live = "c.merged_into_id is null"
        for col in ("lei", "cik"):
            want = ids_of(col)
            if want:
                hits = conn.execute(f"select {CREF}, c.{col} as k from companies c where {live} and c.{col} = any(%s)",
                                    ([n for _, n, _ in want],)).fetchall()
                by = {}
                for h in hits:
                    by.setdefault(h["k"], []).append(h)
                for i, n, _ in want:
                    if n in by:
                        found[i], method[i] = by[n], col
        for scheme in ("isin", "figi", "ticker"):
            want = ids_of(scheme)
            if not want:
                continue
            schemes = ["figi", "composite_figi"] if scheme == "figi" else [scheme]
            hits = conn.execute(
                f"""select distinct {CREF}, i.value as k, coalesce(i.mic, '') as mic from company_identifiers i
                    join companies c on c.id = i.company_id where {live} and i.scheme = any(%s) and i.value = any(%s)""",
                (schemes, [n for _, n, _ in want])).fetchall()
            for i, n, mic in want:
                cands = [h for h in hits if h["k"] == n and (not mic or h["mic"].strip() == mic)]
                uniq = list({h["id"]: h for h in cands}.values())
                if uniq:
                    found[i], method[i] = uniq, scheme
        # names: exact first, then the best trigram matches, one statement for all names
        want = ids_of("name")
        if want:
            hits = conn.execute(
                f"""select q.ord, x.* from unnest(%s::text[]) with ordinality as q(name, ord)
                    cross join lateral (
                      select {CREF}, similarity(c.name, q.name) as sim, lower(c.name) = lower(q.name) as exact
                      from companies c where {live} and (lower(c.name) = lower(q.name) or c.name %% q.name)
                      order by lower(c.name) = lower(q.name) desc, similarity(c.name, q.name) desc,
                               (select count(*) from filings f where f.company_id = c.id) desc
                      limit 3) x""",
                ([n for _, n, _ in want],)).fetchall()
            by_ord: dict[int, list[dict]] = {}
            for h in hits:
                by_ord.setdefault(h["ord"], []).append(h)
            for k, (i, _, _) in enumerate(want, start=1):
                cands = by_ord.get(k, [])
                exact = [h for h in cands if h["exact"]]
                if exact:
                    found[i], method[i], score[i] = exact, "name_exact", 1.0
                elif cands and cands[0]["sim"] >= NAME_MIN_SIMILARITY:
                    best = cands[0]
                    # a clear winner is a match; close runners-up make it ambiguous
                    close = [h for h in cands if best["sim"] - h["sim"] < 0.05]
                    found[i], method[i], score[i] = close, "name_similarity", round(float(best["sim"]), 3)

    results: list[ResolveResult] = []
    for i, raw, t, n, _ in rows:
        if n is None:
            results.append(ResolveResult(index=i, input=raw, id_type=t, status="invalid"))
            continue
        cands = found.get(i, [])
        if not cands:
            results.append(ResolveResult(index=i, input=raw, id_type=t, status="not_found"))
        elif len(cands) == 1:
            results.append(ResolveResult(index=i, input=raw, id_type=t, status="matched", method=method[i], score=score.get(i),
                                         company=_ref(cands[0])))
        else:
            results.append(ResolveResult(index=i, input=raw, id_type=t, status="ambiguous", method=method[i], score=score.get(i),
                                         candidates=[_ref(c) for c in cands[:10]]))
    count = {s: sum(r.status == s for r in results) for s in ("matched", "ambiguous", "not_found", "invalid")}
    return ResolveResponse(**count, results=results)


# ───────────────────────── batch search ─────────────────────────

class BatchSearchRequest(BaseModel):
    q: str = Field(min_length=2, max_length=200)
    filing_ids: list[str] = Field(min_length=1, max_length=50)
    mode: Literal["hybrid", "text", "vector"] = "hybrid"
    k_per_filing: int = Field(3, ge=1, le=10)


class BatchPassage(BaseModel):
    chunk_id: str
    char_start: int
    page_from: int | None
    page_to: int | None
    section_path: list[str]
    snippet: str
    score: float


class BatchFilingResult(BaseModel):
    filing_id: str
    filing_title: str | None
    company_name: str | None
    company_slug: str | None
    found: bool
    has_text: bool
    passages: list[BatchPassage]


class BatchSearchResponse(BaseModel):
    q: str
    mode: str
    filings: list[BatchFilingResult]


RRF_K = 60
PER_FILING_CANDIDATES = 30


@router.post("/v1/search/batch", response_model=BatchSearchResponse, tags=["search"])
def batch_search(body: BatchSearchRequest) -> BatchSearchResponse:
    """Run one query against up to 50 filings and return the best passages of each filing.

    Useful for comparing how several companies (or years) talk about the same topic. Ranking per filing is the
    same as /v1/search: full text, vectors, or both fused by reciprocal rank (k=60). Unknown ids come back with
    `found: false`; filings without a text version with `has_text: false`.
    """
    ids: list[str] = []
    for v in body.filing_ids:
        try:
            ids.append(str(uuid.UUID(v)))
        except ValueError as exc:
            raise HTTPException(422, f"Not a filing id: {v[:40]}") from exc
    ids = list(dict.fromkeys(ids))
    from app import fts
    from app.routers.search import _embeddings_ready, text_match

    p = {"q": body.q, "ids": ids, "n": PER_FILING_CANDIDATES}
    with connect() as conn:
        meta = {r["id"]: r for r in conn.execute(
            """select f.id::text, f.title, c.name as company_name, c.slug as company_slug,
                      exists (select 1 from filing_chunks ch where ch.filing_id = f.id) as has_text
               from filings f join companies c on c.id = f.company_id where f.id = any(%s::uuid[])""", (ids,)).fetchall()}
        mode = body.mode if body.mode == "text" or _embeddings_ready(conn) else "text"
        ranks: dict[str, dict[str, list[int]]] = {}  # chunk -> {filing, ranks}
        owner: dict[str, str] = {}
        if mode in ("hybrid", "text"):
            join, simple = fts.simple_sql(conn)  # stored vectors once ready, else the expression
            for r in conn.execute(
                f"""select id, filing_id, rk from (
                      select ch.id::text, ch.filing_id::text,
                             row_number() over (partition by ch.filing_id order by
                               greatest(ts_rank_cd(ch.tsv, websearch_to_tsquery('english', %(q)s)),
                                        coalesce(ts_rank_cd({simple}, websearch_to_tsquery('simple', %(q)s)), 0)) desc, ch.id) as rk
                      from filing_chunks ch {join} where ch.filing_id = any(%(ids)s::uuid[]) and {text_match(simple)}) x
                    where rk <= %(n)s""", p).fetchall():
                ranks.setdefault(r["id"], {}).setdefault("t", []).append(r["rk"])
                owner[r["id"]] = r["filing_id"]
        if mode in ("hybrid", "vector"):
            from app.embed import MODEL, embed_query, to_pgvector

            for r in conn.execute(
                """select id, filing_id, rk from (
                      select ch.id::text, ch.filing_id::text,
                             row_number() over (partition by ch.filing_id order by ch.embedding <=> %(qv)s::vector) as rk
                      from filing_chunks ch where ch.filing_id = any(%(ids)s::uuid[])
                        and ch.embedding is not null and ch.embedding_model = %(model)s) x
                    where rk <= %(n)s""", {**p, "qv": to_pgvector(embed_query(body.q)), "model": MODEL}).fetchall():
                ranks.setdefault(r["id"], {}).setdefault("v", []).append(r["rk"])
                owner[r["id"]] = r["filing_id"]
        score = {cid: sum(1.0 / (RRF_K + rk[0]) for rk in d.values()) for cid, d in ranks.items()}
        best: dict[str, list[str]] = {}
        for cid in sorted(score, key=lambda c: score[c], reverse=True):
            lst = best.setdefault(owner[cid], [])
            if len(lst) < body.k_per_filing:
                lst.append(cid)
        chosen = [c for lst in best.values() for c in lst]
        rows = {r["id"]: r for r in conn.execute(
            r"""select ch.id::text, ch.char_start, ch.page_from, ch.page_to, coalesce(ch.section_path, '{}') as section_path,
                      case when ch.tsv @@ websearch_to_tsquery('english', %(q)s)
                           then ts_headline('english', ch.content, websearch_to_tsquery('english', %(q)s),
                                            'StartSel=<<,StopSel=>>,MaxWords=40,MinWords=15,MaxFragments=1')
                           else left(ch.content, 320) end as snippet
               from filing_chunks ch where ch.id = any(%(ids)s::uuid[])""", {"q": body.q, "ids": chosen}).fetchall()} if chosen else {}
    out = []
    for fid in ids:
        m = meta.get(fid)
        passages = [BatchPassage(chunk_id=c, char_start=rows[c]["char_start"], page_from=rows[c]["page_from"], page_to=rows[c]["page_to"],
                                 section_path=rows[c]["section_path"],
                                 snippet=re.sub(r"\s+", " ", re.sub(r"<!-- page \d+ -->", " ", rows[c]["snippet"])).strip(),
                                 score=round(score[c], 6))
                    for c in best.get(fid, [])]
        out.append(BatchFilingResult(filing_id=fid, filing_title=m["title"] if m else None, company_name=m["company_name"] if m else None,
                                     company_slug=m["company_slug"] if m else None, found=bool(m), has_text=bool(m and m["has_text"]),
                                     passages=passages))
    return BatchSearchResponse(q=body.q, mode=mode, filings=out)
