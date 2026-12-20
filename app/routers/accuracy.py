"""Public track record: consensus surprises, guidance outcomes and own signals (app/accuracy, docs/methods/accuracy.md).

GET /v1/accuracy                         overall: consensus per metric, guidance, signals per rule and horizon
GET /v1/accuracy/breakdown               the same counts by company, index, sector (OICS) or metric
GET /v1/companies/{key}/accuracy         one company: consensus surprises of the last periods, guidance, signals

Shares (hit rate, share above the consensus, ...) come with a 95 % Wilson interval and only from MIN_N resolved cases
on; below that the response has the counts and rate null. Consensus values are research material published by the
issuers and signal returns are derived from provider prices: shown here, not part of the bulk export.
"""
from __future__ import annotations

import time
from typing import Literal

from fastapi import APIRouter, Query

from app.accuracy import MIN_N, RULE_VERSION
from app.accuracy import summary as S
from app.accuracy.signals import HORIZONS, RULES, horizon_text
from app.db import connect
from app.i18n import lang, pick, tl
from app.main import _company_id

router = APIRouter(tags=["analysis"])

CACHE_S = 300
_CACHE: dict[tuple, tuple[float, dict]] = {}
Origin = Literal["all", "live", "reconstructed"]


def method() -> dict:
    return {
        "min_n": MIN_N, "rule_version": RULE_VERSION, "doc": "docs/methods/accuracy.md",
        "consensus": tl(
            "Each company-compiled consensus value dated before the report is compared with the figure that report first "
            "published (not a later restatement). Surprise = (actual - consensus) / |consensus|; in line within ±1 %. Of several "
            "snapshots before one report the latest counts. Adjusted measures, other currencies and unclear units are void.",
            "Jeder vom Unternehmen zusammengestellte Konsenswert mit Datum vor dem Bericht wird mit der Zahl verglichen, die dieser "
            "Bericht zuerst veröffentlichte (nicht mit einer späteren Anpassung). Überraschung = (Ist - Konsens) / |Konsens|; im "
            "Rahmen innerhalb von ±1 %. Von mehreren Ständen vor einem Bericht zählt der letzte. Bereinigte Größen, andere Währungen "
            "und unklare Einheiten sind nicht prüfbar."),
        "guidance": tl(
            "Each outlook statement published before the figures it describes, checked by the rule shown with it (range with "
            "rounding tolerance, point ± 5 %, direction against the prior year).",
            "Jede Prognoseaussage, die vor den beschriebenen Zahlen veröffentlicht wurde, geprüft nach der angegebenen Regel "
            "(Spanne mit Rundungstoleranz, Punktwert ± 5 %, Richtung gegenüber dem Vorjahr)."),
        "signals": tl(
            "Rules fixed when a signal is recorded and checked after 6 and 12 months: excess return of the share over its "
            "benchmark index from the first close after the signal day. Yes, no, or void when a price or index level is missing. "
            "Live: recorded before the outcome could be known. Reconstructed: recomputed later from point-in-time data (a "
            "backtest, with survivorship bias).",
            "Regeln, die beim Erfassen eines Signals feststehen und nach 6 und 12 Monaten geprüft werden: Überrendite der Aktie "
            "gegenüber ihrem Vergleichsindex ab dem ersten Schlusskurs nach dem Signaltag. Ja, nein oder ungültig, wenn ein Kurs "
            "oder Indexstand fehlt. Live: erfasst, bevor das Ergebnis feststehen konnte. Rekonstruiert: später aus Daten zum "
            "damaligen Zeitpunkt nachgerechnet (Rückrechnung, mit Survivorship-Bias)."),
        "share": tl(f"Shares with a 95 % Wilson interval from {MIN_N} resolved cases on; below that only counts.",
                    f"Anteile mit 95-%-Wilson-Intervall ab {MIN_N} entschiedenen Fällen; darunter nur Anzahlen."),
        "rules": [{"signal": s, "label": S.signal_label(s), "expectation": exp, "text": pick(text),
                   "horizons": [{"months": h, "text": pick(horizon_text(h))} for h in HORIZONS]} for s, (exp, text) in RULES.items()],
    }


def _where(alias: str, index: str | None, sector: str | None, cid: str | None) -> tuple[str, list]:
    conds, params = [], []
    if index:
        conds.append(f"exists (select 1 from index_members m where m.company_id = {alias}.company_id and m.index_code = upper(%s))")
        params.append(index)
    if sector:
        conds.append(f"exists (select 1 from companies c2 where c2.id = {alias}.company_id and split_part(c2.oics_code, '.', 1) = upper(%s))")
        params.append(sector)
    if cid:
        conds.append(f"{alias}.company_id = %s")
        params.append(cid)
    return (" and " + " and ".join(conds)) if conds else "", params


