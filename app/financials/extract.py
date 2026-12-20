"""ESEF financial extraction.

    .venv/bin/python -m app.financials.extract              # all ESEF filings: phase A (network) + phase B (local)
    .venv/bin/python -m app.financials.extract --local      # phase B only (re-standardise from stored facts)

Phase A, per filing: fetch the extension taxonomy from the ESEF package with HTTP Range requests (cached),
store primary-statement roles + lines (issuer labels, order, depth), ESEF anchors, and every fact from the
filings.xbrl.org xBRL-JSON (converted by filings.xbrl.org; no XBRL processor runs here) incl. extensions and dimensions.
Phase B, per company: map facts to the standardised template (core + IFRS auto items + anchored extensions +
calculation fallback), classify periods (FY/H1/H2/Q1-Q4/9M), keep first-reported values and revisions
(point in time), compute derived items, run QC.
"""
import json
import re
import sys
import uuid
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from psycopg.types.json import Jsonb

from app.db import connect
from app.financials import linkbase as lb
from app.financials.remotezip import fetch_members, get_json
from app.financials.template import CONCEPT_TO_CORE, CORE, DERIVED, MAPPING_VERSION, auto_code, unit_kind

FXO = "https://filings.xbrl.org"
ROOT = Path(__file__).resolve().parents[2]
OBJECTS = ROOT / "data" / "objects"
PKG_CACHE = OBJECTS / "esef-packages"
JSON_CACHE = OBJECTS / "xbrl-json"
WANT = re.compile(r"(\.xsd|_(pre|cal|def|lab)[^/]*\.xml)$", re.I)


# ───────────────────────── IFRS standard labels ─────────────────────────
_IFRS_LABELS: dict[str, str] | None = None


def ifrs_labels() -> dict[str, str]:
    global _IFRS_LABELS
    if _IFRS_LABELS is None:
        out: dict[str, str] = {}
        for f in sorted((OBJECTS / "ifrs-labels").glob("lab_full_ifrs-en_*.xml")):  # newer files overwrite older
            tx = lb.parse_members({f.name: f.read_bytes()})
            for q, slot in tx.labels.items():
                text = slot.get("label") or slot.get("terseLabel")
                if text:
                    out[q] = text
        _IFRS_LABELS = out
    return _IFRS_LABELS


def std_label(q: str) -> str:
    return ifrs_labels().get(q) or lb.humanize(q)


# ───────────────────────── phase A ─────────────────────────
def package_members(fxo_id: str, package_url: str | None = None) -> dict[str, bytes]:
    d = PKG_CACHE / fxo_id
    if d.exists() and any(p.name != "_calc.json" for p in d.iterdir()):  # only _calc.json left: cache was dropped (app.storage)
        return {p.name: p.read_bytes() for p in d.iterdir() if p.is_file()}
    if package_url is None:  # URL not stored yet: ask the filings.xbrl.org API
        meta = get_json(f"{FXO}/api/filings?filter%5Bfxo_id%5D={fxo_id}")
        items = meta.get("data") or []
        if not items:
            return {}
        package_url = items[0]["attributes"]["package_url"]
    url = FXO + package_url
    members = fetch_members(url, lambda n: bool(WANT.search(n)) and "/reports/" not in n.lower() and "/meta-inf/" not in n.lower())
    d.mkdir(parents=True, exist_ok=True)
    for name, data in members.items():
        (d / Path(name).name).write_bytes(data)
    return {Path(n).name: v for n, v in members.items()}


def json_facts(fxo_id: str, json_url: str | None = None) -> dict:
    p = JSON_CACHE / f"{fxo_id}.json"
    if p.exists():
        return json.loads(p.read_text())
    if json_url is None:
        meta = get_json(f"{FXO}/api/filings?filter%5Bfxo_id%5D={fxo_id}")
        json_url = meta["data"][0]["attributes"]["json_url"]
    doc = get_json(FXO + json_url)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc))
    return doc


def parse_period(p: str) -> tuple[date | None, date, bool]:
    """xBRL-JSON period: 'start/end' with exclusive end at midnight, or an instant (midnight = end of previous day)."""
    if "/" in p:
        a, b = p.split("/")
        end = date.fromisoformat(b[:10])
        return date.fromisoformat(a[:10]), (end - timedelta(days=1)) if "T00:00:00" in b or len(b) == 10 else end, False
    d = date.fromisoformat(p[:10])
    return None, (d - timedelta(days=1)) if "T00:00:00" in p else d, True


