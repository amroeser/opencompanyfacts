"""Business profiles: one vector per company from the passages of its reports that say what it does.

python -m app.valuation.profiles        rebuild all profiles (seconds; run by app.embed after new vectors)

The passages are the 24 text chunks nearest to a description of a business among those that name products, customers or
the business model. Their mean is centred on the mean of all companies with reports in the same language and normalised:
cosine similarity then measures the business, not the language of the report. Measured on 727 companies (2026-12-05): SAP's
nearest are Microsoft, Salesforce, Adobe, ServiceNow and Oracle (0.5-0.65); half of all pairs lie below 0.0, 1 % above 0.33."""
from __future__ import annotations

import sys
import time

import numpy as np

QUERY = ["Das Unternehmen bietet folgende Produkte und Dienstleistungen für seine Kunden an. Geschäftsmodell, Segmente, Märkte.",
         "The company's business: we provide products and services to customers in these markets and segments."]
# passages that say what the company does come first; a report in another language (Spanish, Finnish, French) has none of
# these words and is profiled by its passages nearest to QUERY alone (the model is multilingual)
BUSINESS = r"(geschäftsmodell|geschäftstätigkeit|business model|our business|item 1\. *business|we are a|wir sind ein|unsere kunden|our customers|produkte und|products and services|dienstleistungen)"
GERMAN = r"\m(und|der|die|das|nicht)\M"
PASSAGES = 24
MIN_COMPANIES = 20      # fewer companies of a language give no stable centre


def centre(vectors: np.ndarray, groups: np.ndarray) -> np.ndarray:
    """Each vector minus the mean of its group, normalised. Pure."""
    out = vectors.astype(np.float64).copy()
    for g in np.unique(groups):
        sel = groups == g
        out[sel] -= out[sel].mean(axis=0)
    n = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.where(n == 0, 1.0, n)


def refresh(conn) -> int:
    from app.embed import MODEL, embed_texts, to_pgvector
    q = np.mean(np.array(embed_texts(QUERY)), axis=0)
    q = q / np.linalg.norm(q)
    rows = conn.execute(f"""select company_id, avg(embedding)::text as e, count(*) as n, avg((content ~* '{GERMAN}')::int)::float as de from (
            select company_id, embedding, content, row_number() over (partition by company_id order by (content ~* %s) desc, embedding <=> %s::vector) as rn
            from filing_chunks where embedding is not null and kind = 'text' and embedding_model = %s) t
          where rn <= {PASSAGES} group by company_id""", (BUSINESS, to_pgvector(q.tolist()), MODEL)).fetchall()
    if not rows:
        return 0
    lang = np.array(["de" if r["de"] > 0.5 else "other" for r in rows])
    if min((lang == g).sum() for g in np.unique(lang)) < MIN_COMPANIES:
        lang[:] = "other"       # one centre for all rather than an unstable one
    vec = centre(np.array([np.array(r["e"].strip("[]").split(","), dtype=float) for r in rows]), lang)
    with conn.cursor() as cur:
        cur.execute("create temp table new_profiles (like company_profiles including defaults) on commit drop")
        cur.executemany("insert into new_profiles (company_id, embedding, language, chunks, model) values (%s, %s::vector, %s, %s, %s)",
                        [(r["company_id"], to_pgvector(v.tolist()), g, r["n"], MODEL) for r, v, g in zip(rows, vec, lang)])
        cur.execute("delete from company_profiles where company_id not in (select company_id from new_profiles)")
        cur.execute("""insert into company_profiles (company_id, embedding, language, chunks, model) select company_id, embedding, language, chunks, model from new_profiles
                       on conflict (company_id) do update set embedding = excluded.embedding, language = excluded.language, chunks = excluded.chunks,
                       model = excluded.model, updated_at = now()""")
    conn.commit()
    return len(rows)


def neighbours(conn, cid: str, limit: int = 12, min_sim: float = 0.0) -> dict[str, float]:
    """{company id: cosine} of the nearest profiles; empty when the company has none."""
    r = conn.execute("""select p.company_id::text as id, 1 - (p.embedding <=> me.embedding) as s from company_profiles p, company_profiles me
                        where me.company_id = %s and p.company_id <> me.company_id order by p.embedding <=> me.embedding limit %s""", (cid, limit)).fetchall()
    return {x["id"]: float(x["s"]) for x in r if x["s"] is not None and x["s"] >= min_sim}


def similarity(conn, cid: str, ids: list[str]) -> dict[str, float]:
    r = conn.execute("""select p.company_id::text as id, 1 - (p.embedding <=> me.embedding) as s from company_profiles p, company_profiles me
                        where me.company_id = %s and p.company_id = any(%s::uuid[])""", (cid, ids)).fetchall()
    return {x["id"]: float(x["s"]) for x in r if x["s"] is not None}


def main() -> int:
    from app.db import connect
    t = time.monotonic()
    with connect() as conn:
        n = refresh(conn)
    print(f"{n} company profiles in {time.monotonic() - t:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
