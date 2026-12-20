"""Linking procurement suppliers to companies, only by an unambiguous key (CONCEPTS: an ambiguous name resolves to nothing).

Order of the rules, the first that decides wins:
1. LEI: the supplier's own LEI (from the notice or GLEIF) is a company's LEI -> matched (lei);
   its ultimate parent's LEI in GLEIF is a company's LEI -> matched (gleif_parent).
2. Parent named by the source (USAspending recipient profile): exactly one distinct parent name, and that name belongs
   to exactly one company (or to exactly one in the supplier's country) -> matched (parent_name). Several distinct
   parents (a profile that lists the former and the current owner): the parent is not used.
3. The supplier's own normalised name belongs to exactly one company in the supplier's country -> matched (name_country).
Not linked, but listed for review with the candidates (match_status 'ambiguous'):
   several_companies  the name belongs to several companies
   several_parents    the source names several parents, and no other rule decides
   other_country      the name belongs to a company in another country (a subsidiary, or a namesake)
   name_prefix        the name starts with a company's name ("Agilent Technologies Finland Oy"); GLEIF may decide later
Otherwise: unmatched. Rules 1 and 2 make no guess either: a parent name that several companies carry is ambiguous.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from psycopg.types.json import Jsonb

from app.banks import valid_lei

# legal forms and filler words, after accents, dots and punctuation are gone ("S.p.A." -> "spa", "Sp. z o.o." -> "sp z oo")
_MULTI = (
    "spolka z ograniczona odpowiedzialnoscia", "spolka akcyjna", "gesellschaft mit beschrankter haftung", "societe anonyme",
    "societe par actions simplifiee", "societa per azioni", "sociedad anonima", "sociedad limitada", "naamloze vennootschap",
    "besloten vennootschap", "public limited company", "limited liability company", "sp z oo", "s p a", "s a", "n v", "b v",
    "co kg", "and co", "and company", "gmbh and co", "d o o", "s r o", "a s", "s r l", "u s a")
_SINGLE = {
    "the", "inc", "incorporated", "corp", "corporation", "co", "company", "companies", "ltd", "limited", "llc", "lp", "llp",
    "plc", "ag", "se", "sa", "nv", "bv", "spa", "srl", "sas", "sarl", "gmbh", "mbh", "kg", "kgaa", "ohg", "oy", "oyj", "ab",
    "publ", "asa", "aps", "sl", "slu", "sau", "ltda", "bhd", "pty", "pte", "kft", "zrt", "nyrt", "doo", "sro", "ooo", "ehf",
    "lda", "sae", "cv", "sca", "scs", "group", "holding", "holdings", "aktiengesellschaft", "spolka", "ad", "eood", "ood",
    "as", "srls", "snc", "sasu", "eurl", "gie", "ug", "ev", "dac", "uc", "ulc"}
_MULTI_RE = re.compile(r"\b(?:" + "|".join(re.escape(m) for m in sorted(_MULTI, key=len, reverse=True)) + r")\b")


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.replace("ß", "ss").replace("ø", "o").replace("æ", "ae").replace("ł", "l").replace("đ", "d").lower()


def norm_name(name: str | None) -> str:
    """Lower-case ASCII name without legal form, punctuation and filler words, for exact comparison only.

    "LOCKHEED MARTIN CORPORATION" -> "lockheed martin"; "Siemens Aktiengesellschaft" -> "siemens";
    "FNK IT Sp. z o.o." -> "fnk it". A name that would shrink below three letters keeps its legal form ("AB Ltd")."""
    if not name:
        return ""
    s = _fold(name.strip())
    s = re.sub(r"\s*[\\/][a-z]{2,4}[\\/]?\s*$", "", s)        # EDGAR state tags: "WELLS FARGO & COMPANY/MN"
    s = re.sub(r"\((?:[^()]*)\)", " ", s)                            # "(Consortium Leader)", "(publ)"
    s = s.replace("&", " and ").replace("+", " and ")
    s = re.sub(r"(?<=\b[a-z])\.(?=[a-z]\b)", "", s)                 # "s.p.a." -> "spa." ; "u.s." -> "us."
    s = re.sub(r"[^a-z0-9]+", " ", s).strip()
    full = re.sub(r"\s+", " ", s)
    short = _MULTI_RE.sub(" ", full)
    short = " ".join(t for t in short.split() if t not in _SINGLE)
    short = re.sub(r"^and\s+|\s+and$", "", short).strip()
    return short if len(short.replace(" ", "")) >= 3 else full


@dataclass
class CompanyIndex:
    by_norm: dict[str, set[str]] = field(default_factory=dict)
    by_lei: dict[str, str] = field(default_factory=dict)
    info: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def from_rows(cls, rows) -> CompanyIndex:
        idx = cls()
        for r in rows:
            cid = str(r["id"])
            idx.info[cid] = {"id": cid, "slug": r["slug"], "name": r["name"], "country_code": (r.get("country_code") or None)}
            for n in {norm_name(r["name"]), norm_name(r.get("legal_name"))}:
                if n:
                    idx.by_norm.setdefault(n, set()).add(cid)
            if r.get("lei"):
                idx.by_lei[r["lei"].strip().upper()] = cid
        return idx

    @classmethod
    def load(cls, conn) -> CompanyIndex:
        return cls.from_rows(conn.execute(
            "select id::text as id, slug, name, legal_name, country_code, lei from companies where merged_into_id is null").fetchall())

    def named(self, norm: str) -> set[str]:
        return self.by_norm.get(norm, set()) if norm else set()

    def in_country(self, ids: set[str], cc: str | None) -> set[str]:
        return {i for i in ids if cc and self.info[i]["country_code"] == cc}

    def prefixed(self, norm: str) -> set[str]:
        """Companies whose whole normalised name (five letters or more) starts this longer name."""
        toks = norm.split()
        out: set[str] = set()
        for k in range(1, len(toks)):
            head = " ".join(toks[:k])
            if len(head.replace(" ", "")) >= 5:
                out |= self.named(head)
        return out

    def cands(self, ids: set[str]) -> list[dict]:
        return sorted((self.info[i] for i in ids), key=lambda c: (c["name"] or "", c["id"]))[:10]


@dataclass
class Decision:
    status: str                      # matched | ambiguous | unmatched
    company_id: str | None = None
    method: str | None = None
    basis: str | None = None
    reason: str | None = None
    candidates: list[dict] | None = None


def _parent_names(s: dict) -> list[str]:
    names = [p.get("name") for p in (s.get("parents") or []) if p.get("name")]
    if not names and s.get("parent_name"):
        names = [s["parent_name"]]
    out: list[str] = []
    for n in names:
        k = norm_name(n)
        if k and k not in out:
            out.append(k)
    return out


def _leis(s: dict) -> list[str]:
    vals = [s.get("lei")] + list(s.get("identifiers") or [])
    out = []
    for v in vals:
        for tok in re.findall(r"[0-9A-Z]{20}", (v or "").upper()):
            if valid_lei(tok) and tok not in out:
                out.append(tok)
    return out


def decide(s: dict, idx: CompanyIndex) -> Decision:
    """The link of one supplier (a dict with name, name_norm, country_code, parents/parent_name, identifiers, lei, parent_lei)."""
    for lei in _leis(s):
        if lei in idx.by_lei:
            return Decision("matched", idx.by_lei[lei], "lei", lei)
    pl = (s.get("parent_lei") or "").strip().upper()
    if pl and pl in idx.by_lei:
        return Decision("matched", idx.by_lei[pl], "gleif_parent", pl)

    cc = (s.get("country_code") or "").strip().upper() or None
    norm = s.get("name_norm") or norm_name(s.get("name"))
    parents = _parent_names(s)
    pending: Decision | None = None
    if len(parents) == 1:
        ids = idx.named(parents[0])
        if len(ids) == 1:
            return Decision("matched", next(iter(ids)), "parent_name", parents[0])
        local = idx.in_country(ids, cc)
        if len(local) == 1:
            return Decision("matched", next(iter(local)), "parent_name", parents[0])
        if ids:
            pending = Decision("ambiguous", reason="several_companies", basis=parents[0], candidates=idx.cands(ids))
    elif len(parents) > 1:
        ids = set().union(*(idx.named(p) for p in parents))
        pending = Decision("ambiguous", reason="several_parents", basis=" | ".join(parents), candidates=idx.cands(ids))

    ids = idx.named(norm)
    local = idx.in_country(ids, cc)
    if len(local) == 1 and pending is None:
        return Decision("matched", next(iter(local)), "name_country", norm)
    if len(local) == 1:                      # own name unique here, but the parent says otherwise: a person decides
        return Decision("ambiguous", reason=pending.reason, basis=pending.basis,
                        candidates=idx.cands(local | {c["id"] for c in pending.candidates or []}))
    if pending is not None:
        return pending
    if len(local) > 1:
        return Decision("ambiguous", reason="several_companies", basis=norm, candidates=idx.cands(local))
    if ids:
        return Decision("ambiguous", reason="other_country", basis=norm, candidates=idx.cands(ids))
    pre = idx.prefixed(norm)
    if pre:
        return Decision("ambiguous", reason="name_prefix", basis=norm, candidates=idx.cands(pre))
    return Decision("unmatched")


_COLS = ("id, source, name, name_norm, country_code, parent_name, parents, identifiers, lei, parent_lei, company_id::text as company_id, "
         "match_status, match_method, match_reason, gleif_checked_at")


def _changed(row: dict, d: Decision) -> bool:
    cands = [c["id"] for c in (d.candidates or [])]
    old = [c.get("id") for c in (row.get("candidates") or [])] if isinstance(row.get("candidates"), list) else None
    return (row["match_status"], row["company_id"], row["match_method"], row["match_reason"]) != (d.status, d.company_id, d.method, d.reason) \
        or (old is not None and old != cands)


def apply(conn, rows: list[dict], idx: CompanyIndex) -> dict[str, int]:
    """Decide every row, write the changed ones. Returns counts per status."""
    counts: dict[str, int] = {}
    batch = []
    for r in rows:
        d = decide(r, idx)
        counts[d.status] = counts.get(d.status, 0) + 1
        if _changed(r, d):
            batch.append((d.status, d.company_id, d.method, d.basis, d.reason, Jsonb(d.candidates) if d.candidates else None, r["id"]))
    if batch:
        with conn.cursor() as cur:
            cur.executemany(
                """update procurement_suppliers set match_status = %s, company_id = %s, match_method = %s, match_basis = %s,
                          match_reason = %s, candidates = %s, matched_at = now(), updated_at = now() where id = %s""", batch)
    conn.commit()
    counts["changed"] = len(batch)
    return counts


def rematch(conn, pending_only: bool = True, idx: CompanyIndex | None = None) -> dict[str, int]:
    idx = idx or CompanyIndex.load(conn)
    where = "where match_status = 'pending'" if pending_only else ""
    rows = conn.execute(f"select {_COLS}, candidates from procurement_suppliers {where}").fetchall()
    return apply(conn, [dict(r) for r in rows], idx)


def companies_fingerprint(conn) -> str:
    r = conn.execute("select count(*) as n, max(updated_at) as t, count(lei) as l from companies where merged_into_id is null").fetchone()
    return f"{r['n']}|{r['t']}|{r['l']}"


# ───────────────────────── GLEIF: the LEI of a winner and its ultimate parent ─────────────────────────

GLEIF_RECORDS = "https://api.gleif.org/api/v1/lei-records"


def gleif_lookup(http, name: str, cc: str) -> tuple[str | None, str | None]:
    """(LEI, ultimate parent LEI) of the one LEI record with exactly this legal name in this country; (None, None) if
    there is none or more than one."""
    name = re.sub(r"[\s,;:.\-]+$", "", name.strip())   # "... SPÓŁKA AKCYJNA," as some notices write it
    r = http.get(GLEIF_RECORDS, params={"filter[entity.legalName]": name, "filter[entity.legalAddress.country]": cc, "page[size]": 5})
    data = r.json().get("data") or []
    if len(data) != 1:
        return None, None
    lei = data[0].get("id") or (data[0].get("attributes") or {}).get("lei")
    if not lei:
        return None, None
    rel = ((data[0].get("relationships") or {}).get("ultimate-parent") or {}).get("links") or {}
    url = rel.get("lei-record") or f"{GLEIF_RECORDS}/{lei}/ultimate-parent"
    try:
        p = http.get(url)
        parent = (p.json().get("data") or {}).get("id")
    except Exception as e:  # noqa: BLE001 - no reported parent answers 404
        if getattr(getattr(e, "response", None), "status_code", None) != 404:
            raise
        parent = None
    return lei, parent


def gleif_step(conn, http, idx: CompanyIndex, limit: int, deadline: float | None = None, clock=None) -> dict[str, int]:
    """Ask GLEIF for ambiguous suppliers that a parent LEI could decide (another country, a longer name); bounded per run."""
    import time
    clock = clock or time.monotonic
    rows = conn.execute(
        f"""select {_COLS}, candidates from procurement_suppliers
            where match_status = 'ambiguous' and match_reason in ('other_country', 'name_prefix') and gleif_checked_at is null
              and country_code is not null
            order by (select count(*) from procurement_awards a where a.supplier_id = procurement_suppliers.id) desc limit %s""",
        (limit,)).fetchall()
    asked = found = 0
    done = []
    for r in rows:
        if deadline is not None and clock() > deadline:
            break
        try:
            lei, parent = gleif_lookup(http, r["name"], r["country_code"])
        except Exception as e:  # noqa: BLE001 - one bad answer must not stop the run
            status = getattr(getattr(e, "response", None), "status_code", None)
            print(f"  gleif failed for supplier {r['id']}: {type(e).__name__} {status or ''}")
            if status and 400 <= status < 500 and status != 429:   # GLEIF rejects this name: do not ask again every week
                conn.execute("update procurement_suppliers set gleif_checked_at = now() where id = %s", (r["id"],))
            continue
        asked += 1
        found += bool(lei)
        conn.execute("update procurement_suppliers set lei = coalesce(%s, lei), parent_lei = %s, gleif_checked_at = now() where id = %s",
                     (lei, parent, r["id"]))
        done.append({**dict(r), "lei": lei or r["lei"], "parent_lei": parent})
    conn.commit()
    counts = apply(conn, done, idx) if done else {}
    return {"gleif_asked": asked, "gleif_lei": found, "gleif_matched": counts.get("matched", 0)}
