"""Regulation radar routes. Metadata of regulatory publications; every item links to its primary source."""
from datetime import date

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.db import connect
from app.main import _company_id
from app.regulation.applicability import applicable, profile
from app.regulation.topics import BY_KEY as TOPICS_BY_KEY

router = APIRouter(tags=["regulation"])


class RegTopicRef(BaseModel):
    key: str
    name: str
    score: float


class RegItem(BaseModel):
    id: str
    title: str
    url: str
    published_at: str
    source_key: str
    source_name: str
    authority: str
    jurisdiction: str
    language: str | None
    teaser: str | None
    doc_ref: str | None
    doc_type: str | None
    topics: list[RegTopicRef]


class RegList(BaseModel):
    total: int
    items: list[RegItem]


class RegTopic(BaseModel):
    key: str
    name: str
    description: str
    count: int


class RegSource(BaseModel):
    key: str
    name: str
    authority: str
    jurisdiction: str
    access_method: str
    url: str | None
    status: str
    status_detail: str | None
    terms_note: str | None
    last_fetched_at: str | None
    items: int


class Applicable(BaseModel):
    topic: str
    name: str
    jurisdictions: list[str]
    reasons: list[str]


class CompanyRegulation(BaseModel):
    company_id: str
    profile: dict
    applicable: list[Applicable]
    items: list[RegItem]
    note: str


ITEM_SQL = """
select i.id::text, i.title, i.url, to_char(i.published_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"') as published_at,
       i.source_key, s.name as source_name, s.authority, i.jurisdiction, i.language, i.teaser, i.doc_ref, i.doc_type,
       coalesce((select json_agg(json_build_object('key', t.key, 'name', t.name, 'score', it.score) order by it.score desc)
                 from reg_item_topics it join reg_topics t on t.key = it.topic_key where it.item_id = i.id), '[]') as topics
from reg_items i join reg_sources s on s.key = i.source_key
"""


def _where(topic, source, jurisdiction, from_, to, q) -> tuple[str, dict]:
    w = """ where i.hidden_reason is null and (%(topics)s::text[] is null or exists (select 1 from reg_item_topics x where x.item_id = i.id and x.topic_key = any(%(topics)s::text[])))
              and (%(sources)s::text[] is null or i.source_key = any(%(sources)s::text[]))
              and (%(juris)s::text[] is null or i.jurisdiction = any(%(juris)s::text[]))
              and (%(from)s::date is null or i.published_at >= %(from)s::date)
              and (%(to)s::date is null or i.published_at < %(to)s::date + 1)
              and (%(q)s::text is null or i.title ilike '%%' || %(q)s || '%%' or i.teaser ilike '%%' || %(q)s || '%%' or i.doc_ref ilike %(q)s) """

    def lst(v):
        return [x.strip() for x in v.split(",") if x.strip()] if v else None
    return w, {"topics": lst(topic), "sources": lst(source), "juris": [j.upper() for j in lst(jurisdiction)] if jurisdiction else None,
               "from": from_, "to": to, "q": q.strip() if q and q.strip() else None}


@router.get("/v1/regulation", response_model=RegList)
def regulation(topic: str | None = Query(None, description="topic key(s), comma-separated"),
               source: str | None = Query(None, description="source key(s), comma-separated"),
               jurisdiction: str | None = Query(None, description="INT, EU, DE, US (comma-separated)"),
               from_: date | None = Query(None, alias="from"), to: date | None = None,
               q: str | None = Query(None, max_length=200),
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0, le=20_000)):
    """Regulatory publications, newest first, from primary sources (metadata only; follow `url` for the document)."""
    where, params = _where(topic, source, jurisdiction, from_, to, q)
    with connect() as conn:
        total = conn.execute("select count(*) as n from reg_items i" + where, params).fetchone()["n"]
        rows = conn.execute(ITEM_SQL + where + " order by i.published_at desc, i.id limit %(limit)s offset %(offset)s",
                            {**params, "limit": limit, "offset": offset}).fetchall()
    return RegList(total=total, items=[RegItem(**r) for r in rows])


@router.get("/v1/regulation/topics", response_model=list[RegTopic])
def regulation_topics():
    with connect() as conn:
        rows = conn.execute(
            """select t.key, t.name, t.description,
                      (select count(*) from reg_item_topics it join reg_items i on i.id = it.item_id
                        where it.topic_key = t.key and i.hidden_reason is null and i.published_at > now() - interval '12 months')::int as count
               from reg_topics t order by t.sort_order""").fetchall()
    return [RegTopic(**r) for r in rows]


@router.get("/v1/regulation/sources", response_model=list[RegSource])
def regulation_sources():
    """All monitored sources with their status, including the ones we cannot read (and why)."""
    with connect() as conn:
        rows = conn.execute(
            """select s.key, s.name, s.authority, s.jurisdiction, s.access_method, s.url, s.status, s.status_detail, s.terms_note,
                      to_char(s.last_fetched_at at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"') as last_fetched_at,
                      (select count(*) from reg_items i where i.source_key = s.key and i.hidden_reason is null)::int as items
               from reg_sources s order by s.jurisdiction, s.name""").fetchall()
    return [RegSource(**r) for r in rows]


@router.get("/v1/companies/{key}/regulation", response_model=CompanyRegulation)
def company_regulation(key: str, limit: int = Query(30, ge=1, le=100)):
    """Topics that apply to the company (with reasons) and the latest publications on those topics."""
    with connect() as conn:
        cid = _company_id(conn, key)
        p = profile(conn, cid)
        app_topics = applicable(p)
        pairs = [(a["topic"], j) for a in app_topics for j in a["jurisdictions"]]
        rows = []
        if pairs:
            rows = conn.execute(
                ITEM_SQL + """ where exists (select 1 from reg_item_topics x where x.item_id = i.id
                                  and (x.topic_key, i.jurisdiction) in (select * from unnest(%s::text[], %s::text[])))
                              order by i.published_at desc limit %s""",
                ([t for t, _ in pairs], [j for _, j in pairs], limit)).fetchall()
    return CompanyRegulation(
        company_id=cid, profile=p,
        applicable=[Applicable(topic=a["topic"], name=TOPICS_BY_KEY[a["topic"]].name, jurisdictions=a["jurisdictions"], reasons=a["reasons"]) for a in app_topics],
        items=[RegItem(**r) for r in rows],
        note="Applicability is a rule-based indication from the data we hold (country, listing, SEC registration, statement type); it is not legal advice.")
