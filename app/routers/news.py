"""News routes. Metadata only: headline, time, source, link; stories, tiers and scores from app/news_cluster.py"""
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from app import news_scoring as sc
from app.db import connect
from app.i18n import pick, tl
from app.main import _company_id, _uuid_or_none

router = APIRouter(tags=["news"])

ATTRIBUTION = ("News metadata via the GDELT Project (https://www.gdeltproject.org/) and issuers' own press feeds.",
               "Nachrichten-Metadaten über das GDELT Project (https://www.gdeltproject.org/) und die Presse-Feeds der Emittenten.")
MORE_MAX = 5  # other sources listed per story in group=story
WINDOW_DAYS = 30         # /v1/news without a company: from defaults to this many days back
WINDOW_MAX_DAYS = 366    # and may reach back at most this far (a company's own list has no limit)


class StorySource(BaseModel):
    id: str
    company_slug: str
    company_name: str
    source_key: str
    source_name: str
    title: str
    url: str
    published_at: str
    language: str | None
    tier: int | None


class StoryInfo(BaseModel):
    id: str
    title: str
    first_seen: str
    last_seen: str
    item_count: int                 # articles in the story (all companies)
    publisher_count: int            # independent publishers (families; syndicated copies once)
    company_count: int
    in_list: int                    # articles of the story that this list's filters let through
    phase: str                      # breaking (one burst < 6 h, first seen < 24 h ago), developing, sustained (> 48 h),
                                    # settled (nothing new for 48 h); worked out at the time of the request
    velocity: float | None          # publishers per hour over the story's span
    velocity_level: str             # normal, elevated (>= 3 publishers within an hour), spike (>= 5)
    peak: int
    tier: int | None
    event_type: str | None
    event_label: str | None
    importance: int | None
    credibility: int | None
    more: list[StorySource] = []    # other sources of the story (best tier first), at most MORE_MAX


class NewsItem(BaseModel):
    id: str
    company_id: str
    company_name: str
    company_slug: str
    source_key: str
    source_name: str
    title: str
    url: str
    published_at: str
    language: str | None
    description: str | None
    match_confidence: float
    story_id: str | None = None
    tier: int | None = None             # 1 issuer / ad hoc / official, 2 agency or business press, 3 press, 4 other
    tier_label: str | None = None
    publisher_family: str | None = None
    event_type: str | None = None
    event_label: str | None = None
    importance: int | None = None       # 0-100, how much it matters (severity, tier, confirmation, recency)
    credibility: int | None = None      # 0-100, how far to trust it (tier, confirmation)
    publisher_count: int | None = None  # independent publishers of its story
    story: StoryInfo | None = None      # with group=story


class Activity(BaseModel):
    items_48h: int
    families_48h: int
    baseline_per_48h: float
    ratio: float
    level: str                          # normal, elevated (2x the 30-day rate), spike (3x); needs >= 2 publisher families


class NewsList(BaseModel):
    total: int
    attribution: str
    items: list[NewsItem]
    sort: str = "date"
    group: str | None = None
    activity: Activity | None = None
    window_from: str | None = None      # /v1/news without a company: the first day the list covers


def _imp_now(col: str, at: str) -> str:
    """SQL of app.news_scoring.importance_now: the stored importance with recency mixed in."""
    return (f"round({1 - sc.RECENCY_SHARE:.4f} * {col} + {100 * sc.RECENCY_SHARE:.4f} * "
            f"exp(-greatest(0, extract(epoch from now() - {at})) / 3600 / {sc.RECENCY_HOURS}))::int")


