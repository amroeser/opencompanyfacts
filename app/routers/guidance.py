"""Company guidance (outlook statements) from forecast reports and earnings releases.

    GET /v1/companies/{key}/guidance     every stated outlook of a company, with its sentence, source and a check against
                                         the figures reported later (track record)
    GET /v1/guidance/screen              companies that raised or lowered an outlook, or the latest outlook per company

The statements are read by rules from the company's own documents (app/guidance). They are the company's view, not
analysts' estimates and not investment advice.
"""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query

from app.db import connect
from app.guidance.evaluate import check
from app.guidance.extract import EXTRACTOR_VERSION
from app.i18n import pick
from app.main import _company_id

router = APIRouter(tags=["companies"])

METRIC_LABELS = {      # (English, German), resolved per request with pick
    "revenue": ("Revenue", "Umsatzerlöse"), "revenue_growth": ("Revenue growth", "Umsatzwachstum"),
    "revenue_component": ("Revenue (part)", "Umsatzerlöse (Teil)"), "ebit": ("EBIT / operating profit", "EBIT / operatives Ergebnis"),
    "adjusted_ebit": ("Adjusted EBIT", "Bereinigtes EBIT"), "ebitda": ("EBITDA", "EBITDA"), "adjusted_ebitda": ("Adjusted EBITDA", "Bereinigtes EBITDA"),
    "ebit_margin": ("EBIT margin", "EBIT-Marge"), "adjusted_ebit_margin": ("Adjusted EBIT margin", "Bereinigte EBIT-Marge"),
    "ebitda_margin": ("EBITDA margin", "EBITDA-Marge"), "adjusted_ebitda_margin": ("Adjusted EBITDA margin", "Bereinigte EBITDA-Marge"),
    "gross_margin": ("Gross margin", "Bruttomarge"), "eps": ("Earnings per share", "Ergebnis je Aktie"),
    "net_income": ("Net income", "Jahresüberschuss"), "free_cash_flow": ("Free cash flow", "Freier Cashflow"),
    "capex": ("Capital expenditure", "Investitionsausgaben"), "dividend_per_share": ("Dividend per share", "Dividende je Aktie"),
    "orders": ("Orders", "Auftragseingang"), "ffo": ("FFO / AFFO", "FFO / AFFO"), "roe": ("Return on equity", "Eigenkapitalrendite"),
    "tax_rate": ("Tax rate", "Steuerquote"), "operating_expenses": ("Operating expenses", "Betriebliche Aufwendungen"),
    "unit_sales": ("Unit sales", "Absatz (Stück)"), "adjusted_eps": ("Adjusted EPS", "Bereinigtes Ergebnis je Aktie"),
    "adjusted_free_cash_flow": ("Adjusted free cash flow", "Bereinigter freier Cashflow"),
    "adjusted_net_income": ("Adjusted net income", "Bereinigter Jahresüberschuss"),
    "adjusted_revenue_growth": ("Revenue growth (adjusted)", "Umsatzwachstum (bereinigt)"),
    "adjusted_gross_margin": ("Adjusted gross margin", "Bereinigte Bruttomarge"),
}
DISCLAIMER = (("Outlook statements are the company's own forward-looking statements, read by rules from its reports. They are "
               "not analyst estimates and not investment advice. Each statement links to its sentence; check the source."),
              ("Prognoseaussagen sind die eigenen zukunftsgerichteten Aussagen des Unternehmens, regelbasiert aus seinen Berichten "
               "gelesen. Sie sind keine Analystenschätzungen und keine Anlageberatung. Jede Aussage verweist auf ihren Satz; die "
               "Quelle prüfen."))
METHOD = (("Rules (English and German): forecast section located by headings, forward-looking sentences that name a company "
           "metric, figures read as range, point or direction. Checked only for group-level, full-year, reported measures; "
           "organic, comparable, constant-currency and adjusted figures cannot be recomputed and are left unchecked."),
          ("Regeln (Englisch und Deutsch): Prognosebericht über Überschriften gefunden, zukunftsgerichtete Sätze, die eine "
           "Unternehmenskennzahl nennen, Zahlen als Spanne, Punktwert oder Richtung gelesen. Geprüft werden nur Konzernwerte für "
           "volle Geschäftsjahre und berichtete Größen; organische, vergleichbare, währungsbereinigte und bereinigte Zahlen lassen "
           "sich nicht nachrechnen und bleiben ungeprüft."))


def _metric_label(m: str) -> str:
    return pick(METRIC_LABELS.get(m)) or m.replace("_", " ").capitalize()


COLS = """g.id::text, g.company_id::text as company_id, g.filing_id::text as filing_id, g.source_kind, g.published_at, g.source_url,
          g.char_offset, g.page, g.fiscal_year, g.fiscal_period, g.scope, g.metric, g.line_item_code, g.kind, g.low, g.high,
          g.unit, g.currency, g.scale, g.direction, g.strength, g.basis, g.sentence, g.confidence, g.metrics_in_sentence,
          g.extractor_version, f.title as filing_title, f.released_at"""


def _num(v):
    return float(v) if v is not None else None


