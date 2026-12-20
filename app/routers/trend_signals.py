"""Trend radar early signals: research papers and media headlines per topic (and megatrend) and month, and the hype
phase derived from them and from the annual reports (app.trends.signals)."""
from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter, HTTPException, Query

from app.db import connect
from app.i18n import pick, tl
from app.trends.signals import MIN_HITS, PHASES, SAMPLE, WINDOW_MONTHS, localize, mega_key, month_add, topic_key

router = APIRouter(tags=["trends"])

ORDER = ("trigger", "peak", "trough", "slope", "plateau")   # along the hype cycle
METHOD = ("Papers and headlines are matched to a topic by meaning: each is embedded with the same multilingual model as the "
          "report passages and belongs to the nearest topic centre when it lies at least as close as the topic's own least "
          f"close counted report passage. Research: a fixed random sample of one in {SAMPLE} arXiv papers (title and first "
          "sentence of the abstract), by month of first submission, as a share of the sample of that month, so that the growth "
          "of arXiv itself is not read as growth of the topic. Media: headlines and teasers of tech and business news feeds, as a "
          "share of all stored headlines of the month, and the mean headline tone (-1 to 1). Phase: the research, media and "
          "annual-report curves of each topic are compared with those of all other topics (megatrends with all other "
          "megatrends); every threshold is a quantile over them (trigger: research rising, media and reports not yet; peak: "
          "media rising steeply, reports still narrow, upbeat tone; trough: media well below its peak, tone falling, more "
          "often named as a risk; slope: reports broadening, media steady; plateau: reports broad and stable). A phase needs "
          f"two thirds of its conditions; with fewer than {MIN_HITS} sample papers and headlines in 24 months it is unknown.")
METHOD_DE = ("Fachartikel und Schlagzeilen werden einem Thema nach ihrer Bedeutung zugeordnet: Jeder Text wird mit demselben "
             "mehrsprachigen Modell eingebettet wie die Berichtspassagen und gehört zum nächstgelegenen Themenzentrum, wenn er "
             "mindestens so nah liegt wie die am wenigsten nahe gezählte Berichtspassage des Themas. Forschung: eine feste "
             f"Zufallsstichprobe von einem aus {SAMPLE} arXiv-Artikeln (Titel und erster Satz der Zusammenfassung), nach Monat der "
             "ersten Einreichung, als Anteil an der Stichprobe dieses Monats, damit das Wachstum von arXiv selbst nicht als "
             "Wachstum des Themas gelesen wird. Medien: Schlagzeilen und Anreißer von Technik- und Wirtschaftsnachrichten, als "
             "Anteil an allen gespeicherten Schlagzeilen des Monats, und die mittlere Tonalität der Schlagzeilen (-1 bis 1). "
             "Phase: Die Forschungs-, Medien- und Geschäftsberichtskurven jedes Themas werden mit denen aller anderen Themen "
             "verglichen (Megatrends mit allen anderen Megatrends); jede Schwelle ist ein Quantil über diese (Auslöser: Forschung "
             "steigend, Medien und Berichte noch nicht; Gipfel: Medien stark steigend, Berichte noch schmal, positive Tonalität; "
             "Tal: Medien deutlich unter ihrem Höhepunkt, Tonalität fallend, häufiger als Risiko genannt; Anstieg: Berichte werden "
             "breiter, Medien stabil; Plateau: Berichte breit und stabil). Eine Phase braucht zwei Drittel ihrer Bedingungen; mit "
             f"weniger als {MIN_HITS} Stichprobenartikeln und Schlagzeilen in 24 Monaten ist sie unbekannt.")
# arXiv asks for this acknowledgement in English: it stays English in both languages
SOURCES = [{"name": "arXiv", "url": "https://arxiv.org", "license": ("CC0 1.0 (metadata)", "CC0 1.0 (Metadaten)"),
            "note": "Thank you to arXiv for use of its open access interoperability."}]


def _method() -> str:
    return tl(METHOD, METHOD_DE)


def _sources() -> list[dict]:
    return [{k: pick(v) for k, v in s.items()} for s in SOURCES] + _feeds()


