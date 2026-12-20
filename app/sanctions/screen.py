"""Screening of OCF records against the stored lists.

Subjects: the company itself (name, legal name, LEI, ISINs, UK company number), its subsidiaries known from GLEIF
(issuers of its instruments, app.instruments), its holders (voting-rights notifications, 13F managers of the latest
quarter), its disclosed supply-chain partners (app.supply_chain) and its current board and management (app.people).

Two kinds of result, kept apart everywhere:
- identifier: an exact identifier of the subject (LEI, ISIN, UK company number; for a partner the identifiers of the OCF
  company it was matched to) is listed on the entry. Only these count as hits: red flag, webhook sanctions.match.
- name: the names are similar. Always a hint, unchecked, with a score (0-1) and the reasons; never a red flag.
  Protection against false positives: legal forms and stop words are removed before comparing; names made only of
  generic words ("International Trading Group") or one short word are never compared; every distinctive word on one side
  needs a close word on the other (WORD_MIN_SIMILARITY; words of up to four letters must be equal); a name whose only
  distinctive word is an acronym of up to three letters ('VTB Bank') needs the same words and no country conflict; persons need at least two name
  words and exactly the same words in any order; a country on both sides that does not
  overlap costs COUNTRY_MISMATCH (a name with one distinctive word needs a matching country: another country is no hint,
  a missing country on either side costs SHORT_NO_COUNTRY, so it is never a full match), a name that is common (on COMMON_MIN entries of the lists or among COMMON_MIN of our
  companies) costs COMMON_PENALTY; at most HINTS_PER_SUBJECT hints per subject above NAME_MIN_SCORE.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from psycopg.types.json import Jsonb

from app.sanctions.normalize import GENERIC_TOKENS, Countries, acronym_only, core, generic, id_key, iso2, similarity

NAME_MIN_SCORE = 0.88
COUNTRY_MATCH = 0.03
COUNTRY_MISMATCH = 0.10
SHORT_MISMATCH = 0.15        # (kept for the method text) a one-word name in another country is no hint at all
SHORT_NO_COUNTRY = 0.08      # a one-word name where one side has no country: never a full match
WORD_MIN_SIMILARITY = 0.8    # every distinctive word on one side needs a close word on the other
COMMON_MIN = 3
COMMON_PENALTY = 0.05
HINTS_PER_SUBJECT = 3
MAX_POSTINGS = 3000          # a word on more list names than this is not used to find candidates
ORG_TYPES = ("entity", "unknown")
SUBJECT_KINDS = ("company", "subsidiary", "holder", "supplier", "customer", "person")


@dataclass
class Subject:
    company_id: str
    kind: str                         # SUBJECT_KINDS
    name: str
    ref: str                          # stable key of the subject within the company
    names: list[str] = field(default_factory=list)
    countries: set[str] = field(default_factory=set)
    keys: set[str] = field(default_factory=set)

    @property
    def person(self) -> bool:
        return self.kind == "person"


class Index:
    """Active entries by identifier key and by name word."""

    def __init__(self, entries: list[dict]):
        self.entries = entries
        self.by_key: dict[str, list[int]] = defaultdict(list)
        self.by_token: dict[str, list[tuple[int, str]]] = defaultdict(list)
        self.core_count: Counter = Counter()
        for i, e in enumerate(entries):
            for k in e["id_keys"] or []:
                self.by_key[k].append(i)
            for c in set(e["name_keys"] or []):
                self.core_count[c] += 1
                for t in set(c.split()):
                    self.by_token[t].append((i, c))


def distinctive(tokens: list[str]) -> list[str]:
    return [t for t in tokens if t not in GENERIC_TOKENS]


def words_covered(a: list[str], b: list[str]) -> bool:
    """Every distinctive word of a has a close word in b and the other way round ('asr nederland' / 'hasa nederland': no)."""
    def close(t: str, others: list[str]) -> bool:
        return any(t == o or (len(t) > 4 and SequenceMatcher(None, t, o, autojunk=False).ratio() >= WORD_MIN_SIMILARITY) for o in others)
    return all(close(t, b) for t in distinctive(a)) and all(close(t, a) for t in distinctive(b))


def _adjust(score: float, subject: Subject, entry: dict, common: bool, reasons: list[dict], short: bool = False) -> float:
    theirs = {iso2(c) for c in entry["countries"] or []} - {None}
    if short and not (subject.countries and theirs):
        # one distinctive word ('Rosneft', 'Apex'): only the country can tell two firms of that name apart
        score -= SHORT_NO_COUNTRY
        reasons.append({"code": "country_unknown"})
        return min(score, 1.0 - SHORT_NO_COUNTRY)
    if subject.countries and theirs:
        if subject.countries & theirs:
            score += COUNTRY_MATCH
            reasons.append({"code": "country_match", "countries": sorted(subject.countries & theirs)})
        else:
            score -= SHORT_MISMATCH if short else COUNTRY_MISMATCH
            reasons.append({"code": "country_mismatch", "ours": sorted(subject.countries), "theirs": sorted(theirs)})
    if common:
        score -= COMMON_PENALTY
        reasons.append({"code": "common_name"})
    return min(score, 1.0)


def person_hints() -> bool:
    """SANCTIONS_PERSON_HINTS=1: name hints for board members and managers. Default 0: a person is never matched by name
    (a namesake on a list is no finding about a real person); identifier hits stay."""
    from app.core.source_keys import get_key
    return (get_key("SANCTIONS_PERSON_HINTS") or "0").strip().lower() in ("1", "true", "yes", "on")


def name_hints(subject: Subject, idx: Index, subject_core_count: Counter) -> list[tuple[int, float, list[dict]]]:
    """(entry index, score, reasons) of the name hints for one subject, best first."""
    best: dict[int, tuple[float, list[dict]]] = {}
    for name in subject.names:
        s = core(name)
        toks = s.split()
        if generic(toks) or (subject.person and (len(toks) < 2 or not person_hints())):
            continue
        search = sorted((t for t in set(toks) if len(t) >= 3 and t not in GENERIC_TOKENS and len(idx.by_token.get(t, ())) <= MAX_POSTINGS),
                        key=lambda t: len(idx.by_token.get(t, ())))[:2]
        for t in search:
            for i, ecore in idx.by_token.get(t, ()):
                e = idx.entries[i]
                if subject.person != (e["entity_type"] == "individual") or (not subject.person and e["entity_type"] not in ORG_TYPES):
                    continue
                etoks = ecore.split()
                if generic(etoks):
                    continue
                sc = similarity(s, ecore)
                if subject.person:   # people: the same name words, in any order; no spelling tolerance
                    if len(etoks) < 2 or sorted(etoks) != sorted(toks):
                        continue
                    sc = 1.0
                if sc < NAME_MIN_SCORE - COUNTRY_MATCH or not words_covered(toks, etoks):
                    continue
                weak = acronym_only(toks) or acronym_only(etoks)
                theirs = {iso2(c) for c in e["countries"] or []} - {None}
                if weak and (sc < 1.0 or (subject.countries and theirs and not subject.countries & theirs)):
                    continue
                short = len(set(distinctive(toks))) < 2
                if short and subject.countries and theirs and not subject.countries & theirs:
                    continue      # a one-word name only counts with a matching country
                reasons = [{"code": "exact_name" if sc == 1.0 else "similar_name", "ours": name, "theirs": ecore, "similarity": round(sc, 3)}]
                common = idx.core_count[ecore] >= COMMON_MIN or subject_core_count[s] >= COMMON_MIN
                score = _adjust(sc, subject, e, common, reasons, short=short)
                if score >= NAME_MIN_SCORE and (i not in best or score > best[i][0]):
                    best[i] = (round(score, 3), reasons)
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])[:HINTS_PER_SUBJECT]
    return [(i, sc, rs) for i, (sc, rs) in ranked]


def screen(subjects: list[Subject], entries: list[dict]) -> list[dict]:
    """All matches (pure): one dict per subject and entry."""
    idx = Index(entries)
    subject_core_count: Counter = Counter()
    seen_core: set[tuple[str, str]] = set()
    for s in subjects:
        for n in s.names:
            c = core(n)
            if (c, s.company_id) not in seen_core:
                seen_core.add((c, s.company_id))
                subject_core_count[c] += 1
    cache: dict[tuple, list] = {}
    out: list[dict] = []
    for s in subjects:
        hard: dict[int, str] = {}
        for k in sorted(s.keys):
            for i in idx.by_key.get(k, ()):
                hard.setdefault(i, k)
        for i, k in hard.items():
            out.append(_row(s, idx.entries[i], "identifier", k, 1.0, [{"code": "identifier", "key": k}]))
        ck = (s.person, tuple(sorted(core(n) for n in s.names)), tuple(sorted(s.countries)))
        if ck not in cache:
            cache[ck] = name_hints(s, idx, subject_core_count)
        for i, sc, rs in cache[ck]:
            if i not in hard:
                out.append(_row(s, idx.entries[i], "name", None, sc, rs))
    return out


def _row(s: Subject, e: dict, kind: str, ident: str | None, score: float, reasons: list[dict]) -> dict:
    return {"company_id": s.company_id, "subject_kind": s.kind, "subject_name": s.name, "subject_ref": s.ref,
            "entry_id": e["id"], "match_kind": kind, "identifier": ident, "score": score, "reasons": reasons}


# ───────────────────────── database ─────────────────────────

def load_entries(conn) -> list[dict]:
    return conn.execute(
        """select id, list_key, entity_type, name, countries, id_keys, name_keys from sanctions_entries
           where removed_on is null""").fetchall()


def countries(conn) -> Countries:
    return Countries([(r["alpha_2"], r["name"]) for r in conn.execute("select alpha_2, name from countries").fetchall()])


def _company_keys(lei, isins, uk) -> set[str]:
    keys = {id_key("lei", lei)} if lei else set()
    keys |= {id_key("isin", i) for i in isins or []}
    keys |= {id_key("regnum", u, "GB") for u in uk or []}
    return {k for k in keys if k}


def load_subjects(conn, company_ids: list[str] | None = None) -> list[Subject]:
    p = {"ids": company_ids}
    scope = "(%(ids)s::uuid[] is null or c.id = any(%(ids)s::uuid[]))"
    cn = countries(conn)
    out: list[Subject] = []
    comp: dict[str, dict] = {}
    for r in conn.execute(
            f"""select c.id::text, c.name, c.legal_name, c.country_code, c.lei,
                       array(select value from company_identifiers i where i.company_id = c.id and i.scheme = 'isin') as isins,
                       array(select value from company_identifiers i where i.company_id = c.id and i.scheme = 'uk_company_number') as uk
                from companies c where c.merged_into_id is null and {scope}""", p).fetchall():
        comp[r["id"]] = r
        cc = {iso2(r["country_code"])} if r["country_code"] else set()
        out.append(Subject(r["id"], "company", r["name"], "company", [n for n in {r["name"], r["legal_name"]} if n], cc,
                           _company_keys(r["lei"], r["isins"], r["uk"])))
    if not comp:
        return out
    ids = list(comp)
    p = {"ids": ids}
    for r in conn.execute(
            """select distinct company_id::text, lei, issuer_name from instruments
               where issuer_relation = 'subsidiary' and company_id = any(%(ids)s::uuid[]) and lei is not null""", p).fetchall():
        out.append(Subject(r["company_id"], "subsidiary", r["issuer_name"] or r["lei"], f"lei:{r['lei']}",
                           [r["issuer_name"]] if r["issuer_name"] else [], set(), {k for k in [id_key("lei", r["lei"])] if k}))
    for r in conn.execute(
            """select distinct company_id::text, holder_name, holder_seat from major_holdings
               where company_id = any(%(ids)s::uuid[]) and holder_name is not null""", p).fetchall():
        seat = cn.code((r["holder_seat"] or "").split(",")[-1])
        out.append(Subject(r["company_id"], "holder", r["holder_name"], f"holder:{core(r['holder_name'])}", [r["holder_name"]],
                           {seat} if seat else set()))
    for r in conn.execute(
            """select distinct h.company_id::text, m.cik, m.name from holdings_13f h join managers_13f m on m.cik = h.manager_cik
               where h.company_id = any(%(ids)s::uuid[])
                 and h.period_end = (select max(period_end) from holdings_13f x where x.company_id = h.company_id)""", p).fetchall():
        out.append(Subject(r["company_id"], "holder", r["name"], f"cik:{r['cik']}", [r["name"]], set()))
    for r in conn.execute(
            """select distinct e.company_id::text, e.relation, e.counterparty_name, e.counterparty_company_id::text as cp,
                      c.lei, c.country_code,
                      array(select value from company_identifiers i where i.company_id = c.id and i.scheme = 'isin') as isins,
                      array(select value from company_identifiers i where i.company_id = c.id and i.scheme = 'uk_company_number') as uk
               from supply_chain_edges e left join companies c on c.id = e.counterparty_company_id
               where e.company_id = any(%(ids)s::uuid[]) and e.counterparty_name is not null""", p).fetchall():
        ref = f"company:{r['cp']}" if r["cp"] else f"name:{core(r['counterparty_name'])}"
        cc = {iso2(r["country_code"])} if r["country_code"] else set()
        out.append(Subject(r["company_id"], r["relation"], r["counterparty_name"], ref, [r["counterparty_name"]], cc,
                           _company_keys(r["lei"], r["isins"], r["uk"]) if r["cp"] else set()))
    for r in conn.execute(
            """select distinct p.company_id::text, p.person_key, p.display_name from company_people p
               where p.company_id = any(%(ids)s::uuid[]) and (p.to_date is null or p.to_date >= current_date)
                 and not exists (select 1 from people_erasures x where x.person_key = p.person_key
                                 and (x.company_id is null or x.company_id = p.company_id))""", p).fetchall():
        c = comp.get(r["company_id"])
        out.append(Subject(r["company_id"], "person", r["display_name"], f"person:{r['person_key']}", [r["display_name"]],
                           {iso2(c["country_code"])} if c and c["country_code"] else set()))
    # one subject per company, kind and ref (a holder in both sources, a partner named in two filings)
    uniq: dict[tuple, Subject] = {}
    for s in out:
        k = (s.company_id, s.kind, s.ref)
        if k in uniq:
            uniq[k].names = sorted(set(uniq[k].names) | set(s.names))
            uniq[k].keys |= s.keys
            uniq[k].countries |= s.countries
        else:
            uniq[k] = s
    return list(uniq.values())


def store(conn, rows: list[dict], company_ids: list[str] | None = None) -> dict:
    """Upsert the matches of this run, close the ones no longer found. Returns the new identifier matches (to notify)
    and the companies whose identifier matches changed (their red flags are recomputed). Commits."""
    scope = "(%(ids)s::uuid[] is null or company_id = any(%(ids)s::uuid[]))"
    old = {(r["company_id"], r["subject_kind"], r["subject_ref"], r["entry_id"]): r for r in conn.execute(
        f"select id, company_id::text, subject_kind, subject_ref, entry_id, match_kind, status from sanctions_matches where {scope}",
        {"ids": company_ids}).fetchall()}
    new_hard, changed, seen = [], set(), set()
    for m in rows:
        k = (m["company_id"], m["subject_kind"], m["subject_ref"], m["entry_id"])
        if k in seen:
            continue
        seen.add(k)
        prev = old.get(k)
        r = conn.execute(
            """insert into sanctions_matches (company_id, subject_kind, subject_name, subject_ref, entry_id, match_kind, identifier,
                                              score, reasons)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
               on conflict (company_id, subject_kind, subject_ref, entry_id) do update set
                 subject_name = excluded.subject_name, match_kind = excluded.match_kind, identifier = excluded.identifier,
                 score = excluded.score, reasons = excluded.reasons, last_seen = now(), status = 'open', closed_at = null
               returning id""",
            (m["company_id"], m["subject_kind"], m["subject_name"], m["subject_ref"], m["entry_id"], m["match_kind"],
             m["identifier"], m["score"], Jsonb(m["reasons"]))).fetchone()
        was_hard = prev is not None and prev["status"] == "open" and prev["match_kind"] == "identifier"
        if m["match_kind"] == "identifier" and not was_hard:
            new_hard.append({**m, "id": r["id"]})
            changed.add(m["company_id"])
        elif was_hard and m["match_kind"] != "identifier":
            changed.add(m["company_id"])
    closed = 0
    for k, r in old.items():
        if k not in seen and r["status"] == "open":
            conn.execute("update sanctions_matches set status = 'closed', closed_at = now() where id = %s", (r["id"],))
            closed += 1
            if r["match_kind"] == "identifier":
                changed.add(r["company_id"])
    conn.commit()
    return {"matches": len(seen), "identifier": sum(1 for m in rows if m["match_kind"] == "identifier"),
            "name_hints": sum(1 for m in rows if m["match_kind"] == "name"), "closed": closed,
            "new_hard": new_hard, "changed": sorted(changed)}