def _cons_rows(conn, w: str, p: list, extra: str = "", extra_cols: str = "") -> list[dict]:
    return conn.execute(f"""select a.metric, a.status, a.direction, a.surprise_pct, a.abs_pct_error {extra_cols}
                            from accuracy_consensus a {extra} where a.last_before_report {w}""", p).fetchall()


def _guid_rows(conn, w: str, p: list, extra: str = "", extra_cols: str = "") -> list[dict]:
    return conn.execute(f"""select a.metric, a.status, a.label {extra_cols} from accuracy_guidance a {extra} where true {w}""", p).fetchall()


def _sig_rows(conn, w: str, p: list, origin: str, extra: str = "", extra_cols: str = "") -> list[dict]:
    o = "" if origin == "all" else " and a.origin = %s"
    return conn.execute(f"""select a.signal, a.horizon_months, a.origin, a.status, a.excess_return {extra_cols}
                            from accuracy_signals a {extra} where true {w}{o}""", p + ([] if origin == "all" else [origin])).fetchall()


def _cached(key: tuple, fn) -> dict:
    hit = _CACHE.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    out = fn()
    _CACHE[key] = (time.monotonic(), out)
    return out


@router.get("/v1/accuracy", summary="Track record: consensus surprises, guidance outcomes and own signals")
def accuracy(origin: Origin = Query("all", description="signals: live, reconstructed (backtest) or all"),
             index: str | None = Query(None, max_length=20, description="index code, e.g. DAX"),
             sector: str | None = Query(None, max_length=4, pattern="^[A-Za-z]{2,4}$", description="OICS sector, e.g. HC")):
    def build():
        w, p = _where("a", index, sector, None)
        with connect() as conn:
            cons, guid, sig = _cons_rows(conn, w, p), _guid_rows(conn, w, p), _sig_rows(conn, w, p, origin)
        return {"filters": {"origin": origin, "index": index.upper() if index else None, "sector": sector.upper() if sector else None},
                "consensus": {"overall": S.consensus_stats(cons), "by_metric": S.consensus_by_metric(cons)},
                "guidance": {"overall": S.guidance_stats(guid),
                             "by_metric": [{"metric": m, **S.guidance_stats(rs)} for m, rs in sorted(S.group(guid, lambda r: r["metric"]).items())]},
                "signals": S.signals_by_rule(sig), "method": method(), "disclaimer": pick(DISCLAIMER)}
    return _cached(("summary", origin, index, sector, lang()), build)


DISCLAIMER = ("A record of past checks, for research and teaching; not investment advice. Past hit rates do not predict future ones.",
              "Eine Aufstellung vergangener Prüfungen, für Forschung und Lehre; keine Anlageberatung. Frühere Trefferquoten sagen "
              "nichts über künftige aus.")

BY = {
    "company": ("join companies c on c.id = a.company_id", ", c.slug as g_key, c.name as g_label"),
    "index": ("join index_members im on im.company_id = a.company_id", ", im.index_code as g_key, im.index_code as g_label"),
    "sector": ("join companies c on c.id = a.company_id", ", coalesce(split_part(c.oics_code, '.', 1), '') as g_key, coalesce(split_part(c.oics_code, '.', 1), '') as g_label"),
    "metric": ("", ", a.metric as g_key, a.metric as g_label"),
}


@router.get("/v1/accuracy/breakdown", summary="Track record by company, index, sector or metric")
def breakdown(kind: Literal["consensus", "guidance", "signals"] = Query("signals"),
              by: Literal["company", "index", "sector", "metric"] = Query("index"),
              signal: str | None = Query(None, max_length=40), horizon: int | None = Query(None, ge=1, le=36),
              origin: Origin = Query("all"), index: str | None = Query(None, max_length=20),
              sector: str | None = Query(None, max_length=4, pattern="^[A-Za-z]{2,4}$"),
              limit: int = Query(100, ge=1, le=500)):
    """One row per group with the counts; the share only from the minimum number of cases on. A company in several
    indices counts in each. by=metric is for consensus and guidance; for signals it groups by rule."""
    def build():
        w, p = _where("a", index, sector, None)
        join, cols = BY[by]
        if kind == "signals" and by == "metric":
            cols = ", a.signal as g_key, a.signal as g_label"
        with connect() as conn:
            if kind == "consensus":
                rows, stats = _cons_rows(conn, w, p, join, cols), S.consensus_stats
            elif kind == "guidance":
                rows, stats = _guid_rows(conn, w, p, join, cols), S.guidance_stats
            else:
                extra_w, extra_p = "", []
                if signal:
                    extra_w += " and a.signal = %s"
                    extra_p.append(signal)
                if horizon:
                    extra_w += " and a.horizon_months = %s"
                    extra_p.append(horizon)
                rows, stats = _sig_rows(conn, w + extra_w, p + extra_p, origin, join, cols), S.signal_stats
        out = []
        for key, rs in S.group(rows, lambda r: (r["g_key"], r["g_label"])).items():
            label = key[1]
            if by == "metric":
                label = S.signal_label(key[0]) if kind == "signals" else S.metric_label(key[0])
            out.append({"key": key[0] or None, "label": label, **stats(rs)})
        size = (lambda x: x["checked"]) if kind == "guidance" else (lambda x: x["n"]) if kind == "consensus" else (lambda x: x["yes"] + x["no"])
        out.sort(key=lambda x: (-size(x), x["label"] or ""))
        return {"kind": kind, "by": by, "items": out[:limit], "total": len(out), "min_n": MIN_N}
    return _cached(("breakdown", kind, by, signal, horizon, origin, index, sector, limit, lang()), build)