ISO = """to_char({} at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI"Z"')"""
SQL = f"""
select n.id::text, n.company_id::text, c.name as company_name, c.slug as company_slug, n.source_key, n.source_name,
       n.title, n.url, {ISO.format('n.published_at')} as published_at,
       n.language, n.description, n.match_confidence, n.story_id::text as story_id, n.tier, n.publisher_family,
       n.event_type, {_imp_now('n.importance', 'n.published_at')} as importance, n.credibility, s.publisher_count,
       n.importance as importance_base, n.published_at as ts, coalesce(n.story_id, n.id)::text as grp, n.rank_score
from news_items n join companies c on c.id = n.company_id left join news_stories s on s.id = n.story_id
where (%(cid)s::uuid is null or n.company_id = %(cid)s::uuid)
  and (%(from)s::date is null or n.published_at >= %(from)s::date)
  and (%(future)s or n.published_at <= now() + interval '1 hour')
  and (%(lang)s::text is null or lower(n.language) = lower(%(lang)s))
  and (%(q)s::text is null or n.title ilike '%%' || %(q)s || '%%')
  and (%(minc)s::real is null or n.match_confidence >= %(minc)s::real)
"""
# sort=importance: the stored ranking key (app.news_scoring.rank_score, importance minus 5 points per day of age); index
# news_items_rank serves it. The importance shown is the stored one with recency mixed in (_imp_now).
ITEM_ORDER = {"date": "ts desc, id", "importance": "rank_score desc nulls last, ts desc, id"}
# group=story for one company: its own articles are few, grouped in one pass
GROUPED = f"""
with b as ({SQL}),
r as (select b.*, row_number() over (partition by grp order by tier nulls last, importance_base desc nulls last, ts, id) as rn,
             count(*) over (partition by grp) as in_list, max(ts) over (partition by grp) as latest,
             max(rank_score) over (partition by grp) as story_rank
      from b)
select * from r where rn = 1
"""
GROUP_ORDER = {"date": "latest desc, id", "importance": "story_rank desc nulls last, latest desc, id"}
# group=story across companies: one row per story from news_stories (index on last_seen / rank_score) that has an
# article passing the filters, plus the articles not in a story yet; the page's articles are read afterwards
FILTERS = """(%(from)s::date is null or n.published_at >= %(from)s::date)
  and (%(future)s or n.published_at <= now() + interval '1 hour')
  and (%(lang)s::text is null or lower(n.language) = lower(%(lang)s))
  and (%(q)s::text is null or n.title ilike '%%' || %(q)s || '%%')
  and (%(minc)s::real is null or n.match_confidence >= %(minc)s::real)"""
STORY_GROUPS = f"""
select 's' as kind, s.id, s.last_seen as latest, s.rank_score from news_stories s
where s.last_seen >= %(from)s::date
  and exists (select 1 from news_items n where n.story_id = s.id and {FILTERS})
union all
select 'i', n.id, n.published_at, n.rank_score from news_items n
where n.story_id is null and {FILTERS}
"""
STORY_GROUP_ORDER = {"date": "latest desc, id", "importance": "rank_score desc nulls last, latest desc, id"}
REP_ORDER = lambda r: (r["tier"] is None, r["tier"] or 0, -(r["importance_base"] or -1), r["ts"], r["id"])  # noqa: E731
ITEM_FIELDS = set(NewsItem.model_fields)


def _fill(r: dict) -> dict:
    """Tier and event type for an item the clustering job has not reached yet (computed the same way), labels."""
    if r.get("tier") is None:
        r["publisher_family"], r["tier"] = sc.family_and_tier(r)
    if r.get("event_type") is None:
        r["event_type"] = sc.classify(r["title"], r.get("description"))[0]
    r["tier_label"] = pick(sc.TIER_LABELS.get(r["tier"]))
    r["event_label"] = pick(sc.EVENT_LABELS.get(r["event_type"]))
    return {k: v for k, v in r.items() if k in ITEM_FIELDS}


