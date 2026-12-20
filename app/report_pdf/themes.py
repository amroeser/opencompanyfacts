"""Industry themes in the report: the rising themes of the company's sector (app.trends) that it names in its latest annual
report, with the passage, and those its sector names more often while it does not. Written by fixed sentence frames from
the counts (no language model, so no RULES version of app.qualitative). Topic names come from the topic's key phrases, or
from the instance's AI model when trend names are on (app.trends.names; written once per topic, not per report)."""
from __future__ import annotations

import os
import re
from html import escape as esc
from urllib.parse import quote

from app.report_pdf.lang import L, cut, num

RISK = "risk_factors"     # std_key of the risk section (app.trends.RISK; not imported here so the pure part needs no numpy)
MAX_ROWS = 8              # per list; the rest is counted


def web_base() -> str:
    return (os.environ.get("WEB_BASE_URL") or "http://localhost:3000").rstrip("/")


def load(conn, cid: str) -> dict | None:
    """The same data as GET /v1/companies/{key}/trends (app/routers/trends.py), or None when there are none."""
    if not conn.execute("select to_regclass('trend_mentions') t").fetchone()["t"]:
        return None
    from app.trends import ALPHA, MIN_NET, MIN_PANEL, latest_year
    c = conn.execute("select oics_code from companies where id = %s", (cid,)).fetchone()
    sector = ((c or {}).get("oics_code") or "")[:2] or None
    y = conn.execute("select max(year) y from trend_mentions where company_id = %s", (cid,)).fetchone()["y"]
    if y is None:
        return None
    rising, scope, ry = [], "all", y
    # the sector first; where its panel is too small for any theme to rise significantly, all companies. The themes come
    # from the last fully reported year (as the radar), at most the company's own latest report year.
    for scope in ([sector] if sector else []) + ["all"]:
        full = latest_year(conn, scope)
        if full is None:
            continue
        ry = min(y, full)
        rising = conn.execute(
            """select t.id, coalesce(n.name_en, t.label) label, n.name_de label_de, n.summary_en, n.summary_de,
                      s.companies, s.base, w.gained, w.lost, w.panel, w.panel_now, w.base_year, s.risk_share
               from trend_window w join trend_themes t on t.id = w.theme_id left join trend_names n on n.signature = t.signature
                    left join trend_stats s on s.theme_id = w.theme_id and s.scope = w.scope and s.year = w.year
               where w.scope = %s and w.year = %s and w.panel >= %s and w.gained - w.lost - coalesce(w.expected, 0) >= %s
                 and w.q_value < %s""", (scope, ry, MIN_PANEL, MIN_NET, ALPHA)).fetchall()
        if rising:
            break
    if not rising:
        return None
    mine = {r["theme_id"]: {k: r[k] for k in ("filing_id", "page", "at", "phrase", "section", "snippet", "passages")} for r in conn.execute(
        """select theme_id, filing_id::text filing_id, page, at, phrase, section, snippet, passages
           from trend_mentions where company_id = %s and year = %s""", (cid, y)).fetchall()}
    name = conn.execute("select name from oics_nodes where code = %s", (scope,)).fetchone() if scope != "all" else None
    by = max((r["base_year"] for r in rising), default=ry - 3)
    return {**split(rising, mine, y, scope, name["name"] if name else None), "trend_year": ry, "base_year": by}


def split(rising: list[dict], mine: dict, year: int, scope: str, scope_name: str | None) -> dict:
    """Rising themes into those the company names (with its passage) and those it does not, the largest rise first. Pure."""
    named, missing = [], []
    for r in sorted(rising, key=lambda r: (-(r["gained"] - r["lost"]) / max(r["panel"] or 1, 1), r["label"])):
        row = {"id": r["id"], "label": r["label"], "label_de": r.get("label_de"), "summary": r.get("summary_en"),
               "summary_de": r.get("summary_de"), "companies": r.get("panel_now") or r["companies"],
               "base": r["panel"] if r.get("panel_now") is not None else r["base"],
               "change": (r["gained"] - r["lost"]) / r["panel"] if r["panel"] else None, "risk_share": r["risk_share"]}
        (named if r["id"] in mine else missing).append({**row, "passage": mine.get(r["id"])})
    return {"year": year, "scope": scope, "scope_name": scope_name, "named": named, "not_named": missing}


def filing_url(p: dict, base: str) -> str:
    """The passage in the web app's reader: the report at the character offset, the phrase highlighted."""
    return f"{base}/filings/{p['filing_id']}?at={p['at']}&hl={quote(p['phrase'])}"


def points(change: float | None) -> str:
    """Change of a share in percentage points, signed: '+6 Prozentpunkte' / '+6 pts'."""
    if change is None:
        return ""
    x = change * 100
    s = num(x, 1 if abs(x) < 9.5 else 0)
    s = ("+" if x > 0 else "") + s
    return L(f"{s} Prozentpunkte", f"{s} pts")


def peers(row: dict, scope: str, also: bool) -> str:
    """'named by 12 of 40 sector peers, +6 pts on the year before'. also: the company names it itself, so it is not counted
    among the peers. Pure."""
    x, y = row["companies"] - (1 if also else 0), max(row["base"] - 1, 0)
    who = L(f"{x} der {y} Vergleichsunternehmen der Branche", f"{x} of {y} sector peers") if scope != "all" else \
        L(f"{x} der {y} anderen Unternehmen", f"{x} of {y} other companies")
    ch = points(row.get("change"))
    if also:
        return L(f"auch von {who} genannt", f"also named by {who}") + (L(f", {ch} gegenüber dem Vorjahr", f", {ch} on the year before") if ch else "")
    return L(f"von {who} genannt", f"named by {who}") + (L(f", {ch} gegenüber dem Vorjahr", f", {ch} on the year before") if ch else "")