def _feeds() -> list[dict]:
    from app.trends.sources.media import feeds
    return [{"name": f["name"], "url": f["url"], "license": tl("headline and teaser only", "nur Schlagzeile und Anreißer")} for f in feeds()]


def _phase(row) -> dict:
    if not row:
        return {"name": "unknown", "score": None, "reasons": [{"text": tl("Signals not computed yet", "Signale noch nicht berechnet"), "holds": None}]}
    m = row["metrics"] or {}
    return {"name": row["phase"], "score": row["score"], "reasons": localize(row["reasons"]), "candidates": m.get("candidates", {}),
            "metrics": {k: v for k, v in m.items() if k != "candidates"}, "computed_at": row["computed_at"].isoformat()}


def _summary(key: str, label: str, ph: dict, extra: dict) -> dict:
    r = ph.get(key)
    m = (r or {}).get("metrics") or {}
    phase = r["phase"] if r else "unknown"
    return {**extra, "label": label, "phase": phase, "score": r["score"] if r else None,
            "position": ORDER.index(phase) if phase in ORDER else None,
            "research_growth": m.get("research_growth"), "media_growth": m.get("media_growth"), "breadth": m.get("breadth"),
            "report_change": m.get("report_change"), "tone": m.get("tone"), "media_vs_peak": m.get("media_vs_peak"),
            "papers_24m": m.get("research_n"), "headlines_24m": m.get("media_n"), "reasons": localize(r["reasons"]) if r else []}


@router.get("/v1/trends/signals/phases")
def phases(scope: str = Query("all", max_length=13)):
    """The hype phase of every topic and every megatrend (for a hype-cycle chart), with the numbers it was decided on.
    Phases are derived for all companies; another scope (OICS sector or group) lists the topics named in that scope."""
    with connect() as conn:
        topics = conn.execute(
            """select t.id, t.label, t.signature, t.parent, coalesce(n.name_en, t.label) as name
               from trend_themes t left join trend_names n on n.signature = t.signature
               where %s = 'all' or exists (select 1 from trend_stats s where s.theme_id = t.id and s.scope = %s) order by t.id""",
            (scope, scope)).fetchall()
        megas = conn.execute("""select g.id, g.signature, coalesce(n.name_en, g.label) as name
                                from trend_megatrends g left join trend_names n on n.signature = g.signature order by g.id""").fetchall()
        ph = {r["theme_key"]: r for r in conn.execute("select theme_key, phase, score, reasons, metrics from trend_signal_phases").fetchall()}
        state = conn.execute("select value, updated_at from trend_signal_state where key = 'last_run'").fetchone()
    out = [_summary(topic_key(dict(t)), t["name"], ph, {"id": t["id"], "megatrend_id": t["parent"]}) for t in topics]
    live = {t["parent"] for t in topics}
    mout = [_summary(mega_key(g["signature"], g["id"]), g["name"], ph, {"id": g["id"]}) for g in megas if scope == "all" or g["id"] in live]

    def count(xs):
        c = {p: 0 for p in (*ORDER, "unknown")}
        for x in xs:
            c[x["phase"]] = c.get(x["phase"], 0) + 1
        return c
    st = (state["value"] or {}) if state else {}
    return {"scope": scope, "phases": list(ORDER), "counts": count(out), "themes": out,
            "megatrend_counts": count(mout), "megatrends": mout,
            "last_month": st.get("last_month"), "thresholds": st.get("thresholds"), "megatrend_thresholds": st.get("mega_thresholds"),
            "computed_at": state["updated_at"].isoformat() if state else None, "method": _method()}