def _stories(conn, rows: list[dict]) -> dict[str, StoryInfo]:
    ids = [r["story_id"] for r in rows if r["story_id"]]
    if not ids:
        return {}
    stories = {s["id"]: s for s in conn.execute(
        f"""select id::text, title, {ISO.format('first_seen')} as first_seen, {ISO.format('last_seen')} as last_seen,
                   item_count, publisher_count, company_count, phase, velocity, velocity_level, peak, tier, event_type,
                   {_imp_now('importance', 'last_seen')} as importance, credibility, first_seen as fs, last_seen as ls
            from news_stories where id = any(%s::uuid[])""", (ids,)).fetchall()}
    now = datetime.now(UTC)
    for s in stories.values():
        s["phase"] = sc.phase(s.pop("fs"), s.pop("ls"), now)
    more: dict[str, list[StorySource]] = {}
    for m in conn.execute(
            f"""select * from (
                  select n.story_id::text as story_id, n.id::text, c.slug as company_slug, c.name as company_name,
                         n.source_key, n.source_name, n.title, n.url, {ISO.format('n.published_at')} as published_at,
                         n.language, n.tier,
                         row_number() over (partition by n.story_id order by n.tier nulls last, n.published_at, n.id) as k
                  from news_items n join companies c on c.id = n.company_id
                  where n.story_id = any(%s::uuid[]) and n.id <> all(%s::uuid[])) x
                where k <= %s order by story_id, k""", (ids, [r["id"] for r in rows], MORE_MAX)).fetchall():
        more.setdefault(m["story_id"], []).append(StorySource(**{k: v for k, v in m.items() if k not in ("story_id", "k")}))
    out = {}
    for r in rows:
        s = stories.get(r["story_id"])
        if s:
            out[r["id"]] = StoryInfo(**s, in_list=r["in_list"], event_label=pick(sc.EVENT_LABELS.get(s["event_type"])),
                                     more=more.get(s["id"], []))
    return out


def _activity(conn, cid: str) -> Activity:
    rows = conn.execute(
        """select id, company_id::text as company_id, source_key, source_name, url, title, published_at, publisher_family
           from news_items where company_id = %s and published_at > now() - interval '33 days'""", (cid,)).fetchall()
    pairs = [(r["published_at"], r["publisher_family"] or sc.family_and_tier(r)[0]) for r in rows]
    return Activity(**sc.company_activity(pairs, datetime.now(UTC)))


def _list(cid: str | None, from_: date | None, lang: str | None, q: str | None, limit: int, offset: int,
          sort: str = "date", group: str | None = None, min_confidence: float | None = None,
          activity: bool = False, include_future: bool = False) -> NewsList:
    params = {"cid": cid, "from": from_, "lang": lang, "q": q, "minc": min_confidence, "limit": limit, "offset": offset,
              "future": include_future}
    with connect() as conn:
        if group == "story" and cid is None:
            return _story_list(conn, params, sort)
        if group == "story":
            total = conn.execute(f"select count(distinct grp) as n from ({SQL}) x", params).fetchone()["n"]
            rows = conn.execute(GROUPED + f" order by {GROUP_ORDER[sort]} limit %(limit)s offset %(offset)s", params).fetchall()
            stories = _stories(conn, rows)
            items = [NewsItem(**_fill(dict(r)), story=stories.get(r["id"])) for r in rows]
        else:
            total = conn.execute(f"select count(*) as n from ({SQL}) x", params).fetchone()["n"]
            rows = conn.execute(f"select * from ({SQL}) x order by {ITEM_ORDER[sort]} limit %(limit)s offset %(offset)s",
                                params).fetchall()
            items = [NewsItem(**_fill(dict(r))) for r in rows]
        act = _activity(conn, cid) if activity and cid else None
    return NewsList(total=total, attribution=pick(ATTRIBUTION), items=items, sort=sort, group=group, activity=act,
                    window_from=from_.isoformat() if cid is None and from_ else None)


def _story_list(conn, params: dict, sort: str) -> NewsList:
    """group=story across companies, from news_stories within the window (see STORY_GROUPS)."""
    total = conn.execute(f"select count(*) as n from ({STORY_GROUPS}) g", params).fetchone()["n"]
    page = conn.execute(f"select * from ({STORY_GROUPS}) g order by {STORY_GROUP_ORDER[sort]} limit %(limit)s offset %(offset)s",
                        params).fetchall()
    sids = [p["id"] for p in page if p["kind"] == "s"]
    iids = [p["id"] for p in page if p["kind"] == "i"]
    members: dict[str, list[dict]] = {}
    if page:
        for r in conn.execute(f"select * from ({SQL}) x where (x.story_id::uuid = any(%(sids)s) or x.id::uuid = any(%(iids)s))",
                              {**params, "sids": sids, "iids": iids}).fetchall():
            members.setdefault(r["grp"], []).append(dict(r))
    rows = []
    for p in page:
        grp = members.get(str(p["id"]))
        if grp:
            rows.append({**min(grp, key=REP_ORDER), "in_list": len(grp)})
    stories = _stories(conn, rows)
    items = [NewsItem(**_fill(dict(r)), story=stories.get(r["id"])) for r in rows]
    return NewsList(total=total, attribution=pick(ATTRIBUTION), items=items, sort=sort, group="story",
                    window_from=params["from"].isoformat() if params["from"] else None)


