"""Prepared analyses in the database: what is due, save, read."""
from __future__ import annotations

import json
from datetime import date, timedelta

from app.qualitative.topics import RULES

MAX_AGE_DAYS = 14       # also without new inputs: windows ("last 180 days") move

STATE_SQL = """md5(concat_ws('|', %(rules)s::text, c.name, c.oics_code, c.country_code,
  (select string_agg(t.id::text, ',' order by t.id) from filing_texts t join filings f on f.id = t.filing_id where f.company_id = c.id and t.is_current),
  (select max(f.released_at)::text || count(*)::text from filings f where f.company_id = c.id),
  (select max(n.fetched_at)::text from news_items n where n.company_id = c.id),
  (select max(g.created_at)::text || count(*)::text from guidance_statements g where g.company_id = c.id),
  (select count(*)::text from company_people p where p.company_id = c.id),
  (select count(*)::text from red_flags r where r.company_id = c.id),
  (select max(h.threshold_date)::text || count(*)::text from major_holdings h where h.company_id = c.id),
  (select count(*)::text from esg_values e where e.company_id = c.id),
  case when exists (select 1 from filing_texts t join filings f on f.id = t.filing_id where f.company_id = c.id) then (select max(fetched_at)::text from reg_items) end))"""


def due(conn, limit: int, slug: str | None = None) -> list[dict]:
    """Companies whose inputs changed; those with report text first, then the ones never prepared, then the oldest."""
    return conn.execute(f"""with s as (select c.id, c.slug, {STATE_SQL} as state, exists (select 1 from filing_texts t join filings f on f.id = t.filing_id where f.company_id = c.id) as has_text
                              from companies c where c.merged_into_id is null and (%(slug)s::text is null or c.slug = %(slug)s))
                            select s.id::text, s.slug, s.state, s.has_text from s left join qualitative_docs q on q.company_id = s.id
                            where q.company_id is null or q.input_state <> s.state or q.as_of < %(old)s
                            order by s.has_text desc, q.computed_at nulls first limit %(n)s""",
                        {"rules": RULES, "slug": slug, "old": date.today() - timedelta(days=MAX_AGE_DAYS), "n": limit}).fetchall()


def save(conn, company_id: str, state: str, doc: dict) -> None:
    conn.execute("""insert into qualitative_docs (company_id, rules, input_state, evidence_hash, doc, as_of) values (%s, %s, %s, %s, %s::jsonb, %s)
                    on conflict (company_id) do update set rules = excluded.rules, input_state = excluded.input_state, evidence_hash = excluded.evidence_hash, doc = excluded.doc,
                    as_of = excluded.as_of, computed_at = now()""", (company_id, doc["rules"], state, doc["hash"], json.dumps(doc, ensure_ascii=False, default=str), doc["as_of"]))
    conn.commit()


def get(conn, company_id: str) -> dict | None:
    if not conn.execute("select to_regclass('qualitative_docs') is not null as ok").fetchone()["ok"]:
        return None
    r = conn.execute("select doc, computed_at from qualitative_docs where company_id = %s", (company_id,)).fetchone()
    return {**r["doc"], "computed_at": r["computed_at"].isoformat()} if r else None


EN = ":en"       # English AI text is stored under the profile with this ending; German keeps the plain profile, so older rows stay valid


def language(code: str | None) -> str:
    return "en" if code == "en" else "de"


def profile_key(profile: str, lang: str | None = "de") -> str:
    """The stored profile of an AI text: 'sparsam' for German, 'sparsam:en' for English."""
    return profile + EN if language(lang) == "en" else profile


def get_ai(conn, company_id: str, evidence_hash: str, profile: str | None = None, lang: str | None = "de") -> dict | None:
    """The newest AI text of this evidence in this language (German by default); of one profile, or of any."""
    if not conn.execute("select to_regclass('qualitative_ai') is not null as ok").fetchone()["ok"]:
        return None
    en = language(lang) == "en"
    key = profile_key(profile, lang) if profile else None
    r = conn.execute("""select profile, model, doc, cost_usd::float as cost_usd, created_at from qualitative_ai where company_id = %s and evidence_hash = %s
                        and (%s::text is null or profile = %s) and (right(profile, 3) = ':en') = %s order by created_at desc limit 1""",
                     (company_id, evidence_hash, key, key, en)).fetchone()
    if not r:
        return None
    base = r["profile"][:-len(EN)] if en else r["profile"]
    return {**r["doc"], "profile": base, "language": "en" if en else "de", "model": r["model"], "cost_usd": r["cost_usd"], "created_at": r["created_at"].isoformat()}


def save_ai(conn, company_id: str, profile: str, evidence_hash: str, model: str | None, doc: dict, cost_usd: float) -> None:
    conn.execute("""insert into qualitative_ai (company_id, profile, evidence_hash, model, doc, cost_usd) values (%s, %s, %s, %s, %s::jsonb, %s)
                    on conflict (company_id, profile, evidence_hash) do update set model = excluded.model, doc = excluded.doc, cost_usd = excluded.cost_usd, created_at = now()""",
                 (company_id, profile, evidence_hash, model, json.dumps(doc, ensure_ascii=False, default=str), cost_usd))
    conn.commit()


def get_or_build(conn, company_id: str, on: date | None = None) -> dict:
    """The prepared analysis; built on the spot when there is none yet or when the valuation date lies before it. Writes nothing."""
    d = get(conn, company_id)
    if d and d.get("rules") == RULES and (on is None or on.isoformat() >= d["as_of"]):
        return d
    from app.qualitative.build import build
    return build(conn, company_id, on)