def phase_a(conn, f: dict) -> tuple[int, int]:
    fid = f["id"]
    urls = conn.execute("select package_url, json_url from fxo_filing_meta where filing_id = %s", (fid,)).fetchone() or {}
    members = package_members(f["source_filing_id"], urls.get("package_url"))
    tx = lb.parse_members(members) if members else lb.Taxonomy()
    conn.execute("delete from statement_roles where filing_id = %s", (fid,))
    conn.execute("delete from concept_anchors where filing_id = %s", (fid,))
    roles_done, seen_titles = 0, {}
    for sort, (role, definition) in enumerate(sorted(tx.roles.items(), key=lambda kv: kv[1])):
        lines = lb.tree(tx, role)
        st = lb.classify_role(definition, {q for q, _d, _p in lines if q})
        if st == "OTHER":
            continue
        if not lines:
            continue
        if definition in seen_titles and seen_titles[definition] >= len(lines):
            continue
        seen_titles[definition] = len(lines)
        rid = conn.execute(
            "insert into statement_roles (filing_id, role_uri, statement, title, sort_order) values (%s,%s,%s,%s,%s) returning id",
            (fid, role, st, re.sub(r"^\[\d+\]\s*", "", definition).replace(" (Statement)", ""), sort),
        ).fetchone()["id"]
        rows = []
        for order, (q, depth, pref) in enumerate(lines):
            if not q or ":" not in q:
                continue
            tax, local = q.split(":", 1)
            label = lb.label_for(tx, q, pref) or (std_label(q) if tax == "ifrs-full" else lb.humanize(q))
            abstract = q in tx.abstract or local.endswith(("Abstract", "LineItems", "Table", "Axis", "Member"))
            prefr = (pref or "").rsplit("/", 1)[-1]
            rows.append((rid, order, tax, local, label[:500], depth, abstract, prefr in lb.TOTAL_ROLES or prefr == "totalLabel",
                         prefr.startswith("negated")))
        with conn.cursor() as cur:
            cur.executemany(
                """insert into statement_lines (role_id, line_order, taxonomy, concept, label, depth, is_abstract, is_total, negated)
                   values (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", rows)
        roles_done += 1
    anchors = {(n.split(":", 1)[0], n.split(":", 1)[1], w.split(":", 1)[0], w.split(":", 1)[1])
               for n, w in tx.anchors if ":" in n and ":" in w}
    with conn.cursor() as cur:
        cur.executemany("insert into concept_anchors values (%s,%s,%s,%s,%s) on conflict do nothing",
                        [(fid, *a) for a in anchors])
    # every fact (extensions and dimensions included)
    doc = json_facts(f["source_filing_id"], urls.get("json_url"))
    conn.execute("delete from xbrl_facts where filing_id = %s", (fid,))
    rows = []
    for fact in doc.get("facts", {}).values():
        dims = fact.get("dimensions", {})
        concept = dims.get("concept")
        if not concept or ":" not in concept or "period" not in dims:
            continue
        try:
            value = float(fact["value"])
        except (TypeError, ValueError, KeyError):
            continue  # text blocks and booleans are not numeric facts
        if abs(value) >= 1e30:
            continue
        start, end, instant = parse_period(dims["period"])
        extra = {k: v for k, v in dims.items() if k not in ("concept", "entity", "period", "unit", "language")}
        unit = (dims.get("unit") or "").replace("iso4217:", "").replace("xbrli:", "")
        tax, local = concept.split(":", 1)
        dec = fact.get("decimals")
        rows.append((fid, f["company_id"], tax, local, start, end, instant, Jsonb(extra), unit[:40], value,
                     int(dec) if isinstance(dec, (int, float)) or (isinstance(dec, str) and re.fullmatch(r"-?\d+", dec)) else None,
                     tax != "ifrs-full"))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into xbrl_facts (filing_id, company_id, taxonomy, concept, period_start, period_end, instant,
                                       dimensions, unit, value, decimals, is_extension)
               values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", rows)
    # calculation relationships are kept in memory per run (phase B), stored here for re-use
    cal = [(p, c, w) for arcs in tx.calculation.values() for p, c, w in arcs if p and c]
    (PKG_CACHE / f["source_filing_id"] / "_calc.json").parent.mkdir(parents=True, exist_ok=True)
    (PKG_CACHE / f["source_filing_id"] / "_calc.json").write_text(json.dumps(cal))
    return roles_done, len(rows)


# ───────────────────────── phase B ─────────────────────────
def classify(start: date | None, end: date, fy_end: tuple[int, int], ar_end: date | None = None) -> tuple[int, str] | None:
    """(fiscal_year, fiscal_period) for a fact period, relative to the company's fiscal year end (month, day).

    `ar_end`: period end of the annual report being read; its own period counts as FY even when the fiscal year
    is shortened or extended (change of year end, first year after listing)."""
    if ar_end is not None and end == ar_end:
        if start is None:
            return end.year, "FY"
        if 150 <= (end - start).days + 1 <= 400:
            return end.year, "FY"
    m, d = fy_end
    fy_year = end.year if (end.month, end.day) <= (m, d) else end.year + 1
    try:
        fy_end_date = date(fy_year, m, d)
    except ValueError:
        fy_end_date = date(fy_year, m, 28)
    fy_start = date(fy_year - 1, m, d) + timedelta(days=1) if (m, d) != (2, 29) else date(fy_year - 1, 3, 1)
    months_in = round(((end - fy_start).days + 1) / 30.44)
    if start is None:  # instant
        if abs((end - fy_end_date).days) <= 3:
            return fy_year, "FY"
        q = {3: "Q1", 6: "H1", 9: "Q3"}.get(months_in)
        return (fy_year, q) if q else None
    days = (end - start).days + 1
    if 330 <= days <= 380 and abs((end - fy_end_date).days) <= 7:
        return fy_year, "FY"
    if 170 <= days <= 195:
        return (fy_year, "H1") if months_in == 6 else ((fy_year, "H2") if months_in >= 11 else None)
    if 260 <= days <= 285 and months_in == 9:
        return fy_year, "9M"
    if 80 <= days <= 100:
        q = {3: "Q1", 6: "Q2", 9: "Q3", 12: "Q4"}.get(months_in)
        return (fy_year, q) if q else None
    return None


def safe_eval(expr: str, vals: dict[str, float]) -> float | None:
    def coalesce(*xs):
        return next((x for x in xs if x is not None), None)
    names = set(re.findall(r"[a-z_][a-z0-9_]*", expr)) - {"coalesce"}
    env = {n: vals.get(n) for n in names}
    try:
        return eval(expr, {"__builtins__": {}}, {"coalesce": coalesce, **env})  # noqa: S307 - expressions are constants in template.py
    except TypeError:
        return None


def ensure_template(conn) -> None:
    """Core + derived definitions (idempotent). Auto items are added on demand in phase B."""
    for code, label, st, depth, parent, uk, concepts in CORE:
        conn.execute(
            """insert into line_item_definitions (code, name, statement, depth, sort_order, concept, unit_kind, is_core, description)
               values (%s,%s,%s,%s,%s,%s,%s,true,%s)
               on conflict (code) do update set name = excluded.name, statement = excluded.statement, depth = excluded.depth,
                 sort_order = excluded.sort_order, concept = excluded.concept, unit_kind = excluded.unit_kind, is_core = true""",
            (code, label, st, depth, CORE.index(next(c for c in CORE if c[0] == code)) * 10, "ifrs-full:" + concepts[0], uk,
             "Mapped from: " + ", ".join("ifrs-full:" + c for c in concepts)),
        )
        for prio, c in enumerate(concepts):
            conn.execute(
                """insert into concept_mappings (taxonomy, concept, line_item_code, priority, mapping_version, note)
                   values ('ifrs-full', %s, %s, %s, %s, 'core') on conflict do nothing""", (c, code, prio * 10, MAPPING_VERSION))
    for code, label, st, depth, parent, uk, concepts in CORE:
        if parent:
            conn.execute("update line_item_definitions set parent_code = %s where code = %s", (parent, code))
    for i, (code, label, st, expr) in enumerate(DERIVED):
        conn.execute(
            """insert into line_item_definitions (code, name, statement, depth, sort_order, unit_kind, is_derived, is_core, description)
               values (%s,%s,%s,0,%s,'monetary',true,true,%s)
               on conflict (code) do update set name = excluded.name, statement = excluded.statement, description = excluded.description,
                 is_derived = true, is_core = true""",
            (code, label, st, 5000 + i, "Formula: " + expr))


CONSOLIDATION_AXIS = "ifrs-full:ConsolidatedAndSeparateFinancialStatementsAxis"
_CONSOLIDATION_RANK = {"": 0, "ifrs-full:ConsolidatedMember": 1, "ifrs-full:SeparateMember": 2}


def _entity_level_facts(conn, filing_id, period_end) -> list[dict]:
    """Facts for the reporting entity as a whole: undimensioned facts, else facts whose only dimension is the
    consolidated/separate axis. Entities that publish only separate (non-consolidated) IFRS statements tag every
    fact with SeparateMember, and some groups tag ConsolidatedMember explicitly; without this fallback they get no
    standardised figures at all. Preference per concept and period: undimensioned > consolidated > separate."""
    rows = conn.execute(
        """select id, taxonomy, concept, period_start, period_end, instant, unit, value,
                  coalesce(dimensions ->> %s, '') as consolidation
           from xbrl_facts where filing_id = %s and period_end <= %s
             and (dimensions = '{}'::jsonb
                  or (dimensions ? %s and (select count(*) from jsonb_object_keys(dimensions)) = 1))
           order by taxonomy desc, concept, period_end, period_start nulls first, unit, id""",
        (CONSOLIDATION_AXIS, filing_id, period_end, CONSOLIDATION_AXIS)).fetchall()
    def key(r):
        return r["taxonomy"], r["concept"], r["period_start"], r["period_end"], r["unit"]
    plain = [r for r in rows if r["consolidation"] == ""]   # unchanged behaviour: every undimensioned fact, in order
    have = {key(r) for r in plain}
    fill: dict[tuple, dict] = {}
    for r in rows:
        rank = _CONSOLIDATION_RANK.get(r["consolidation"])
        if not rank or key(r) in have:
            continue
        if key(r) not in fill or rank < _CONSOLIDATION_RANK[fill[key(r)]["consolidation"]]:
            fill[key(r)] = r
    return plain + list(fill.values())


def choose_anchors(anchors: list[dict]) -> dict[tuple[str, str], str]:
    """(filing, extension concept) -> its wider IFRS concept. An extension anchored to several takes the one with a core line
    item, else the first by name: the choice must not depend on the order of the rows (Iberdrola's debt changed with every
    run). Pure."""
    out: dict[tuple[str, str], str] = {}
    for a in sorted(anchors, key=lambda a: (str(a["filing_id"]), a["narrower"], a["wider"] not in CONCEPT_TO_CORE, a["wider"])):
        out.setdefault((str(a["filing_id"]), a["narrower"]), a["wider"])
    return out


def annual_types(spans: list[tuple]) -> dict:
    """(filing id, period end, stored type, longest reported duration ending there, its start) per filing -> {filing id: type}
    for filings whose stored type the facts contradict. A 12-month duration makes an annual report (AR). A shorter one
    stored as AR is an interim report when the same year start also has a 12-month duration, or when shorter reports end
    on that day in two years or more (Novo Nordisk: nine-month reports stored as annual). Shortened fiscal years stay AR. Pure."""
    full_starts = {start for _i, _e, _t, days, start in spans if days and 330 <= days <= 380}
    short_days = Counter((e.month, e.day) for _i, e, _t, days, _s in spans if days and days < 330)
    out = {}
    for fid, end, typ, days, start in spans:
        if not days:
            continue
        if 330 <= days <= 380 and typ == "IR":
            out[fid] = "AR"
        elif days < 330 and typ == "AR" and full_starts and (start in full_starts or short_days[(end.month, end.day)] >= 2):
            out[fid] = "IR"
    return out


def retype(conn, filings: list[dict]) -> None:
    """Correct the type of the company's ESEF filings from the reported period lengths (annual_types), in the list and stored."""
    by_id = {f["id"]: f for f in filings}
    spans = []
    for r in conn.execute(
            """select distinct on (x.filing_id) x.filing_id, (x.period_end - x.period_start)::int + 1 as days, x.period_start
               from xbrl_facts x join filings f on f.id = x.filing_id
               where x.filing_id = any(%s) and x.period_end = f.period_end and x.period_start is not null and x.dimensions = '{}'::jsonb
                 and x.concept in ('Revenue', 'ProfitLoss', 'ProfitLossBeforeTax', 'ProfitLossAttributableToOwnersOfParent')
               order by x.filing_id, x.period_start""", (list(by_id),)).fetchall():
        f = by_id[r["filing_id"]]
        spans.append((f["id"], f["period_end"], f["type_code"], r["days"], r["period_start"]))
    for fid, typ in annual_types(spans).items():
        f = by_id[fid]
        f["type_code"] = typ
        title = (f"Annual financial report {f['period_end'].year} (ESEF)" if typ == "AR"
                 else f"Interim financial report, period ended {f['period_end']} (ESEF)")
        conn.execute(
            """update filings set filing_type_id = (select id from filing_types where code = %s), type_confidence = 0.98,
                      type_method = 'rule', title = %s, fiscal_period = %s where id = %s""",
            (typ, title, "FY" if typ == "AR" else None, fid))


def phase_b(conn, company_id: str) -> dict:
    filings = conn.execute(
        """select f.id, f.period_end, f.released_at, t.code as type_code from filings f
           join sources s on s.id = f.source_id left join filing_types t on t.id = f.filing_type_id
           where f.company_id = %s and s.key = 'xbrl_org_esef' order by f.released_at, f.id""", (company_id,)).fetchall()
    if not filings:
        return {}
    retype(conn, filings)
    ann = [f["period_end"] for f in filings if f["type_code"] == "AR"]
    mmdd = Counter((d.month, d.day) for d in ann).most_common(1)[0][0] if ann else (12, 31)
    # statement + parent + order of every ifrs concept as presented by this issuer (majority over its filings)
    pres = conn.execute(
        """select l.taxonomy, l.concept, r.statement, l.depth, l.line_order from statement_lines l
           join statement_roles r on r.id = l.role_id join filings f on f.id = r.filing_id
           where f.company_id = %s and not l.is_abstract""", (company_id,)).fetchall()
    stmt_vote: dict[str, Counter] = defaultdict(Counter)
    order_of: dict[str, list[int]] = defaultdict(list)
    for p in pres:
        q = f"{p['taxonomy']}:{p['concept']}"
        stmt_vote[q][p["statement"]] += 1
        order_of[q].append(p["line_order"])
    anchors = conn.execute(
        """select a.taxonomy || ':' || a.concept as narrower, a.wider_concept as wider, a.filing_id from concept_anchors a
           join filings f on f.id = a.filing_id where f.company_id = %s and a.wider_taxonomy = 'ifrs-full'""", (company_id,)).fetchall()
    anchor_map = choose_anchors(anchors)

    # only this step's own values: SEC, register and issuer iXBRL values of the company are not rewritten here
    conn.execute(
        """delete from financial_values where company_id = %s and (method like 'xbrl%%' or method = 'derived')
           and source_filing_id = any(%s)""", (company_id, [f["id"] for f in filings]))
    current: dict[tuple[str, int, str], dict] = {}      # (code, fy, fp) -> current row (dict)
    rows_out: list[dict] = []
    existing_codes = {r["code"] for r in conn.execute("select code from line_item_definitions").fetchall()}
    new_defs: dict[str, tuple] = {}

    for f in filings:
        fid = str(f["id"])
        facts = _entity_level_facts(conn, f["id"], f["period_end"])
        # pick one value per (code, period) for this filing
        best: dict[tuple[str, int, str], tuple[int, dict, str]] = {}
        wider_reported: set[tuple[str, int, str]] = set()
        for x in facts:
            if x["taxonomy"] == "ifrs-full":
                wider_reported.add((x["concept"], x["period_start"] or x["period_end"], x["period_end"]))
        calc_children: dict[str, list[tuple[str, float]]] = defaultdict(list)
        ar_end = f["period_end"] if f["type_code"] == "AR" else None
        for x in facts:
            per = classify(x["period_start"], x["period_end"], mmdd, ar_end)
            if not per:
                continue
            fy, fp = per
            q = f"{x['taxonomy']}:{x['concept']}"
            method, prio = "xbrl", 0
            if x["taxonomy"] == "ifrs-full":
                if x["concept"] in CONCEPT_TO_CORE:
                    code, prio = CONCEPT_TO_CORE[x["concept"]]
                else:
                    code = auto_code(x["concept"])
                    if code not in existing_codes and code not in new_defs:
                        votes = stmt_vote.get(q)
                        st = votes.most_common(1)[0][0] if votes else "SUP"
                        st = st if st in ("IS", "BS", "CF", "CI", "EQ") else "SUP"
                        pos = sorted(order_of.get(q, [9999]))[len(order_of.get(q, [9999])) // 2]
                        new_defs[code] = (code, std_label(q)[:200], st, pos, q, unit_kind(x["unit"]))
            else:
                wider = anchor_map.get((fid, q))
                if not wider or (wider, x["period_start"] or x["period_end"], x["period_end"]) in wider_reported:
                    continue  # extension without an anchor, or the wider IFRS concept is reported itself
                code = CONCEPT_TO_CORE.get(wider, (auto_code(wider), 0))[0]
                if code not in existing_codes and code not in new_defs and wider not in CONCEPT_TO_CORE:
                    new_defs[code] = (code, std_label("ifrs-full:" + wider)[:200], "SUP", 9999, "ifrs-full:" + wider, unit_kind(x["unit"]))
                method, prio = "xbrl_anchor", 50
            key = (code, fy, fp)
            if key in best and best[key][0] <= prio:
                continue
            best[key] = (prio, x, method)
        # calculation fallback: an IFRS total the issuer did not tag, summed from its calculation children
        calc_path = PKG_CACHE / str(conn.execute("select source_filing_id from filings where id = %s", (f["id"],)).fetchone()["source_filing_id"]) / "_calc.json"
        if calc_path.exists():
            kids: dict[str, list[tuple[str, float]]] = defaultdict(list)
            for parent, child, w in json.loads(calc_path.read_text()):
                if (child, w) not in kids[parent]:
                    kids[parent].append((child, w))
            by_q_period: dict[tuple[str, date | None, date], dict] = {}
            for x in facts:
                by_q_period[(f"{x['taxonomy']}:{x['concept']}", x["period_start"], x["period_end"])] = x
            periods = {(x["period_start"], x["period_end"]) for x in facts}
            for parent, children in kids.items():
                if not parent.startswith("ifrs-full:") or len(children) < 2:
                    continue
                local = parent.split(":", 1)[1]
                code = CONCEPT_TO_CORE.get(local, (auto_code(local), 0))[0]
                for ps, pe in periods:
                    per = classify(ps, pe, mmdd, ar_end)
                    if not per or (code, *per) in best or (parent, ps, pe) in by_q_period:
                        continue
                    vals = [by_q_period.get((c, ps, pe)) for c, _w in children]
                    if any(v is None for v in vals):
                        continue
                    total = sum(float(v["value"]) * w for v, (_c, w) in zip(vals, children, strict=True))
                    synthetic = dict(vals[0])
                    synthetic.update({"id": None, "value": total, "taxonomy": "ifrs-full", "concept": local})
                    best[(code, *per)] = (60, synthetic, "xbrl_calc")
                    if code not in existing_codes and code not in new_defs and local not in CONCEPT_TO_CORE:
                        new_defs[code] = (code, std_label(parent)[:200], "SUP", 9999, parent, unit_kind(vals[0]["unit"]))
        # write: first reported vs revision (point in time)
        for (code, fy, fp), (_prio, x, method) in best.items():
            prev = current.get((code, fy, fp))
            val = float(x["value"])
            if prev is not None:
                if abs(prev["value"] - val) <= max(0.5, abs(val) * 1e-6):
                    continue  # comparative repeats the first-reported value
                prev["known_to"] = f["released_at"]
            row = {"company_id": company_id, "code": code, "fy": fy, "fp": fp, "period_start": x["period_start"],
                   "period_end": x["period_end"], "value": val, "currency": (x["unit"] or "")[:3] if unit_kind(x["unit"]) == "monetary" else "N/A",
                   "filing": f["id"], "fact": x["id"], "method": method, "known_from": f["released_at"], "known_to": None,
                   "restated": prev is not None, "conf": {"xbrl": 1.0, "xbrl_calc": 0.9}.get(method, 0.8)}
            current[(code, fy, fp)] = row
            rows_out.append(row)

    # register auto definitions
    for code, label, st, pos, q, uk in new_defs.values():
        conn.execute(
            """insert into line_item_definitions (code, name, statement, depth, sort_order, concept, unit_kind, description)
               values (%s,%s,%s,1,%s,%s,%s,%s) on conflict (code) do nothing""",
            (code, label, st, 1000 + pos, q, uk, f"IFRS concept {q}"))
        conn.execute(
            """insert into concept_mappings (taxonomy, concept, line_item_code, priority, mapping_version, note)
               values ('ifrs-full', %s, %s, 0, %s, 'auto') on conflict do nothing""", (q.split(":", 1)[1], code, MAPPING_VERSION))

    # derived items on current values per period
    by_period: dict[tuple[int, str], dict[str, dict]] = defaultdict(dict)
    for (code, fy, fp), r in current.items():
        by_period[(fy, fp)][code] = r
    for (fy, fp), items in by_period.items():
        vals = {c: r["value"] for c, r in items.items() if r["currency"] != "N/A"}
        anyrow = next(iter(items.values()))
        for code, _label, st, expr in DERIVED:
            if code in items:
                continue
            v = safe_eval(expr, vals)
            if v is None:
                continue
            row = {"company_id": company_id, "code": code, "fy": fy, "fp": fp, "period_start": anyrow["period_start"] if st != "BS" else None,
                   "period_end": anyrow["period_end"], "value": float(v), "currency": anyrow["currency"] if anyrow["currency"] != "N/A" else "EUR",
                   "filing": anyrow["filing"], "fact": None, "method": "derived", "known_from": anyrow["known_from"], "known_to": None,
                   "restated": False, "conf": 1.0}
            # currency from a monetary row
            mon = next((r for r in items.values() if r["currency"] != "N/A"), None)
            if mon:
                row["currency"] = mon["currency"]
            current[(code, fy, fp)] = row
            rows_out.append(row)

    # ESEF is the home report: its values replace current values of other sources (PDF table, SEC)
    from app import basis
    basis.yield_to_home(conn, company_id, list(current))
    with conn.cursor() as cur:
        cur.executemany(
            """insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_start, period_end, value, currency,
                                             accounting_standard, source_filing_id, source_fact_id, method, mapping_version, is_restated,
                                             known_from, known_to, confidence)
               values (%s,%s,%s,%s,%s,%s,%s,%s,'ifrs',%s,%s,%s,%s,%s,%s,%s,%s)""",
            [(r["company_id"], r["code"], r["fy"], r["fp"], r["period_start"], r["period_end"], r["value"], r["currency"] or "N/A",
              r["filing"], r["fact"], r["method"], MAPPING_VERSION, r["restated"], r["known_from"], r["known_to"], r["conf"])
             for r in rows_out])
    basis.apply(conn, company_id)
    # map statement lines to line items (for the as-reported view)
    conn.execute(
        """update statement_lines l set line_item_code = m.line_item_code
           from concept_mappings m, statement_roles r, filings f
           where r.id = l.role_id and f.id = r.filing_id and f.company_id = %s
             and l.taxonomy = m.taxonomy and l.concept = m.concept and m.mapping_version = %s""", (company_id, MAPPING_VERSION))
    fy_items = Counter((r["fy"], r["fp"]) for r in current.values())
    return {"values": len(rows_out), "revisions": sum(1 for r in rows_out if r["restated"]),
            "fy_items": {k: v for k, v in fy_items.items() if k[1] == "FY"}, "periods": sorted({k[1] for k in fy_items})}


ESEF_SCOPE = """source_filing_id in (select f.id from filings f join sources s on s.id = f.source_id where s.key = 'xbrl_org_esef')"""


def run_qc(conn, company_id=None, source_keys: tuple[str, ...] = ("xbrl_org_esef",)) -> int:
    """Plausibility checks on current values of the given sources (default: ESEF only; PDF tables run their own QC);
    flags are shown, never corrected. Owns all four app.qc flags on its scope; other flags on those rows stay.

    With company_id, only that company is checked: the queue worker calls it after every filing, so values extracted by
    workers are never left 'unchecked'. Without it, every value of those sources is re-checked (batch runs).
    app.markets passes its registry sources (EDINET, OpenDART, Companies House)."""
    if tuple(source_keys) == ("xbrl_org_esef",):
        scope = ESEF_SCOPE
    else:
        keys = ", ".join("'" + k.replace("'", "") + "'" for k in source_keys)  # internal constants, quoted defensively
        scope = ("source_filing_id in (select f.id from filings f join sources s on s.id = f.source_id "
                 f"where s.key in ({keys}))")
    if company_id is not None:
        scope += f" and company_id = '{uuid.UUID(str(company_id))}'"  # validated UUID, safe to inline
    from app import qc

    return qc.run(conn, scope, flags=qc.ALL_FLAGS)["flagged"]


def process_filing(filing_id: str, *, restandardise: bool = True) -> dict:
    """Process ONE ESEF filing: fetch its package lazily (cached), store statements + facts, re-standardise its company.

    Idempotent (deletes and rewrites this filing's rows; standardised values of the company are rebuilt) and safe to call
    from a queue worker: it opens its own connection and commits at the end. Raises on hard failures so the queue can retry.
    """
    with connect() as conn:
        ensure_template(conn)
        f = conn.execute(
            """select f.id, f.company_id, f.source_filing_id from filings f join sources s on s.id = f.source_id
               where f.id = %s and s.key = 'xbrl_org_esef'""", (filing_id,)).fetchone()
        if not f:
            raise ValueError(f"not an ESEF filing: {filing_id}")
        roles, facts = phase_a(conn, f)
        conn.commit()
        stats = phase_b(conn, str(f["company_id"])) if restandardise else {}
        if restandardise:
            run_qc(conn, f["company_id"])
        conn.commit()
    return {"filing_id": str(filing_id), "statements": roles, "facts": facts, "values": stats.get("values", 0)}


def _select(conn, args: dict) -> list[dict]:
    """Filings to process. Default (no option): only filings without extracted facts, at most 50."""
    q = """select f.id, f.company_id, f.source_filing_id from filings f join sources s on s.id = f.source_id
           join companies c on c.id = f.company_id where s.key = 'xbrl_org_esef'"""
    params: list = []
    if args.get("company"):
        q += " and (c.lei = %s or c.slug = %s or c.id::text = %s)"
        params += [args["company"]] * 3
    if args.get("only_missing", True) and not args.get("all"):
        q += " and not exists (select 1 from xbrl_facts x where x.filing_id = f.id)"
    q += " order by f.company_id, f.period_end"
    limit = args.get("limit")
    if limit is None and not args.get("all") and not args.get("company"):
        limit = 50
    if limit:
        q += f" limit {int(limit)}"
    return conn.execute(q, params).fetchall()


USAGE = """python -m app.financials [--company=<lei|slug|id>] [--limit=N] [--only-missing] [--all] [--local] [--filing=<id>]
  default: only filings without extracted facts, at most 50   --all: every ESEF filing (no limit)
  --local: skip downloads, re-standardise companies from stored facts   --filing: one filing (same as process_filing)"""


def main() -> None:
    argv = sys.argv[1:]
    if any(a in ("-h", "--help") for a in argv):
        print(USAGE)
        return
    opt = {a.split("=", 1)[0].lstrip("-").replace("-", "_"): (a.split("=", 1)[1] if "=" in a else True) for a in argv}
    if opt.get("lei"):
        opt["company"] = opt["lei"]
    if opt.get("filing"):
        print(process_filing(opt["filing"]))
        return
    args = {"company": opt.get("company"), "limit": int(opt["limit"]) if opt.get("limit") else None,
            "all": bool(opt.get("all")), "only_missing": bool(opt.get("only_missing", not opt.get("all") and not opt.get("company")))}
    local = bool(opt.get("local"))
    with connect() as conn:
        ensure_template(conn)
        conn.commit()
        if local:
            args = {**args, "only_missing": False}
        filings = _select(conn, args)
        if not local:
            for i, f in enumerate(filings, 1):
                try:
                    roles, facts = phase_a(conn, f)
                    conn.commit()
                    print(f"[A {i}/{len(filings)}] {f['source_filing_id']}: {roles} statements, {facts} facts", flush=True)
                except Exception as e:  # one broken package must not stop the run
                    conn.rollback()
                    print(f"[A {i}/{len(filings)}] {f['source_filing_id']}: FAILED {e.__class__.__name__}: {e}", flush=True)
        for cid in sorted({str(f["company_id"]) for f in filings}):
            name = conn.execute("select name from companies where id = %s", (cid,)).fetchone()["name"]
            stats = phase_b(conn, cid)
            conn.commit()
            fy = stats.get("fy_items", {})
            latest = max(fy) if fy else None
            print(f"[B] {name}: {stats.get('values', 0)} values, {stats.get('revisions', 0)} revisions, periods {stats.get('periods')}, "
                  f"latest FY items {fy.get(latest) if latest else 0} ({latest[0] if latest else '-'})", flush=True)
        print(f"QC flags: {run_qc(conn)}")
        conn.commit()


if __name__ == "__main__":
    main()