FUTURE_HELP = ("Also headlines dated more than an hour after now (by default left out: a date in the future is a feed's "
               "time zone or parser error, or an embargoed release)")
Sort = Literal["date", "importance"]
Group = Literal["story"]


@router.get("/v1/companies/{key}/news", response_model=NewsList)
def company_news(key: str, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                 from_: date | None = Query(None, alias="from"), lang: str | None = Query(None, max_length=16),
                 sort: Sort = "date", group: Group | None = None,
                 min_confidence: float | None = Query(None, ge=0, le=1),
                 include_future: bool = Query(False, description=FUTURE_HELP)):
    """News about one company, newest first (sort=importance: most important first; group=story: one entry per story
    with its other sources). Every item stored, whatever its age; the news job keeps headlines up to 90 days old when
    it reads them. Links point to the original outlet. activity: the last 48 hours against the 30 days before."""
    with connect() as conn:
        cid = _company_id(conn, key)
    return _list(cid, from_, lang, None, limit, offset, sort, group, min_confidence, activity=True, include_future=include_future)


@router.get("/v1/news", response_model=NewsList)
def news(company: str | None = None, q: str | None = Query(None, max_length=200),
         from_: date | None = Query(None, alias="from"), lang: str | None = Query(None, max_length=16),
         limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
         sort: Sort = "date", group: Group | None = None, min_confidence: float | None = Query(None, ge=0, le=1),
         include_future: bool = Query(False, description=FUTURE_HELP)):
    """News across companies, filterable by company (id or slug), headline text, date, language and the minimum match
    confidence; sort=date|importance, group=story for one entry per story. Without a company the list covers a window:
    from defaults to 30 days back and may reach back at most 366 days (window_from in the answer)."""
    cid = None
    if company:
        with connect() as conn:
            cid = _company_id(conn, company)
    else:
        today = datetime.now(UTC).date()
        if from_ is None:
            from_ = today - timedelta(days=WINDOW_DAYS)
        elif from_ < today - timedelta(days=WINDOW_MAX_DAYS):
            raise HTTPException(422, tl(f"Without a company, from may reach back at most {WINDOW_MAX_DAYS} days",
                                        f"Ohne Unternehmen darf from höchstens {WINDOW_MAX_DAYS} Tage zurückreichen"))
    return _list(cid, from_, lang, q, limit, offset, sort, group, min_confidence, include_future=include_future)


class StoryDetail(BaseModel):
    story: StoryInfo
    items: list[NewsItem]


@router.get("/v1/news/stories/{story_id}", response_model=StoryDetail)
def story(story_id: str):
    """One story with all its articles (best tier first, then oldest), across companies. The id of a story that was
    merged into another answers with a permanent redirect to the story it is part of now."""
    sid = _uuid_or_none(story_id)
    with connect() as conn:
        rows = conn.execute(f"select * from ({SQL}) x where story_id = %(sid)s order by tier nulls last, ts, id limit 200",
                            {"cid": None, "from": None, "lang": None, "q": None, "minc": None, "future": True, "sid": sid}).fetchall() if sid else []
        if not rows:
            alias = conn.execute("select story_id::text from news_story_aliases where old_id = %s", (sid,)).fetchone() if sid else None
            if alias:  # merged into another story: its id stays valid
                return RedirectResponse(f"/v1/news/stories/{alias['story_id']}", status_code=301)
            raise HTTPException(404, tl("Story not found", "Meldung nicht gefunden"))
        first = {**rows[0], "in_list": len(rows)}
        info = _stories(conn, [first]).get(first["id"])
    if info is None:
        raise HTTPException(404, tl("Story not found", "Meldung nicht gefunden"))
    info.more = []
    return StoryDetail(story=info, items=[NewsItem(**_fill(dict(r))) for r in rows])