def _num(v):
    return float(v) if v is not None else None


@router.get("/v1/companies/{key}/accuracy", summary="One company's track record: consensus surprises, guidance outcomes, signals")
def company_accuracy(key: str, periods: int = Query(8, ge=1, le=40)):
    with connect() as conn:
        cid = _company_id(conn, key)
        cons = conn.execute(
            """select a.metric, a.label, a.fiscal_year, a.period, a.as_of, a.consensus_mean, a.n_analysts, a.actual, a.currency,
                      a.reported_on, a.report_filing_id::text as report_filing_id, a.surprise_pct, a.abs_error, a.abs_pct_error,
                      a.direction, a.status, a.void_reason, a.recorded_before_report, a.line_item_code, a.snapshot_id::text as snapshot_id
               from accuracy_consensus a where a.company_id = %s and a.last_before_report
               order by a.reported_on desc nulls first, a.fiscal_year desc, a.period desc, a.metric""", (cid,)).fetchall()
        guid = conn.execute("select metric, status, label from accuracy_guidance where company_id = %s", (cid,)).fetchall()
        sig = conn.execute(
            """select a.signal, a.origin, a.issued_on, a.horizon_months, a.expectation, a.rule, a.basis, a.due_on, a.benchmark_code,
                      a.start_date, a.end_date, a.stock_return, a.benchmark_return, a.excess_return, a.status, a.void_reason
               from accuracy_signals a where a.company_id = %s order by a.issued_on desc, a.signal, a.horizon_months limit 60""",
            (cid,)).fetchall()
        sig_all = conn.execute("select status, excess_return from accuracy_signals where company_id = %s", (cid,)).fetchall()
    resolved = [r for r in cons if r["status"] == "resolved"]
    surprises = [{**{k: r[k] for k in ("metric", "label", "fiscal_year", "period", "as_of", "n_analysts", "currency", "reported_on",
                                       "report_filing_id", "direction", "recorded_before_report", "line_item_code", "snapshot_id")},
                  "metric_label": S.metric_label(r["metric"]), "consensus": _num(r["consensus_mean"]), "actual": _num(r["actual"]),
                  "surprise_pct": _num(r["surprise_pct"]), "abs_pct_error": _num(r["abs_pct_error"])} for r in resolved]
    periods_seen: list[tuple] = []
    for s in surprises:
        p = (s["fiscal_year"], s["period"])
        if p not in periods_seen:
            periods_seen.append(p)
    keep = set(periods_seen[:periods])
    return {
        "company_id": cid,
        "consensus": {"surprises": [s for s in surprises if (s["fiscal_year"], s["period"]) in keep],
                      "pending": [{"metric": r["metric"], "metric_label": S.metric_label(r["metric"]), "label": r["label"],
                                   "fiscal_year": r["fiscal_year"], "period": r["period"], "as_of": r["as_of"],
                                   "consensus": _num(r["consensus_mean"])} for r in cons if r["status"] == "pending"],
                      "void": [{"metric": r["metric"], "label": r["label"], "fiscal_year": r["fiscal_year"], "period": r["period"],
                                "reason": S.reason(r["void_reason"])} for r in cons if r["status"] == "void"],
                      "summary": S.consensus_stats(cons)},
        "guidance": S.guidance_stats(guid),
        "signals": {"items": [{**dict(r), "label": S.signal_label(r["signal"]), "void_reason": S.reason(r["void_reason"]),
                               "rule_text": pick(RULES[r["signal"]][1]) if r["signal"] in RULES else r["rule"]} for r in sig],
                    "summary": S.signal_stats(sig_all)},
        "min_n": MIN_N, "share_rule": method()["share"], "disclaimer": pick(DISCLAIMER),
        "note": tl("Consensus values are compiled and published by the company; shown for research, not redistributed.",
                   "Konsenswerte stellt das Unternehmen zusammen und veröffentlicht sie; für die Forschung gezeigt, nicht weitergegeben."),
    }

