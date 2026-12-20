"""Trend radar routes: themes that more companies name in their annual reports than a year before (app.trends).
Every count comes with the passages it counts, each linked to its page in the report."""
from __future__ import annotations

from typing import Literal
from fastapi import APIRouter, HTTPException, Query

from app.db import connect
from app.main import _company_id
from app.report_pdf.trends import choose_quotes
from app.trends import ALPHA, LATE_PANEL, MIN_NET, MIN_PANEL, latest_year
from app.trends.window import CATEGORY, RING_ESTABLISHED, RING_GROWING, WINDOW
from app.trends.window import significant as window_significant

CATEGORY_LABEL = {k: en for k, (_, en) in CATEGORY.items()}
CATEGORY_LABEL_DE = {k: de for k, (de, _) in CATEGORY.items()}
Lang = Literal["en", "de"] | None
LANG = Query(None, description="language of the texts the server writes (method, segments, sector names); default: the request's (app.i18n); topic names stay English")

router = APIRouter(tags=["trends"])

METHOD = ("Topics are found from the meaning of the passages in the management report, outlook, business description and "
          "risk sections of annual reports (multilingual embeddings: a German and an English passage on one subject are one "
          "topic), not from single words. A company names a topic when one of its passages lies close to the topic's centre. "
          "A trend is a topic that the same companies name more often now than three years before: among the companies with "
          "an annual report in both years, significantly more took it up than dropped it, beyond the drift of all topics "
          "(reports grow and take up many topics at once), exact binomial test, false discovery rate below 5 %, at least 3 "
          "companies more; and it must also pass a test that treats companies of one industry group as dependent "
          "(cluster sign-flip randomization test). Stability: the share of 200 resamples of industry groups in which it "
          "stays a trend; windows: whether it is also a trend over two and four years. Rings: named by under 10 % of these companies (emerging), 10 to 25 % (growing), more "
          "(established). Segments and names are written by a language model from the topic's passages; every number "
          "comes from the reports. 'Taken up with': rising topics that largely the same companies took up, a sign of one "
          "common cause such as a new reporting duty.")
NAMED = ("Name and summary written by an AI model from the key phrases and quotes only; every number comes from the "
         "reports.")
METHOD_DE = ("Themen entstehen aus der Bedeutung der Textstellen in Lagebericht, Ausblick, Geschäftsbeschreibung und "
             "Risikobericht der Geschäftsberichte (mehrsprachige Einbettungen: eine deutsche und eine englische Stelle zum selben "
             "Gegenstand sind ein Thema), nicht aus einzelnen Wörtern. Ein Unternehmen nennt ein Thema, wenn eine seiner Stellen "
             "nahe an der Mitte des Themas liegt. Ein Trend ist ein Thema, das dieselben Unternehmen heute häufiger nennen als drei "
             "Jahre zuvor: Unter den Unternehmen mit einem Geschäftsbericht in beiden Jahren haben es signifikant mehr aufgenommen "
             "als fallen gelassen, über die Bewegung aller Themen hinaus (Berichte wachsen und nehmen viele Themen zugleich auf); "
             "exakter Binomialtest, Falscherkennungsrate unter 5 %, mindestens 3 Unternehmen mehr; zudem muss es einen Test "
             "bestehen, der Unternehmen derselben Branchengruppe als abhängig behandelt (Cluster-Vorzeichen-Permutationstest). "
             "Stabilität: Anteil von 200 Stichproben aus Branchengruppen, in denen es ein Trend bleibt; Zeiträume: ob es auch "
             "über zwei und vier Jahre ein Trend ist. Ringe: von unter 10 % dieser "
             "Unternehmen genannt (aufkommend), 10 bis 25 % (wachsend), mehr (etabliert). Segmente und Namen schreibt ein "
             "Sprachmodell aus den Textstellen des Themas; jede Zahl stammt aus den Berichten. „Zusammen aufgenommen mit“: "
             "steigende Themen, die weitgehend dieselben Unternehmen aufgenommen haben, ein Zeichen für einen gemeinsamen "
             "Anlass wie eine neue Berichtspflicht.")
