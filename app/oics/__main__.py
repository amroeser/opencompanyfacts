"""Load the OICS taxonomy and classify every company with our own rules.

    .venv/bin/python -m app.oics            # load taxonomy + classify all companies
    .venv/bin/python -m app.oics --dry-run  # print coverage without writing

Order (first match wins, manual assignments are never overwritten):
  1. SEC SIC code -> OICS via app/oics/sic_crosswalk.csv (longest prefix; 4-digit exact 0.9, 3-digit 0.75, 2-digit 0.7)
     1a. a broad SIC code is refined by the company's own annual-report text via app/oics/sic_refine.csv: if at least
         REFINE_MIN_HITS chunks and REFINE_MIN_SHARE of its chunks match the rule's full-text query, the rule's class wins (0.85)
  2. Wikidata industry label -> OICS via app/oics/wikidata_crosswalk.csv (confidence per row, 0.6-0.95)
     2a. a broad Wikidata label ("Financial services", "Energy sector", "Holding company") is refined by the company's
         own report text via app/oics/wikidata_refine.csv: a rule applies if at least REFINE_MIN_HITS chunks and the
         rule's min_share of the company's chunks match its full-text query; of the rules that apply, the one with the
         most matching chunks wins (0.75). Companies without a SEC SIC code (most EU issuers) get no other text rule.
  3. keyword rule: an OICS class name or alias found in the Wikidata industry label (0.6, only if exactly one class matches)
  4. report text: a company with none of the above (no SIC code, no or no usable Wikidata industry) is classified by its
     own report text via app/oics/text_rules.csv: a rule applies if at least REFINE_MIN_HITS chunks and the rule's
     min_share of the company's chunks match its 'simple' (language-independent, English and German word forms)
     full-text query; the rule with the most matching chunks wins if it has TEXT_MARGIN times the runner-up's (0.65).
     Each rule's threshold was set above every company of another class among the ~360 classified companies with
     report text (see the rule's note); rules that could not be separated from other classes are left out.
     A class from a weak rule (Wikidata crosswalk or keyword at WEAK_CONF or below, e.g. 'Fintech' -> payments for an IT
     consultancy) is checked the same way: when a report-text rule applies, the report text wins.
  5. business neighbours: a company still without a class takes the class most of its nearest business profiles share
     (app.valuation.profiles, similarity >= NEIGHBOUR_SIM): at least NEIGHBOUR_VOTES of the NEIGHBOURS nearest agree on the
     industry, and the finest level that at least NEIGHBOUR_VOTES agree on is taken (0.55).
  review: a classified company whose neighbours agree on another sector (REVIEW_VOTES of NEIGHBOURS) is listed in
     oics_review with the suggested industry; nothing is changed (the neighbours were right for CDW and Danaher and wrong
     for Cushman & Wakefield in the test of 2026-12-05).
Text matching (2a, 4) uses the stored 'simple' vectors of app.fts once they are ready (2a also the English vectors).
Nothing below 0.5 is stored; unmatched companies stay unclassified (null).

    .venv/bin/python -m app.oics --dry-run --changes   # also list every company whose class would change
"""
import csv
import re
import sys

from app.db import connect
from app.oics import HERE, node_map, nodes, taxonomy

SIC_CONF = {4: 0.9, 3: 0.75, 2: 0.7}
MIN_CONF = 0.5
REFINE_MIN_HITS = 5
REFINE_MIN_SHARE = 0.02
WIKIDATA_REFINE_CONF = 0.75
TEXT_CONF = 0.65
TEXT_MARGIN = 1.5
WEAK_CONF = 0.65
WEAK_RELAX = 0.5     # against a weak class, half the share threshold suffices (GFT: 7 % IT-services passages, rule 12 %)
NEIGHBOURS, NEIGHBOUR_SIM, NEIGHBOUR_VOTES, NEIGHBOUR_CONF, REVIEW_VOTES = 8, 0.45, 5, 0.55, 6


def vote(codes: list[str], need: int) -> str | None:
    """The finest class prefix (sector, industry group, industry, sub-industry) at least `need` of the codes share; None when
    not even the sector reaches it. Pure."""
    best = None
    for depth in range(1, 5):
        c: dict[str, int] = {}
        for x in codes:
            parts = x.split(".")
            if len(parts) >= depth:
                k = ".".join(parts[:depth])
                c[k] = c.get(k, 0) + 1
        top = max(c.items(), key=lambda kv: kv[1], default=(None, 0))
        if top[1] < need or (best and not top[0].startswith(best)):
            break
        best = top[0]
    return best