def _series(conn, key: str) -> list[dict]:
    months = {r["month"]: r for r in conn.execute(
        "select month, research, media, tone_sum from trend_signal_months where theme_key = %s", (key,)).fetchall()}
    totals = {(r["source"], r["month"]): r["total"] for r in conn.execute("select source, month, total from trend_signal_totals").fetchall()}
    today = datetime.now(UTC).date()
    cur = date(today.year, today.month, 1)
    out = []
    m = month_add(cur, -WINDOW_MONTHS)
    while m <= cur:
        r = months.get(m) or {}
        rs, ra, mt = totals.get(("research", m)), totals.get(("research_all", m)), totals.get(("media", m))
        n_r, n_m = r.get("research", 0), r.get("media", 0)
        share = n_r / rs if rs else None
        out.append({"month": m.isoformat()[:7], "partial": m == cur,
                    "research": n_r if rs else None, "research_sample": rs, "research_share": share,
                    "research_total": ra, "research_estimate": round(share * ra) if share is not None and ra else None,
                    "media": n_m if mt else None, "media_total": mt, "media_share": n_m / mt if mt else None,
                    "tone": r["tone_sum"] / n_m if n_m else None})
        m = month_add(m, 1)
    return out


def _evidence(conn, key: str) -> dict:
    ev = conn.execute("""select kind, ref, title, url, published, source, similarity, tone from trend_signal_evidence
                         where theme_key = %s order by kind, rank""", (key,)).fetchall()

    def clean(e, drop):
        return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in e.items() if k not in drop}
    return {"papers": [clean(e, ("kind", "tone")) for e in ev if e["kind"] == "paper"],
            "headlines": [clean(e, ("kind",)) for e in ev if e["kind"] == "headline"]}


def _phase_row(conn, key: str):
    return conn.execute("select phase, score, reasons, metrics, computed_at from trend_signal_phases where theme_key = %s", (key,)).fetchone()


@router.get("/v1/trends/{theme_id}/signals")
def signals(theme_id: int):
    """Monthly research and media signals of one topic (counts, shares, tone), the papers and headlines behind them (most
    similar first), its hype phase with the reasons, and its megatrend's phase."""
    with connect() as conn:
        t = conn.execute("""select t.id, t.label, t.phrases, t.signature, t.parent, coalesce(n.name_en, t.label) as name
                            from trend_themes t left join trend_names n on n.signature = t.signature where t.id = %s""", (theme_id,)).fetchone()
        if not t:
            raise HTTPException(404, tl("Theme not found", "Thema nicht gefunden"))
        key = topic_key(dict(t))
        mega = None
        if t["parent"] is not None:
            g = conn.execute("""select g.id, g.signature, coalesce(n.name_en, g.label) as name from trend_megatrends g
                                left join trend_names n on n.signature = g.signature where g.id = %s""", (t["parent"],)).fetchone()
            if g:
                mp = _phase_row(conn, mega_key(g["signature"], g["id"]))
                mega = {"id": g["id"], "label": g["name"], "phase": mp["phase"] if mp else "unknown"}
        out = {"id": t["id"], "label": t["name"], "phrases": t["phrases"], "megatrend": mega, "series": _series(conn, key),
               "evidence": _evidence(conn, key), "phase": _phase(_phase_row(conn, key))}
    return {**out, "phases": list(ORDER), "method": _method(), "sources": _sources()}


@router.get("/v1/trends/megatrends/{megatrend_id}/signals")
def megatrend_signals(megatrend_id: int):
    """Monthly research and media signals of one megatrend (the sum of its topics) and its hype phase with the reasons."""
    with connect() as conn:
        g = conn.execute("""select g.id, g.label, g.phrases, g.signature, coalesce(n.name_en, g.label) as name from trend_megatrends g
                            left join trend_names n on n.signature = g.signature where g.id = %s""", (megatrend_id,)).fetchone()
        if not g:
            raise HTTPException(404, tl("Megatrend not found", "Megatrend nicht gefunden"))
        key = mega_key(g["signature"], g["id"])
        topics = conn.execute("""select t.id, coalesce(n.name_en, t.label) as label from trend_themes t
                                 left join trend_names n on n.signature = t.signature where t.parent = %s order by t.id""", (megatrend_id,)).fetchall()
        out = {"id": g["id"], "label": g["name"], "phrases": g["phrases"], "topics": [dict(x) for x in topics],
               "series": _series(conn, key), "phase": _phase(_phase_row(conn, key))}
    return {**out, "phases": list(ORDER), "method": _method(), "sources": _sources()}


assert set(PHASES) == set(ORDER)