NAMED_DE = "Name und Zusammenfassung schreibt ein KI-Modell allein aus den Schlüsselbegriffen und Zitaten; jede Zahl stammt aus den Berichten."


def _t(lang: str | None, en, de):
    from app.i18n import lang as request_lang
    return de if (lang or request_lang()) == "de" else en

LABEL = """coalesce(n.name_en, t.label) label, n.name_de, n.summary_en, n.summary_de, n.model named_by"""
NAMES = "left join trend_names n on n.signature = t.signature"


def _names(r) -> dict:
    return {"label": r["label"], "label_de": r["name_de"], "summary": r["summary_en"], "summary_de": r["summary_de"],
            "named_by_ai": bool(r["named_by"])}


def _share(r) -> float | None:
    """Share among the panel when there is one (the same companies as the change), else among all reports. Pure."""
    if r.get("panel") and r.get("panel_now") is not None:
        return r["panel_now"] / r["panel"]
    return r["companies"] / r["base"] if r["base"] else None


def _stage(share: float, shares: list[float]) -> str:
    """Ring of the radar from how widely the theme is named, relative to the other themes in view (thirds). Pure."""
    s = sorted(shares)
    if len(s) < 3:
        return "growing"
    lo, hi = s[len(s) // 3], s[2 * len(s) // 3]
    return "emerging" if share < lo else "established" if share >= hi else "growing"


def _scope_names(conn, lang: str | None = None) -> dict[str, str]:
    """Names of the scopes: OICS sectors and groups, and countries ("c:" + ISO code). German: the sectors' German names
    (the groups and countries have English names only; the web page names countries in the reader's language itself)."""
    from app.report_pdf.html import SECTORS
    out = {r["code"]: r["name"] for r in conn.execute("select code, name from oics_nodes where level in ('sector', 'group')").fetchall()}
    out.update({f"c:{r['alpha_2']}": r["name"] for r in conn.execute("select alpha_2, name from countries").fetchall()})
    if _t(lang, "en", "de") == "de":
        out.update({k: de for k, (de, _) in SECTORS.items()})
    return out


def _level(scope: str) -> str:
    return "all" if scope == "all" else "country" if scope.startswith("c:") else "sector" if len(scope) == 2 else "group"


def _latest_year(conn, scope: str) -> int | None:
    return latest_year(conn, scope)


def _significant(r) -> bool:
    """A change counts when at least MIN_NET more (or fewer) companies than expected name the topic and the false
    discovery rate is below ALPHA: the rule of the list, for one year's row."""
    if r["gained"] is None or r["lost"] is None or r["q_value"] is None:
        return False
    return abs(r["gained"] - r["lost"] - (r["expected"] or 0)) >= MIN_NET and r["q_value"] < ALPHA


def _window_year(conn, scope: str) -> int | None:
    """The newest year of a scope whose panel (same companies now and WINDOW years before) is at least MIN_PANEL and half
    the scope's largest: a year whose reports are still coming in is not opened first."""
    r = conn.execute("""select max(year) y from trend_window
                        where scope = %s and panel >= %s and panel >= %s * (select max(panel) from trend_window where scope = %s)""",
                     (scope, MIN_PANEL, LATE_PANEL, scope)).fetchone()
    return r["y"] if r else None


def _ring(share: float) -> str:
    """Ring of the radar from how widely the panel names the topic now. Pure."""
    return "established" if share >= RING_ESTABLISHED else "growing" if share >= RING_GROWING else "emerging"


@router.get("/v1/trends/scopes")
def scopes(lang: Lang = LANG):
    """The scopes (all companies, OICS sectors and groups) with their panel per year: the companies with a report in
    that year and in the base year a few years before."""
    with connect() as conn:
        names = _scope_names(conn, lang)
        rows = conn.execute("""select w.scope, w.year, max(w.base_year) base_year, max(w.panel) panel,
                                      (select max(base) from trend_stats s where s.scope = w.scope and s.year = w.year) base
                               from trend_window w group by 1, 2 order by 1, 2""").fetchall()
        meta = conn.execute("select max(computed_at) at, count(*) n from trend_themes").fetchone()
    out: dict[str, dict] = {}
    for r in rows:
        s = out.setdefault(r["scope"], {"scope": r["scope"], "name": _t(lang, "All companies", "Alle Unternehmen") if r["scope"] == "all" else names.get(r["scope"], r["scope"]),
                                        "level": _level(r["scope"]), "years": []})
        s["years"].append({"year": r["year"], "base_year": r["base_year"], "companies": r["base"], "panel": r["panel"]})
    return {"computed_at": meta["at"].isoformat() if meta["at"] else None, "themes": meta["n"], "min_panel": MIN_PANEL,
            "window": WINDOW, "scopes": sorted(out.values(), key=lambda s: (("all", "sector", "group", "country").index(s["level"]), s["name"]))}


@router.get("/v1/trends")
def trends(scope: str = Query("all", max_length=13), year: int | None = None, all_themes: bool = False, lang: Lang = LANG):
    """Topics in one scope: how many of the same companies named them in `year` and a few years before (base_year),
    rising and fading ones (significant change beyond the panel's drift), with ring (how widely named now), radar
    segment, the sector or group where each rises most, and the topics taken up by largely the same companies."""
    with connect() as conn:
        year = year or _window_year(conn, scope)
        if year is None:
            return {"scope": scope, "year": None, "base_year": None, "themes": [], "method": _t(lang, METHOD, METHOD_DE), "panel": None, "categories": _t(lang, CATEGORY_LABEL, CATEGORY_LABEL_DE)}
        rows = conn.execute(
            f"""select t.id, {LABEL}, n.category, t.phrases, t.languages, t.lens, w.base_year, w.panel, w.panel_before, w.panel_now,
                      w.gained, w.lost, w.expected, w.p_value, w.q_value, w.co, w.stability, w.windows_agree, w.windows_tested, s.companies, s.base, s.risk_share,
                      (select json_agg(json_build_object('year', h.year, 'companies', h.companies, 'base', h.base) order by h.year)
                         from trend_stats h where h.theme_id = t.id and h.scope = w.scope) as series
               from trend_window w join trend_themes t on t.id = w.theme_id {NAMES}
                    left join trend_stats s on s.theme_id = w.theme_id and s.scope = w.scope and s.year = w.year
               where w.scope = %s and w.year = %s""", (scope, year)).fetchall()
        # where a topic rises most: the sectors of all companies or of a country, the groups of a sector
        sub = conn.execute(
            """select w.theme_id, w.scope, w.gained, w.lost, w.expected, w.panel, w.q_value from trend_window w
               where w.year = %s and length(w.scope) = %s and w.scope like %s and w.panel >= %s""",
            (year, 5, scope + ".%", MIN_PANEL) if _level(scope) == "sector" else (year, 2, "%", MIN_PANEL)).fetchall() \
            if _level(scope) in ("all", "sector") else []
        names = _scope_names(conn, lang)
        head = conn.execute("""select max(w.panel) p, max(w.base_year) b,
                                      (select max(base) from trend_stats s where s.scope = %s and s.year = %s) n
                               from trend_window w where w.scope = %s and w.year = %s""", (scope, year, scope, year)).fetchone()
    best: dict[int, tuple[float, str]] = {}
    spread: dict[int, int] = {}
    for r in sub:
        net = (r["gained"] - r["lost"] - (r["expected"] or 0)) / r["panel"]
        if window_significant(r["gained"], r["lost"], r["expected"] or 0, r["panel"], r["q_value"]):
            spread[r["theme_id"]] = spread.get(r["theme_id"], 0) + 1
        if r["theme_id"] not in best or net > best[r["theme_id"]][0]:
            best[r["theme_id"]] = (net, r["scope"])
    label = {r["id"]: r["label"] for r in rows}
    out = []
    for r in rows:
        net = r["gained"] - r["lost"]
        excess = net - (r["expected"] or 0)
        sig = window_significant(r["gained"], r["lost"], r["expected"] or 0, r["panel"], r["q_value"])
        fading = window_significant(r["gained"], r["lost"], r["expected"] or 0, r["panel"], r["q_value"], fading=True)
        if not (sig or fading) and not all_themes:
            continue
        b = best.get(r["id"])
        share = r["panel_now"] / r["panel"] if r["panel"] else None
        out.append({"id": r["id"], **_names(r), "category": r["category"] or ("regulation" if r["lens"] == "reporting" else "finance" if r["lens"] == "accounts" else None),
                    "phrases": r["phrases"][:8], "languages": r["languages"],
                    "companies": r["companies"], "base": r["base"], "share": share, "base_year": r["base_year"],
                    "panel": r["panel"], "panel_before": r["panel_before"], "panel_now": r["panel_now"],
                    "share_before": r["panel_before"] / r["panel"] if r["panel"] else None,
                    "gained": r["gained"], "lost": r["lost"], "change": net / r["panel"] if r["panel"] else None,
                    "expected": r["expected"], "excess": excess / r["panel"] if r["panel"] else None,
                    "p_value": r["p_value"], "q_value": r["q_value"], "significant": sig or fading,
                    "stability": r["stability"], "windows_agree": r["windows_agree"], "windows_tested": r["windows_tested"],
                    "direction": "fading" if fading or excess < 0 else "rising",
                    "risk_share": r["risk_share"], "series": r["series"] or [],
                    "co": [{"id": c, "label": label.get(c)} for c in (r["co"] or []) if c in label],
                    "strongest_in": {"scope": b[1], "name": names.get(b[1], b[1]), "change": b[0]} if b and b[0] > 0 else None,
                    "spread": spread.get(r["id"], 0)})
    for t in out:
        t["stage"] = "fading" if t["direction"] == "fading" else _ring(t["share"] or 0)
    out.sort(key=lambda t: (t["direction"] != "rising", -(t["excess"] or 0) if t["direction"] == "rising" else (t["excess"] or 0)))
    return {"scope": scope, "scope_name": _t(lang, "All companies", "Alle Unternehmen") if scope == "all" else names.get(scope, scope), "year": year,
            "base_year": head["b"], "companies": head["n"], "panel": head["p"], "categories": _t(lang, CATEGORY_LABEL, CATEGORY_LABEL_DE),
            "rings": {"growing": RING_GROWING, "established": RING_ESTABLISHED}, "themes": out, "method": _t(lang, METHOD, METHOD_DE),
            "named_note": _t(lang, NAMED, NAMED_DE) if any(t["named_by_ai"] for t in out) else None}


@router.get("/v1/trends/{theme_id}")
def theme(theme_id: int, scope: str = Query("all", max_length=13), year: int | None = None, limit: int = Query(60, ge=1, le=500), lang: Lang = LANG):
    """One theme: its numbers per year, per sector, and the passages that count each company (newest year first, the
    companies that started naming it first)."""
    with connect() as conn:
        t = conn.execute(f"select t.id, {LABEL}, t.phrases, t.languages, t.lens, t.computed_at from trend_themes t {NAMES} where t.id = %s",
                         (theme_id,)).fetchone()
        if not t:
            raise HTTPException(404, "Theme not found")
        year = year or _latest_year(conn, scope)
        names = _scope_names(conn, lang)
        country = _level(scope) == "country"
        # companies in scope: by OICS code, or by country
        col, like = ("coalesce(c.country_code, '')", scope[2:]) if country else ("coalesce(c.oics_code, '')", "%" if scope == "all" else scope + "%")
        if country:   # per year: the country's companies with a report, and those naming the topic
            series = conn.execute(
                """select r.year, count(*) base, count(*) filter (where exists (select 1 from trend_mentions x where x.theme_id = %s
                          and x.company_id = r.company_id and x.year = r.year)) companies,
                          null::int panel, null::int panel_before, null::int panel_now, null::int gained, null::int lost,
                          null::real expected, null::real p_value, null::real q_value, null::real risk_share
                   from (select distinct m.company_id, m.year from trend_mentions m join companies c on c.id = m.company_id
                         where c.country_code = %s) r group by r.year order by r.year""", (theme_id, scope[2:])).fetchall()
        else:
            series = conn.execute("""select year, companies, base, panel, panel_before, panel_now, gained, lost, expected, p_value, q_value, risk_share from trend_stats
                                     where theme_id = %s and scope = %s order by year""", (theme_id, scope)).fetchall()
        sectors = [] if country else conn.execute(
            """select scope, companies, base, panel, panel_before, panel_now, gained, lost, expected, p_value, q_value from trend_stats
               where theme_id = %s and year = %s and length(scope) = %s and scope like %s order by companies::float / base desc""",
            (theme_id, year, 2 if scope == "all" else 5, "%" if scope == "all" else scope + "%")).fetchall()
        mentions = conn.execute(
            """select m.company_id::text company_id, c.name, c.slug, m.year, m.filing_id::text filing_id, m.page, m.at, m.phrase, m.section,
                      m.snippet, m.passages,
                      not exists (select 1 from trend_mentions p where p.theme_id = m.theme_id and p.company_id = m.company_id and p.year = m.year - 1)
                        and exists (select 1 from filings f join filing_types ft on ft.id = f.filing_type_id
                                    where f.company_id = m.company_id and ft.code = 'AR' and f.fiscal_year = m.year - 1) as new
               from trend_mentions m join companies c on c.id = m.company_id
               where m.theme_id = %s and m.year <= %s and """ + col + """ like %s
               order by m.year desc, new desc, m.passages desc limit %s""", (theme_id, year, like, limit)).fetchall()
        # the same rule as the trend report: readable passages (no table rows, no lists of headings) from different
        # companies, nearest the topic's centre first; when none reads as a sentence, the nearest ones as they are
        near = [dict(r) for r in conn.execute(
            """select m.company_id::text company_id, c.name, c.slug, m.year, m.filing_id::text filing_id, m.page, m.at, m.phrase,
                      m.section, m.snippet, m.closeness
               from trend_mentions m join companies c on c.id = m.company_id
               where m.theme_id = %s and m.year = %s and """ + col + """ like %s
               order by m.closeness desc nulls last limit 60""", (theme_id, year, like)).fetchall()]
        # the trend over the window (as the radar): the same companies now and at the start, and what they took up with it
        w = conn.execute("""select base_year, panel, panel_before, panel_now, gained, lost, expected, q_value, co, q_binom, q_perm,
                                   clusters, stability, windows_agree, windows_tested from trend_window
                            where theme_id = %s and scope = %s and year = %s""", (theme_id, scope, year)).fetchone()
        co_names = {r["id"]: r["label"] for r in conn.execute(
            f"select t.id, {LABEL} from trend_themes t {NAMES} where t.id = any(%s)", (list((w or {}).get("co") or []),)).fetchall()}
        quotes = choose_quotes(near, 3)
        if not quotes:
            seen: set[str] = set()
            quotes = [r for r in near if not (r["company_id"] in seen or seen.add(r["company_id"]))][:3]
        total = conn.execute(
            """select count(*) n from trend_mentions m join companies c on c.id = m.company_id
               where m.theme_id = %s and m.year <= %s and """ + col + """ like %s""", (theme_id, year, like)).fetchone()["n"]
    return {"id": t["id"], **_names(t), "phrases": t["phrases"], "languages": t["languages"], "lens": t["lens"] or "business", "scope": scope,
            "quotes": quotes, "named_note": _t(lang, NAMED, NAMED_DE) if t["named_by"] else None,
            "window": {**{k: w[k] for k in ("base_year", "panel", "panel_before", "panel_now", "gained", "lost", "q_value", "q_binom", "q_perm",
                                            "clusters", "stability", "windows_agree", "windows_tested")},
                       "direction": "fading" if window_significant(w["gained"], w["lost"], w["expected"] or 0, w["panel"], w["q_value"], fading=True) else "rising",
                       "significant": window_significant(w["gained"], w["lost"], w["expected"] or 0, w["panel"], w["q_value"])
                       or window_significant(w["gained"], w["lost"], w["expected"] or 0, w["panel"], w["q_value"], fading=True),
                       "co": [{"id": c, "label": co_names[c]} for c in (w["co"] or []) if c in co_names]} if w else None,
            "scope_name": _t(lang, "All companies", "Alle Unternehmen") if scope == "all" else names.get(scope, scope), "year": year,
            "series": [{**dict(r), "significant": _significant(r)} for r in series],
            "sectors": [{**dict(r), "name": names.get(r["scope"], r["scope"])} for r in sectors],
            "mentions": [dict(r) for r in mentions], "mentions_total": total, "method": _t(lang, METHOD, METHOD_DE)}


@router.get("/v1/companies/{key}/trends")
def company_trends(key: str, lang: Lang = LANG):
    """For one company: the rising business themes of its sector (as the investment report) it names in its latest annual report, and those its sector
    names more often while it does not (each with the passage, or the peers' count)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        if not cid:
            raise HTTPException(404, "Company not found")
        c = conn.execute("select oics_code from companies where id = %s", (cid,)).fetchone()
        sector = (c["oics_code"] or "")[:2] or None
        y = conn.execute("select max(year) y from trend_mentions where company_id = %s", (cid,)).fetchone()["y"]
        scope = sector if sector and _latest_year(conn, sector) else "all"
        if y is None:
            return {"company_id": cid, "year": None, "scope": scope, "named": [], "not_named": [], "method": _t(lang, METHOD, METHOD_DE)}
        def rising_in(sc):
            # the themes of the last fully reported year (as the radar), at most the company's own latest report year
            ry = min(y, _latest_year(conn, sc) or y)
            return ry, conn.execute(
            f"""select t.id, {LABEL}, coalesce(t.lens, 'business') lens, s.companies, s.base, w.gained, w.lost, w.expected, w.panel,
                      w.panel_before, w.panel_now, w.p_value, w.base_year, s.risk_share
               from trend_window w join trend_themes t on t.id = w.theme_id {NAMES}
                    left join trend_stats s on s.theme_id = w.theme_id and s.scope = w.scope and s.year = w.year
               where w.scope = %s and w.year = %s and w.panel >= %s and w.gained - w.lost - coalesce(w.expected, 0) >= %s and w.q_value < %s""",
            (sc, ry, MIN_PANEL, MIN_NET, ALPHA)).fetchall()
        ry, rising = rising_in(scope)
        if not rising and scope != "all":       # no theme rises significantly in the sector alone: all companies
            scope = "all"
            ry, rising = rising_in(scope)
        mine = {r["theme_id"]: r for r in conn.execute(
            """select theme_id, filing_id::text filing_id, page, at, phrase, section, snippet, passages
               from trend_mentions where company_id = %s and year = %s""", (cid, y)).fetchall()}
        names = _scope_names(conn, lang)
    named, missing = [], []
    for r in sorted(rising, key=lambda r: -(r["gained"] - r["lost"]) / max(r["panel"] or 1, 1)):
        row = {"id": r["id"], **_names(r), "lens": r["lens"], "share": _share(r), "companies": r["companies"],
               "base": r["base"], "change": (r["gained"] - r["lost"]) / r["panel"] if r["panel"] else None, "risk_share": r["risk_share"]}
        (named if r["id"] in mine else missing).append({**row, "passage": mine.get(r["id"])})
    return {"company_id": cid, "year": y, "trend_year": ry, "base_year": max((r["base_year"] for r in rising), default=None), "scope": scope, "scope_name": _t(lang, "All companies", "Alle Unternehmen") if scope == "all" else names.get(scope, scope),
            "named": named, "not_named": missing, "method": _t(lang, METHOD, METHOD_DE)}