def neighbour_codes(conn, cid: str) -> list[str]:
    if not conn.execute("select to_regclass('company_profiles') as t").fetchone()["t"]:
        return []
    return [r["oics_code"] for r in conn.execute(
        """select c.oics_code from company_profiles p join companies c on c.id = p.company_id, company_profiles me
           where me.company_id = %s and p.company_id <> me.company_id and c.oics_code is not null and c.oics_method is distinct from 'text_neighbours'
             and 1 - (p.embedding <=> me.embedding) >= %s
           order by p.embedding <=> me.embedding limit %s""", (cid, NEIGHBOUR_SIM, NEIGHBOURS)).fetchall()]


def refine_rules() -> list[dict]:
    with open(HERE / "sic_refine.csv", newline="") as f:
        return list(csv.DictReader(f))


def text_refinements(conn, slug: str | None = None) -> dict[str, tuple[str, str]]:
    """company id -> (OICS code, basis) for companies whose broad SIC code is refined by their own filing text."""
    out: dict[str, tuple[str, str]] = {}
    for rule in refine_rules():
        rows = conn.execute(
            """select c.id::text as id, count(*) filter (where ch.tsv @@ to_tsquery('english', %(q)s)) as hits, count(*) as n
               from companies c join sec_company_meta m on m.company_id = c.id
               join filing_chunks ch on ch.company_id = c.id
               where m.sic like %(p)s and c.merged_into_id is null and (%(slug)s::text is null or c.slug = %(slug)s) group by c.id""",
            {"q": rule["tsquery"], "slug": slug, "p": rule["sic_prefix"] + "%"}).fetchall()
        for r in rows:
            if r["hits"] >= REFINE_MIN_HITS and r["hits"] >= REFINE_MIN_SHARE * r["n"]:
                out.setdefault(r["id"], (rule["oics_code"],
                    f"SIC {rule['sic_prefix']} refined by filing text: {r['hits']} of {r['n']} passages match '{rule['tsquery']}' ({rule['note']})"))
    return out


