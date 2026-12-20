"""Comparable companies: few good ones with a reason each, or none.

A peer shares the finest usable OICS class (three levels, at least industry), is of similar size and earns a similar margin. Where
both companies have a business profile (app.valuation.profiles: the passages of their reports that say what they do), the
similarity of the profiles breaks ties, and a company whose profile is very close (TEXT_MIN, far above the top percent of all
pairs) is a candidate even in another class: a class can be wrong or too narrow, a business described in the same words rarely
is. A company that is classified only by sector is first narrowed down by the words of its own reports; when that is not clear
and no profile is close, there are no peers."""
from __future__ import annotations

import math

from app.valuation import loaders

MAX_PEERS = 8
MIN_FOR_MULTIPLE = 4
SIZE = 12.0          # up to twelve times larger or smaller
MARGIN = 0.12        # EBIT margin within 12 points, or within half of the margin for very profitable companies
WIDE = 40.0          # size limit when the narrow one leaves fewer than four (the largest company of a branch has no neighbour)
TEXT_MIN = 0.55      # profile similarity for a peer from another class of the same sector; 1 % of all pairs lie above 0.33
# measured (2026-12-05): Biogen-Vertex 0.80, Applied Materials-Lam Research 0.74, ServiceNow-Workday 0.70, Charter-AT&T 0.67;
# false friends lie as high (AbbVie-CSX 0.66, Cintas-Citigroup 0.54) but in another sector, so the sector must match
TEXT_MAX = 12        # nearest profiles looked at


def refine_class(conn, cid: str, code: str) -> tuple[str, str | None]:
    """(code, note). A code with fewer than three levels is narrowed by the words of the company's reports when one class is clear."""
    if not code or code.count(".") >= 2:
        return code, None
    nodes = conn.execute("select code, name, aliases from oics_nodes where code like %s", (code + ".%",)).fetchall()
    hits: dict[str, int] = {}
    for n in nodes:
        if n["code"].count(".") != 2:
            continue
        al = n["aliases"]
        words = {n["name"], *(al if isinstance(al, list) else [])}
        words = [w.strip() for w in words if len(w.strip()) >= 5][:12]
        if words:
            hits[n["code"]] = conn.execute("select count(*) as n from filing_chunks where company_id = %s and content ilike any(%s)",
                                           (cid, [f"%{w}%" for w in words])).fetchone()["n"]
    top = sorted(hits.items(), key=lambda x: -x[1])
    if top and top[0][1] >= 8 and (len(top) == 1 or top[0][1] >= 1.5 * max(1, top[1][1])):
        return top[0][0], "Branche aus den Worten der eigenen Berichte eingegrenzt"
    return code, None


def fx(conn, a: str | None, b: str | None) -> float | None:
    """Units of b for one a, latest ECB rate."""
    if not a or not b:
        return None
    if a == b:
        return 1.0

    def eur(c: str) -> float | None:
        if c == "EUR":
            return 1.0
        r = conn.execute("select rate::float as rate from fx_rates where base = 'EUR' and currency = %s order by day desc limit 1", (c,)).fetchone()
        return r["rate"] if r else None
    x, y = eur(a), eur(b)
    return y / x if x and y else None


def embedding_similarity(conn, cid: str, ids: list[str]) -> dict[str, float]:
    """Cosine of the business profiles; only for companies that have one."""
    from app.valuation import profiles
    return profiles.similarity(conn, cid, ids)


CANDIDATE = """select c.id::text, c.oics_code, l.fiscal_year, m.value::float as revenue, m.currency from companies c
             join company_latest_fy l on l.company_id = c.id
             join company_metrics m on m.company_id = c.id and m.fiscal_year = l.fiscal_year and m.code = 'revenue' and m.value > 0
             join price_symbols p on p.company_id = c.id and p.status = 'ok'
           where c.merged_into_id is null and c.id <> %s and l.fiscal_year >= extract(year from now())::int - 2 and """


def candidates(conn, cid: str, code: str) -> list[dict]:
    return conn.execute(CANDIDATE + "(c.oics_code = %s or c.oics_code like %s)", (cid, code, code + ".%")).fetchall()


def text_candidates(conn, cid: str, code: str) -> tuple[list[dict], dict[str, float]]:
    """Companies of the same sector whose business profile is very close, whatever their finer class; with the similarity.
    A company without a class takes close profiles from any sector."""
    from app.valuation import profiles
    near = profiles.neighbours(conn, cid, TEXT_MAX, TEXT_MIN)
    if not near:
        return [], {}
    sector = code.split(".")[0] if code else ""
    rows = [r for r in conn.execute(CANDIDATE + "c.id = any(%s::uuid[])", (cid, list(near))).fetchall() if not sector or (r["oics_code"] or "").split(".")[0] == sector]
    return rows, {r["id"]: near[r["id"]] for r in rows}