def risk_note(row: dict, scope: str = "") -> str:
    """A theme the company names in its risk section: said so, with how the sector uses it. Empty otherwise. Pure."""
    p = row.get("passage") or {}
    if p.get("section") != RISK:
        return ""
    s = L("Das Unternehmen nennt es nur im Risikobericht.", "The company names it only in its risk section.") if (p.get("passages") or 1) <= 1 else \
        L(f"Die zitierte Stelle steht im Risikobericht ({p['passages']} Stellen insgesamt).", f"The passage cited stands in the risk section ({p['passages']} passages in all).")
    if row.get("risk_share") is not None:
        r = num(row["risk_share"] * 100, 0)
        s += " " + (L(f"Über alle Unternehmen stehen {r} % der Stellen, die es nennen, in Risikoberichten.", f"Across all companies, {r}% of the passages naming it stand in risk sections.") if scope == "all" else
                    L(f"In der Branche stehen {r} % der Stellen, die es nennen, in Risikoberichten.", f"Across the sector, {r}% of the passages naming it stand in risk sections."))
    return s


def named_title() -> str:
    return L("Steigende Themen, die das Unternehmen nennt", "Rising themes the company names")


def missing_title() -> str:
    return L("Steigende Themen, die das Unternehmen nicht nennt", "Rising themes the company does not name")


def plain(text: str) -> str:
    """A snippet as a sentence: the Markdown of the stored report text (emphasis, headings, table bars) taken out. Pure."""
    t = re.sub(r"(\*\*|__|\*|^#+\s*|\|)", " ", text or "", flags=re.M)
    return " ".join(t.split())


def blocks(t: dict | None, company: str, sector: str | None, base: str, cite=lambda fid, page: "") -> dict[str, str]:
    """The section's parts in the report language: lead, named, missing (HTML lists, "" when empty); {} when there is
    nothing to say. sector: the sector's name in the report language (None for all companies); cite(filing_id, page) gives
    the source mark. Pure apart from cite."""
    if not t or not (t.get("named") or t.get("not_named")):
        return {}
    y, scope = t["year"], t["scope"]
    ty = t.get("trend_year") or y
    by = t.get("base_year") or ty - 1
    who = L(f"mehr Unternehmen der Branche {esc(sector)}", f"more companies in the sector {esc(sector)}") if scope != "all" and sector else L("mehr der erfassten Unternehmen", "more of the companies covered")
    lead = L(f'<p class="lead">Themen, die {who} in ihren Geschäftsberichten {ty} nennen als im Bericht {by}, verglichen mit dem Geschäftsbericht {y} von {esc(company)}. '
             "Themen werden nach der Bedeutung der Textstellen gebildet, auch über Sprachen hinweg; gezählt werden Unternehmen mit einem Bericht in beiden Jahren. Die Zahlen sagen, wie oft ein Thema genannt wird, nicht, wie wichtig es für das Geschäft ist.</p>",
             f'<p class="lead">Themes that {who} name in their annual reports {ty} than in {by}, compared with the annual report {y} of {esc(company)}. '
             "Topics are formed from the meaning of the passages, also across languages; counted are the companies with a report in both years. The numbers say how often a theme is named, not how much it matters to the business.</p>")
    named, missing = t.get("named") or [], t.get("not_named") or []
    name = lambda r: r["label"]  # noqa: E731  the English name in both languages: the model's German names are not reliable enough
    more = lambda n: L(f'<p class="note">Dazu {n} weitere.</p>', f'<p class="note">And {n} more.</p>') if n > 0 else ""  # noqa: E731
    a = []
    for r in named[:MAX_ROWS]:
        p = r.get("passage") or {}
        li = f"<b>{esc(name(r))}</b>: {peers(r, scope, True)}."
        if p.get("snippet"):
            q = esc(cut(plain(p["snippet"]), 240))
            li += " " + L(f"„{q}“", f"“{q}”") + cite(p["filing_id"], p.get("page"))
            pg = p.get("page")
            at = L(f"Stelle auf S. {pg}", f"Passage on p. {pg}") if pg else L("Stelle im Bericht", "Passage in the report")
            li += f' <a href="{esc(filing_url(p, base))}">{at}</a>'
        note = risk_note(r, scope)
        a.append(f"<li>{li}{' <i>' + note + '</i>' if note else ''}</li>")
    b = [f"<li><b>{esc(name(r))}</b>: {peers(r, scope, False)}.</li>" for r in missing[:MAX_ROWS]]
    return {"lead": lead,
            "named": f"<ul>{''.join(a)}</ul>{more(len(named) - MAX_ROWS)}" if a else "",
            "missing": f"<ul>{''.join(b)}</ul>{more(len(missing) - MAX_ROWS)}" + L(
                '<p class="note">Nicht genannt heißt nur: Die gezählten Abschnitte des Geschäftsberichts (Lagebericht, Ausblick, Geschäftsbeschreibung, Risikobericht) enthalten keine Textstelle nahe an diesem Thema. '
                "Das Unternehmen kann das Thema anders gewichtet oder in anderen Dokumenten behandeln.</p>",
                '<p class="note">Not named means only that the counted sections of the annual report (management report, outlook, business description, risk section) contain no passage close to this topic. '
                "The company may weigh the subject differently or treat it in other documents.</p>") if b else ""}