def wikidata_refine_rules() -> list[dict]:
    with open(HERE / "wikidata_refine.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def best_rule(counts: list[tuple[dict, int, int]]) -> tuple[dict, int, int] | None:
    """(rule, hits, chunks) with the most hits among the rules whose thresholds are met; None if none is (pure)."""
    ok = [(r, h, n) for r, h, n in counts if h >= REFINE_MIN_HITS and h >= float(r["min_share"]) * n]
    return max(ok, key=lambda x: x[1]) if ok else None


def wikidata_text_refinements(conn, slug: str | None = None) -> dict[str, tuple[str, str]]:
    """company id -> (OICS code, basis) for companies whose broad Wikidata industry is refined by their report text.
    A passage matches a rule's English query (English-stemmed vectors) or, once app.fts is ready, its tsquery_simple
    (German and other word forms on the stored 'simple' vectors): German reports count as well."""
    from app import fts

    simple_ok = fts.ready(conn)
    per_company: dict[str, list[tuple[dict, int, int]]] = {}
    for rule in wikidata_refine_rules():
        qs = (rule.get("tsquery_simple") or "").strip()
        if qs and simple_ok:
            match = "(ch.tsv @@ to_tsquery('english', %(q)s) or x.tsv @@ to_tsquery('simple', %(qs)s))"
            join = "left join filing_chunk_fts x on x.chunk_id = ch.id"
        else:
            match, join = "ch.tsv @@ to_tsquery('english', %(q)s)", ""
        rows = conn.execute(
            f"""select c.id::text as id, count(*) filter (where {match}) as hits, count(*) as n
               from companies c join filing_chunks ch on ch.company_id = c.id {join}
               where c.industry_scheme = 'wikidata' and lower(c.industry_label) = lower(%(label)s)
                 and (%(slug)s::text is null or c.slug = %(slug)s)
                 and c.merged_into_id is null group by c.id""",
            {"q": rule["tsquery"], "qs": qs, "slug": slug, "label": rule["wikidata_label"]}).fetchall()
        for r in rows:
            per_company.setdefault(r["id"], []).append((rule, r["hits"], r["n"]))
    out: dict[str, tuple[str, str]] = {}
    for cid, counts in per_company.items():
        best = best_rule(counts)
        if best:
            rule, hits, n = best
            out[cid] = (rule["oics_code"], f"Wikidata industry '{rule['wikidata_label']}' refined by report text: {hits} of {n} "
                                           f"passages match '{rule['tsquery']}' ({rule['note']})")
    return out


def text_rules() -> list[dict]:
    with open(HERE / "text_rules.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def best_text_rule(counts: list[tuple[dict, int, int]], relax: float = 1.0) -> tuple[dict, int, int] | None:
    """The rule with the most matching chunks among those whose thresholds are met, if it has TEXT_MARGIN times the
    runner-up's matches; None if no rule applies or two classes are about as strong (pure).
    relax < 1 (against a weak class only): the share threshold is lowered by that factor, and the margin is then measured
    against every other rule with matches, not only those that met their threshold."""
    ok = sorted(((r, h, n) for r, h, n in counts if h >= REFINE_MIN_HITS and h >= relax * float(r["min_share"]) * n),
                key=lambda x: -x[1])
    if not ok:
        return None
    rivals = sorted((h for r, h, _ in counts if r is not ok[0][0]), reverse=True) if relax < 1 else [h for _, h, _ in ok[1:]]
    if rivals and ok[0][1] < TEXT_MARGIN * rivals[0]:
        return None
    return ok[0]


def report_text_classes(conn, company_ids: list[str], relaxed: set[str] = frozenset()) -> dict[str, tuple[str, str]]:
    """company id -> (OICS code, basis) from the company's own report text (step 4); needs the stored vectors of app.fts."""
    from app import fts

    if not company_ids or not fts.ready(conn):
        return {}
    n = {r["id"]: r["n"] for r in conn.execute(
        "select company_id::text as id, count(*) as n from filing_chunks where company_id = any(%s::uuid[]) group by 1",
        (company_ids,)).fetchall()}
    counts: dict[str, list[tuple[dict, int, int]]] = {}
    for rule in text_rules():
        for r in conn.execute(
                """select ch.company_id::text as id, count(*) as hits from filing_chunk_fts x
                   join filing_chunks ch on ch.id = x.chunk_id
                   where x.tsv @@ to_tsquery('simple', %s) and ch.company_id = any(%s::uuid[]) group by 1""",
                (rule["tsquery"], list(n))).fetchall():
            counts.setdefault(r["id"], []).append((rule, r["hits"], n[r["id"]]))
    out = {}
    for cid, c in counts.items():
        best = best_text_rule(c, WEAK_RELAX if cid in relaxed else 1.0)
        if best:
            rule, hits, total = best
            out[cid] = (rule["oics_code"], f"Report text: {hits} of {total} passages match '{rule['tsquery']}' ({rule['note']})")
    return out


def load_taxonomy(conn) -> int:
    rows = nodes()
    with conn.cursor() as cur:
        for n in rows:  # parents come before children (pre-order walk)
            cur.execute(
                """insert into oics_nodes (code, level, class_id, name, parent_code, definition, aliases, sort_order, version)
                   values (%(code)s, %(level)s, %(class_id)s, %(name)s, %(parent_code)s, %(definition)s, %(aliases)s, %(sort_order)s, %(version)s)
                   on conflict (code) do update set level = excluded.level, class_id = excluded.class_id, name = excluded.name,
                     parent_code = excluded.parent_code, definition = excluded.definition, aliases = excluded.aliases,
                     sort_order = excluded.sort_order, version = excluded.version""", n)
    return len(rows)


def sic_rules() -> list[tuple[str, str, str]]:
    with open(HERE / "sic_crosswalk.csv", newline="") as f:
        rows = [(r["sic_prefix"], r["oics_code"], r["note"]) for r in csv.DictReader(f)]
    return sorted(rows, key=lambda r: -len(r[0]))  # longest prefix first


def wikidata_rules() -> dict[str, tuple[str, float, str]]:
    with open(HERE / "wikidata_crosswalk.csv", newline="") as f:
        return {r["wikidata_label"].lower(): (r["oics_code"], float(r["confidence"]), r["note"]) for r in csv.DictReader(f)}


def keyword_index() -> list[tuple[re.Pattern, str]]:
    """Class names and aliases as whole-word patterns (aliases of 3+ chars only)."""
    out = []
    for n in nodes():
        if n["level"] != "class":
            continue
        terms = {n["name"]} | {a for a in n["aliases"] if len(a) >= 3}
        for t in terms:
            t = t.strip()
            if len(t) >= 4:
                out.append((re.compile(r"\b" + re.escape(t.lower()) + r"\b"), n["code"]))
    return out


def classify(sic: str | None, sic_desc: str | None, label: str | None, sics, wd, kw, names) -> tuple[str, float, str, str] | None:
    if sic:
        for prefix, code, note in sics:
            if sic.startswith(prefix):
                conf = SIC_CONF.get(len(prefix), 0.7)
                return code, conf, "sic_crosswalk", f"SIC {sic} {(sic_desc or '').strip()} -> OICS {code} {names[code]} ({note})"
    if label:
        hit = wd.get(label.lower())
        if hit:
            code, conf, note = hit
            if conf >= MIN_CONF:
                return code, conf, "wikidata_crosswalk", f"Wikidata industry '{label}' -> OICS {code} {names[code]} ({note})"
        matches = {code for rx, code in kw if rx.search(label.lower())}
        if len(matches) == 1:
            code = matches.pop()
            return code, 0.6, "keyword", f"Keyword in Wikidata industry '{label}' matches OICS class {code} {names[code]}"
    return None


def main(dry: bool, changes: bool = False, slug: str | None = None) -> None:
    names = {c: n["name"] for c, n in node_map().items()}
    sics, wd, kw = sic_rules(), wikidata_rules(), keyword_index()
    version = taxonomy()["version"]
    with connect() as conn:
        if not dry:
            print(f"taxonomy: {load_taxonomy(conn)} nodes (OICS v{version})")
            conn.commit()
        rows = conn.execute(
            """select c.id::text, c.name, c.industry_label, c.industry_scheme, c.industry_code, m.sic, m.sic_description,
                      c.oics_code as old_code
               from companies c left join sec_company_meta m on m.company_id = c.id
               where c.merged_into_id is null and coalesce(c.oics_method, '') <> 'manual'
                 and (%s::text is null or c.slug = %s)""", (slug, slug)).fetchall()
        refined = text_refinements(conn, slug)
        wd_refined = wikidata_text_refinements(conn, slug)
        stats = {"sic_crosswalk": 0, "sic_text_refined": 0, "wikidata_text_refined": 0, "wikidata_crosswalk": 0, "keyword": 0,
                 "report_text": 0, "text_neighbours": 0, "none": 0}
        updates, unclassified, weak = [], [], {}
        for r in rows:
            if r["id"] in refined:
                code, basis = refined[r["id"]]
                stats["sic_text_refined"] += 1
                updates.append((code, 0.85, "sic_text_refined", f"{basis} -> OICS {code} {names[code]}", version, r["id"]))
                continue
            sic = r["sic"] or (r["industry_code"] if r["industry_scheme"] == "sic" else None)
            if not sic and r["id"] in wd_refined:
                code, basis = wd_refined[r["id"]]
                stats["wikidata_text_refined"] += 1
                updates.append((code, WIKIDATA_REFINE_CONF, "wikidata_text_refined", f"{basis} -> OICS {code} {names[code]}", version, r["id"]))
                continue
            label = r["industry_label"] if r["industry_scheme"] == "wikidata" else None
            res = classify(sic, r["sic_description"], label, sics, wd, kw, names)
            if res is None and not sic:
                unclassified.append(r["id"])  # step 4 (report text) below
                continue
            if res is None:
                stats["none"] += 1
                updates.append((None, None, None, None, None, r["id"]))
                continue
            code, conf, method, basis = res
            if conf <= WEAK_CONF and method in ("wikidata_crosswalk", "keyword"):
                weak[r["id"]] = (code, conf, method, basis)        # the report text may know better (below)
                continue
            stats[method] += 1
            updates.append((code, conf, method, basis, version, r["id"]))
        by_text = report_text_classes(conn, unclassified + list(weak), set(weak))
        for cid, (code, conf, method, basis) in weak.items():
            if cid in by_text and by_text[cid][0] != code:
                t_code, t_basis = by_text[cid]
                stats["report_text"] += 1
                updates.append((t_code, TEXT_CONF, "report_text", f"{t_basis} -> OICS {t_code} {names[t_code]} (instead of: {basis})", version, cid))
            else:
                stats[method] += 1
                updates.append((code, conf, method, basis, version, cid))
        for cid in unclassified:
            if cid in by_text:
                code, basis = by_text[cid]
                stats["report_text"] += 1
                updates.append((code, TEXT_CONF, "report_text", f"{basis} -> OICS {code} {names[code]}", version, cid))
            else:
                nb = neighbour_codes(conn, cid)
                code = vote(nb, NEIGHBOUR_VOTES)
                if code and code in names:
                    stats["text_neighbours"] += 1
                    updates.append((code, NEIGHBOUR_CONF, "text_neighbours", f"{sum(x.startswith(code) for x in nb)} of the {len(nb)} companies with the most similar business "
                                    f"text are in OICS {code} {names[code]}", version, cid))
                else:
                    stats["none"] += 1
                    updates.append((None, None, None, None, None, cid))
        total = len(rows)
        classified = total - stats["none"]
        print(f"companies: {total}, classified: {classified} ({classified / max(total, 1):.1%})", stats)
        if changes:
            old = {r["id"]: (r["old_code"], r["name"]) for r in rows}
            for code, _, method, basis, _, cid in updates:
                if code != old[cid][0]:
                    print(f"  {old[cid][1][:40]:40} {old[cid][0] or '-':16} -> {code or '-':16} {method or ''}: {(basis or '')[:160]}")
        if dry:
            return
        with conn.cursor() as cur:
            cur.executemany(
                """update companies set oics_code = %s, oics_confidence = %s, oics_method = %s, oics_basis = %s,
                          oics_version = %s, oics_classified_at = case when %s::text is null then null else now() end
                   where id = %s""",
                [(a, b, c, d, e, a, i) for a, b, c, d, e, i in updates])
        conn.commit()


if __name__ == "__main__":
    main("--dry-run" in sys.argv, "--changes" in sys.argv, sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None)