def select(conn, cid: str, company: dict, *, revenue: float | None, margin: float | None, currency: str | None) -> dict:
    """{class, note, basis, rows: [peer_row + reason], excluded: {reason: count}}."""
    code, note = refine_class(conn, cid, company.get("oics_code") or "")
    out = {"class": code, "note": note, "rows": [], "excluded": {}, "basis": f"OICS {code}"}
    text, by_text = text_candidates(conn, cid, code)
    fine = code.count(".") >= 2
    if not fine and not text:
        out["basis"] = "keine ausreichend feine Branchenklasse"
        return out

    def drop(why: str) -> None:
        out["excluded"][why] = out["excluded"].get(why, 0) + 1

    levels = ([code] + ([code.rsplit(".", 1)[0]] if code.count(".") >= 3 else [])) if fine else []
    chosen: dict[str, tuple[float, str, float]] = {}

    def take(rows: list[dict], level: str, n: int) -> None:
        scored = []
        for c in rows:
            f = fx(conn, (c["currency"] or "").strip() or None, currency)
            if c["id"] in chosen or not f or not revenue:
                continue
            ratio = c["revenue"] * f / revenue
            if not 1 / WIDE <= ratio <= WIDE:
                drop("size")
                continue
            scored.append((abs(math.log(ratio)), c["id"], ratio))
        for dist, pid, ratio in sorted(scored)[:n]:
            chosen[pid] = (dist, level, ratio)

    for lv in levels:
        take(candidates(conn, cid, lv), lv, 18)
        if sum(1 / SIZE <= r <= SIZE for _, _, r in chosen.values()) >= MAX_PEERS:
            break
    take(text, "text", TEXT_MAX)
    sim = {**embedding_similarity(conn, cid, list(chosen)), **by_text} if chosen else {}
    rows = []
    for pid, (dist, level, ratio) in chosen.items():
        p = loaders.peer_row(conn, pid)
        pm = p.get("ebit_margin")
        if not p.get("market_cap"):
            drop("no_market_value")
            continue
        if pm is None or pm <= 0:
            drop("no_margin")
            continue
        gap = abs(pm - margin) if margin is not None else None
        # the figures of today decide, not the list: a peer's own last four quarters against ours
        f = fx(conn, p.get("currency"), currency)
        ratio = p["revenue"] * f / revenue if f and p.get("revenue") and revenue else ratio
        dist = abs(math.log(ratio))
        near = 1 / SIZE <= ratio <= SIZE and (gap is None or gap <= max(MARGIN, 0.0))
        wide = 1 / WIDE <= ratio <= WIDE and (gap is None or gap <= max(MARGIN, 0.6 * abs(margin or 0.0)))
        if not wide:
            drop("margin" if gap is not None and gap > max(MARGIN, 0.6 * abs(margin or 0.0)) else "size")
            continue
        score = dist + (gap or 0.0) * 8 + (0.0 if level == code else 1.0) - sim.get(pid, 0.0)
        why = ["gleiche Branchenklasse" if level == code else "ähnliches Geschäft laut Berichten" if level == "text" else "gleiche Industrie", f"Umsatz das {ratio:.1f}-Fache".replace(".", ",")]
        if gap is not None:
            why.append(f"Marge {gap * 100:.0f} Punkte entfernt")
        if pid in sim:
            why.append(f"Textähnlichkeit {sim[pid]:.2f}".replace(".", ","))
        if not near:
            why.append("weiter gefasst")
        rows.append((score, near, {**p, "reason": ", ".join(why), "via": "text" if level == "text" else "class"}))
    close = sorted((x for x in rows if x[1]), key=lambda x: x[0])
    picked = close if len(close) >= MIN_FOR_MULTIPLE else close + sorted((x for x in rows if not x[1]), key=lambda x: x[0])[:MAX_PEERS - len(close)]
    out["rows"] = [r for *_, r in picked[:MAX_PEERS]]
    if any(r["via"] == "text" for r in out["rows"]):
        out["basis"] = (f"OICS {code} und " if fine else "") + "Textähnlichkeit der Berichte"
    if len(picked) > len(close):
        out["wide"] = len(picked) - len(close)
    return out