def _item(conn, r: dict, with_check: bool) -> dict:
    out = {k: r[k] for k in ("id", "source_kind", "fiscal_year", "fiscal_period", "scope", "metric", "kind", "unit", "currency",
                             "direction", "strength", "basis", "sentence", "page", "char_offset", "source_url")}
    out.update({"low": _num(r["low"]), "high": _num(r["high"]), "confidence": _num(r["confidence"]),
                "metric_label": _metric_label(r["metric"]),
                "published_at": r["published_at"].isoformat() if r["published_at"] else None,
                "filing": {"id": r["filing_id"], "title": r["filing_title"],
                           "released_at": r["released_at"].isoformat() if r["released_at"] else None},
                "viewer_path": (f"/filings/{r['filing_id']}" + (f"?offset={r['char_offset']}" if r["char_offset"] is not None else ""))})
    if with_check:
        out["check"] = check(conn, r)
    return out


def _track(items: list[dict]) -> dict:
    t = {"checked": 0, "met": 0, "beat": 0, "missed": 0, "above": 0, "below": 0, "pending": 0, "not_checkable": 0}
    for i in items:
        c = i.get("check") or {}
        st = c.get("status")
        if st in ("within", "above", "below"):
            t["checked"] += 1
            t[c["label"]] = t.get(c["label"], 0) + 1
        elif st:
            t[st] += 1
    return t


@router.get("/v1/companies/{key}/guidance", summary="Company outlook statements with source sentence and track record")
def company_guidance(key: str, fiscal_year: int | None = Query(None, ge=1990, le=2100),
                     metric: str | None = Query(None, max_length=40), checks: bool = Query(True),
                     limit: int = Query(200, ge=1, le=500)):
    with connect() as conn:
        cid = _company_id(conn, key)
        c = conn.execute("select id::text, name, slug from companies where id = %s", (cid,)).fetchone()
        rows = conn.execute(
            f"""select {COLS} from guidance_statements g join filings f on f.id = g.filing_id
                where g.company_id = %s and (%s::int is null or g.fiscal_year = %s) and (%s::text is null or g.metric = %s)
                order by g.published_at desc nulls last, g.scope = 'group' desc, g.char_offset nulls last
                limit %s""", (cid, fiscal_year, fiscal_year, metric, metric, limit)).fetchall()
        items = [_item(conn, r, checks) for r in rows]
    return {"company": c, "items": items, "total": len(items), "track_record": _track(items) if checks else None,
            "method": {"extractor_version": EXTRACTOR_VERSION, "rules": pick(METHOD)}, "disclaimer": pick(DISCLAIMER)}


def _mid(r: dict) -> float | None:
    lo, hi = _num(r["low"]), _num(r["high"])
    if lo is not None and hi is not None:
        return (lo + hi) / 2
    return lo if lo is not None else hi


@router.get("/v1/guidance/screen", summary="Companies that raised or lowered their outlook, or the latest outlook per company")
def guidance_screen(change: Literal["raised", "lowered", "changed", "latest"] = Query("changed"),
                    metric: str | None = Query(None, max_length=40), index: str | None = Query(None, max_length=20),
                    limit: int = Query(50, ge=1, le=500)):
    """A change compares two statements of the same company, metric, scope and period with different publication dates
    (midpoint of range or point). "latest" lists each company's most recent statement per metric."""
    with connect() as conn:
        rows = conn.execute(
            f"""select {COLS}, co.name as company_name, co.slug as company_slug
                from guidance_statements g join filings f on f.id = g.filing_id join companies co on co.id = g.company_id
                where g.kind in ('point', 'range') and (%s::text is null or g.metric = %s)
                  and (%s::text is null or exists (select 1 from index_members im where im.company_id = g.company_id
                                                    and im.index_code = upper(%s)))
                order by g.company_id, g.metric, g.scope, g.fiscal_year, g.fiscal_period, g.published_at""",
            (metric, metric, index, index)).fetchall()
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["company_id"], r["metric"], r["scope"], r["fiscal_year"], r["fiscal_period"]), []).append(r)
    out = []
    for (_, m, scope, fy, period), rs in groups.items():
        last = rs[-1]
        base = {"company": {"id": last["company_id"], "name": last["company_name"], "slug": last["company_slug"]},
                "metric": m, "metric_label": pick(METRIC_LABELS.get(m)) or m, "scope": scope, "fiscal_year": fy, "fiscal_period": period,
                "unit": last["unit"], "currency": last["currency"], "latest": {"low": _num(last["low"]), "high": _num(last["high"]),
                "published_at": last["published_at"].isoformat() if last["published_at"] else None, "sentence": last["sentence"],
                "filing_id": last["filing_id"]}}
        if change == "latest":
            out.append(base)
            continue
        dated = [r for r in rs if r["published_at"] is not None]
        if len(dated) < 2 or dated[-1]["published_at"] == dated[-2]["published_at"]:
            continue
        prev, cur = _mid(dated[-2]), _mid(dated[-1])
        if prev is None or cur is None or prev == cur:
            continue
        direction = "raised" if cur > prev else "lowered"
        if change in (direction, "changed"):
            out.append({**base, "change": direction, "previous": {"low": _num(dated[-2]["low"]), "high": _num(dated[-2]["high"]),
                        "published_at": dated[-2]["published_at"].isoformat(), "sentence": dated[-2]["sentence"]}})
    out.sort(key=lambda x: x["latest"]["published_at"] or "", reverse=True)
    return {"items": out[:limit], "total": len(out), "disclaimer": pick(DISCLAIMER)}
