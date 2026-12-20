"""Names, one-line context and the kind of each trend topic, written by the configured AI's cheap model when the instance
has AI on (feature "trend_names"), else by a small model on the instance's own CPU (app.trends.local_llm). Topics that
are shown first (rising or nearly so in some industry and year), then their megatrends, then the rest; a run stops after
--max-minutes and the next one goes on (names are kept per topic signature). The model sees only the topic's key phrases
and quoted sentences from annual reports, and must not add facts. Its kind (business, reporting rules, accounting) sets
the topic's lens: a judgement of meaning, where nearness to reference texts mixed them up.

    .venv/bin/python -m app.trends.names [--max-minutes 240]
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

SYSTEM = ("You name topics found in companies' annual reports for an investment research tool. You get a topic's key "
          "phrases and sentences quoted from different companies. Name what the sentences are about, not the "
          "phrases' wording. Use only what the sentences say: no figures, companies, judgements or facts that are not in "
          "them. Plain words a portfolio manager uses, in English and in good German (the term a German annual report "
          "uses, not a word-for-word translation: Umsatzrealisierung, Restwerte, Wertminderung, latente Steuern, "
          "Lieferkette, Fachkräftemangel).\n"
          "Kind: 'business' (markets, demand, products, operations, strategy, competition, risks to the business), "
          "'reporting' (what a law, regulator, tax regime or disclosure standard requires a company to do, keep or report), "
          "'accounts' (how figures are measured, valued and booked in the financial statements).\n"
          "Examples of names: 'US tariffs and trade policy' / 'US-Zölle und Handelspolitik'; 'REIT qualification rules' / "
          "'REIT-Status und steuerliche Anforderungen'; 'Utility rate cases' / 'Entgeltgenehmigungsverfahren'; "
          "'AI ethics and liability risks' / 'KI-Ethik und Haftungsrisiken'; 'Impairment of goodwill' / "
          "'Wertminderung des Geschäfts- oder Firmenwerts'.")
KIND = ("accounts when the sentences are about estimating, valuing, measuring or booking figures (e.g. residual values, "
        "impairment, revenue recognition, fair value); reporting when about duties under a law, regulator, tax regime, "
        "taxonomy or governance rule (e.g. REIT qualification tests, EU taxonomy alignment, corporate opportunity "
        "waivers, disclosure rules); else business")
CATEGORIES = {"technology": "technology, digital, data, cyber security, AI",
              "regulation": "laws, regulators, reporting and disclosure duties (also sustainability reporting: CSRD, ESRS, EU taxonomy), governance rules",
              "markets": "markets, demand, prices, trade, tariffs, competition, the economy",
              "environment": "climate, emissions, energy use, resources, nature, pollution, waste (also measuring them)",
              "workforce": "employees, working conditions, human rights, society, customers' safety",
              "finance": "financing, capital, valuation, accounting of financial figures, tax"}
CAT_SCHEMA = {"type": "object", "properties": {"category": {"type": "string", "enum": list(CATEGORIES)}},
              "required": ["category"], "additionalProperties": False}
CAT_SYSTEM = ("You sort topics from companies' annual reports into the segments of a trend radar. Pick the one segment the "
              "topic is mainly about:\n" + "\n".join(f"- {k}: {v}" for k, v in CATEGORIES.items()))


def categorize(conn, log=print, local: bool = True, max_minutes: float | None = None) -> dict:
    """The radar segment of each named topic, topics in a trend first (lowest false discovery rate over several years)."""
    be = _backend(local, log, system=CAT_SYSTEM, schema=CAT_SCHEMA, max_tokens=30)
    if be is None:
        return {"categorized": 0}
    call, _ = be
    deadline = time.time() + max_minutes * 60 if max_minutes else None
    rows = conn.execute("""select n.signature, n.name_en, n.summary_en,
                                  (select min(w.q_value) from trend_window w join trend_themes t on t.id = w.theme_id
                                    where t.signature = n.signature and w.gained > w.lost) q
                           from trend_names n
                           where n.category is null and exists (select 1 from trend_themes t where t.signature = n.signature)
                           order by q nulls last""").fetchall()
    done = 0
    for r in rows:
        if deadline and time.time() > deadline:
            break
        try:
            text, _ = call(f"Topic: {r['name_en']}. {r['summary_en']}\n\nWhich segment?")
            cat = json.loads(text)["category"]
        except Exception as e:  # noqa: BLE001
            log(f"  {r['signature']}: {e.__class__.__name__}: {str(e)[:160]}")
            continue
        if cat in CATEGORIES:
            conn.execute("update trend_names set category = %s where signature = %s", (cat, r["signature"]))
            conn.commit()
            done += 1
    log({"categorized": done})
    return {"categorized": done}


# kind first: a small model decides it on the sentences, before its own name for the topic pulls it towards 'business'
SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": ["business", "reporting", "accounts"], "description": KIND},
        "name_en": {"type": "string", "description": "2 to 5 words, sentence case: first word capitalised, acronyms and "
                                                     "proper names as written (AI, COVID-19, LED, US), e.g. 'US tariffs and trade policy'"},
        "name_de": {"type": "string", "description": "the same in German, 2 to 5 words, nouns capitalised, e.g. 'Zölle und Handelspolitik'"},
        "summary_en": {"type": "string", "description": "one sentence, at most 25 words: what companies write about it"},
        "summary_de": {"type": "string", "description": "the same sentence in German"},
    },
    "required": ["kind", "name_en", "name_de", "summary_en", "summary_de"],
    "additionalProperties": False,
}


def signature(phrases: list[str]) -> str:
    """Key of a topic for the name cache: its first eight key phrases, order ignored. Pure."""
    return hashlib.blake2b("|".join(sorted(p.lower() for p in phrases[:8])).encode(), digest_size=10).hexdigest()


def prompt(phrases: list[str], quotes: list[str], mega: bool = False) -> str:
    """The user message for one topic, or for a megatrend (its topics given instead of quotes). Pure."""
    q = "\n".join(f"- {s}" for s in quotes)
    if mega:
        return (f"Key phrases: {', '.join(phrases[:12])}\n\nTopics it groups:\n{q}\n\n"
                "Name the broad trend these topics share (a megatrend), and say in one sentence what it covers.")
    return (f"Key phrases: {', '.join(phrases[:12])}\n\nSentences from annual reports:\n{q}\n\n"
            f"First its kind: {KIND}. Then name it: name_en 2 to 5 words in sentence case, name_de the same in German, "
            "summary_en one sentence of at most 25 words on what companies write about it, summary_de the same in German.")


def tidy(d: dict) -> dict:
    """Names start with a capital (a small model writes 'ai ethics and risks' at times). Pure."""
    def cap(x: str) -> str:
        x = " ".join(x.split()).strip(" .")
        return x[:1].upper() + x[1:]
    return {**d, "name_en": cap(d["name_en"]), "name_de": cap(d["name_de"]),
            "summary_en": " ".join(d["summary_en"].split()), "summary_de": " ".join(d["summary_de"].split())}


def _backend(local: bool, log, system: str | None = None, schema: dict | None = None, max_tokens: int = 400):
    """(complete(user, mega) -> json text, model label, parallel calls), or None when no model may name topics."""
    from app import ai
    try:
        st = ai.settings()
        on = st["provider"] != "off" and st["features"].get("trend_names", True)
    except Exception as e:  # noqa: BLE001
        log(f"AI settings unavailable ({e})")
        on = False
    if on:
        def remote(user):
            res = ai.complete(user, system=system or SYSTEM, feature="trend_names", cheap=True, max_tokens=max_tokens,
                              effort="low", schema=schema or SCHEMA, retries=2)
            return res.text, res.model
        return remote, 6
    from app.trends import local_llm
    if not (local and local_llm.enabled()):
        log("AI is off for trend names: topics keep the names from their key phrases")
        return None

    def here(user):
        return local_llm.complete(system or SYSTEM, user, schema or SCHEMA, max_tokens=max_tokens, log=log), local_llm.LABEL
    return here, 1


def name_topics(conn, log=print, limit: int | None = None, local: bool = True, max_minutes: float | None = None) -> dict:
    be = _backend(local, log)
    if be is None:
        return {"named": 0}
    call, workers = be
    deadline = time.time() + max_minutes * 60 if max_minutes else None
    # shown topics first: the lowest false discovery rate of a rise in any industry and year
    rows = conn.execute("""select t.id, t.phrases, t.signature,
                                  (select min(s.q_value) from trend_stats s where s.theme_id = t.id and s.gained > s.lost) q
                           from trend_themes t
                           where t.signature is not null and not exists (select 1 from trend_names n where n.signature = t.signature)
                           order by q nulls last, t.id""").fetchall()
    rows = rows[:limit] if limit else rows

    def quotes(theme_id):
        return [m["snippet"][:400] for m in conn.execute(
            """select snippet from (select distinct on (company_id) snippet, closeness from trend_mentions where theme_id = %s
                                    order by company_id, closeness desc nulls last) q
               order by closeness desc nulls last limit 8""", (theme_id,)).fetchall()]

    def one(item):
        r, qs, mega = item
        try:
            text, model = call(prompt(r["phrases"], qs, mega))
            return r["signature"], tidy(json.loads(text)), model
        except Exception as e:  # noqa: BLE001
            return r["signature"], e, None

    named = failed = 0
    stopped = False

    def run(items):
        nonlocal named, failed, stopped
        for i in range(0, len(items), workers):
            if deadline and time.time() > deadline:
                stopped = True
                return
            with ThreadPoolExecutor(workers) as ex:
                done = list(ex.map(one, items[i:i + workers]))
            for sig, d, model in done:
                if isinstance(d, Exception):
                    failed += 1
                    if failed <= 3:
                        log(f"  {sig}: {d.__class__.__name__}: {str(d)[:160]}")
                    continue
                conn.execute("""insert into trend_names (signature, name_en, name_de, summary_en, summary_de, kind, model)
                                values (%s,%s,%s,%s,%s,%s,%s) on conflict (signature) do nothing""",
                             (sig, d["name_en"], d["name_de"], d["summary_en"], d["summary_de"], d.get("kind"), model))
                named += 1
            _lens(conn)
            conn.commit()

    def megas():
        out = []
        for m in conn.execute("""select m.id, m.phrases, m.signature from trend_megatrends m
                                 where m.signature is not null
                                   and not exists (select 1 from trend_names n where n.signature = m.signature)""").fetchall():
            members = conn.execute(
                """select coalesce(n.name_en, t.label) || coalesce(': ' || n.summary_en, ': ' || array_to_string(t.phrases[1:5], ', ')) s
                   from trend_themes t left join trend_names n on n.signature = t.signature where t.parent = %s
                   order by n.signature is null, t.id""", (m["id"],)).fetchall()
            out.append((m, [r["s"] for r in members][:15], True))
        return out

    shown = [r for r in rows if r["q"] is not None and r["q"] < 0.25]
    rest = [r for r in rows if not (r["q"] is not None and r["q"] < 0.25)]
    run([(r, quotes(r["id"]), False) for r in shown])
    if not stopped:
        run(megas())      # megatrends after the shown topics, so the model sees their names
    if not stopped:
        run([(r, quotes(r["id"]), False) for r in rest])
    out = {"named": named, "failed": failed, "stopped_at_time_limit": stopped,
           "cached": conn.execute("select count(*) n from trend_names").fetchone()["n"]}
    log(out)
    return out


def _lens(conn) -> None:
    """A named topic's lens is the kind its name was written with."""
    conn.execute("""update trend_themes t set lens = n.kind from trend_names n
                    where n.signature = t.signature and n.kind is not null and t.lens is distinct from n.kind""")


if __name__ == "__main__":
    from app.db import connect
    mm = float(sys.argv[sys.argv.index("--max-minutes") + 1]) if "--max-minutes" in sys.argv else None
    with connect() as conn:
        _lens(conn)
        conn.commit()
        name_topics(conn, max_minutes=mm)
        categorize(conn, max_minutes=mm)
