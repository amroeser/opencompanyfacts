"""Aggregates of the track record (app.accuracy): shares with a Wilson interval from MIN_N resolved cases on, else
only the counts. Used by app.routers.accuracy."""
from __future__ import annotations

from statistics import fmean

from app.accuracy import MIN_N, median, share
from app.accuracy.consensus import HIGHER_IS_BETTER as CONS_HIB
from app.guidance.evaluate import HIGHER_IS_BETTER as GUID_HIB
from app.i18n import pick

METRIC_LABELS = {
    "revenue": ("Revenue", "Umsatz"), "ebit": ("EBIT", "EBIT"), "ebitda": ("EBITDA", "EBITDA"),
    "net_income": ("Net income", "Konzernergebnis"), "eps": ("Earnings per share", "Ergebnis je Aktie"),
    "dps": ("Dividend per share", "Dividende je Aktie"), "capex": ("Capital expenditure", "Investitionen"),
    "fcf": ("Free cash flow", "Freier Cashflow"), "net_debt": ("Net debt", "Nettoverschuldung"),
}
SIGNAL_LABELS = {
    "fair_value_under": ("Fair value well above the price", "Fairer Wert deutlich über dem Kurs"),
    "fair_value_over": ("Fair value well below the price", "Fairer Wert deutlich unter dem Kurs"),
    "piotroski_high": ("Piotroski F-score 8-9", "Piotroski-F-Score 8-9"),
    "piotroski_low": ("Piotroski F-score 0-2", "Piotroski-F-Score 0-2"),
    "dss_strong": ("Decision support: strong", "Entscheidungshilfe: stark"),
    "dss_weak": ("Decision support: weak", "Entscheidungshilfe: schwach"),
}
VOID_DE = {
    "not an estimate (count of analysts)": "kein Schätzwert (Zahl der Analysten)",
    "no consensus mean": "kein Konsens-Mittelwert",
    "adjusted measure: cannot be recomputed from reported figures": "bereinigte Größe: aus berichteten Zahlen nicht nachrechenbar",
    "no reported figure for this period in the database": "keine berichtete Zahl für diesen Zeitraum in der Datenbank",
    "unit not stated and no earlier figure to read the scale from": "Einheit nicht angegeben und keine frühere Zahl, aus der sich die Größenordnung ablesen lässt",
    "consensus is zero": "Konsens ist null",
    "no close after the signal day": "kein Schlusskurs nach dem Signaltag",
    "no close near the due day": "kein Schlusskurs nahe dem Stichtag",
    "no benchmark index level": "kein Stand des Vergleichsindex",
    "published on or after the report with the figures it describes": "am oder nach dem Bericht mit den beschriebenen Zahlen veröffentlicht",
}


def reason(text: str | None) -> str | None:
    """A stored (English) void reason in the request's language; reasons with a value inside keep the English text."""
    if not text:
        return text
    if text.startswith("consensus and reported figure differ"):
        return pick((text, "Konsens und berichtete Zahl liegen um mehr als das Fünffache auseinander: andere Definition oder Einheit"))
    if text.startswith("consensus in another currency"):
        return pick((text, "Konsens in einer anderen Währung als die berichteten Zahlen"))
    if text.startswith("unit '"):
        return pick((text, "Einheit ist kein Geldbetrag"))
    return pick((text, VOID_DE.get(text, text)))


def _pct(x):
    return None if x is None else round(x, 2)


def consensus_stats(rows: list[dict]) -> dict:
    """rows: accuracy_consensus rows (last_before_report). Counts always; median surprise, mean absolute % error and the
    share above the consensus only from MIN_N resolved values on."""
    res = [r for r in rows if r["status"] == "resolved"]
    n = len(res)
    count = {k: sum(1 for r in res if r["direction"] == k) for k in ("beat", "miss", "inline", "above", "below")}
    out = {"n": n, "void": sum(1 for r in rows if r["status"] == "void"), "pending": sum(1 for r in rows if r["status"] == "pending"),
           "counts": count, "above_consensus": share(count["beat"] + count["above"], n),
           "below_consensus": share(count["miss"] + count["below"], n),
           "median_surprise_pct": None, "mean_abs_pct_error": None}
    out["void_share"] = share(out["void"], n + out["void"])
    if n >= MIN_N:
        out["median_surprise_pct"] = _pct(median([r["surprise_pct"] for r in res]))
        errs = [r["abs_pct_error"] for r in res if r["abs_pct_error"] is not None]
        out["mean_abs_pct_error"] = _pct(fmean(errs)) if errs else None
    return out


def guidance_stats(rows: list[dict]) -> dict:
    chk = [r for r in rows if r["status"] in ("within", "above", "below")]
    hib = [r for r in chk if r["metric"] in GUID_HIB]
    met = sum(1 for r in chk if r["status"] == "within")
    out = {"checked": len(chk), "met": met,
           "beat": sum(1 for r in chk if r["label"] == "beat"), "missed": sum(1 for r in chk if r["label"] == "missed"),
           "above": sum(1 for r in chk if r["status"] == "above"), "below": sum(1 for r in chk if r["status"] == "below"),
           **{k: sum(1 for r in rows if r["status"] == k) for k in ("pending", "not_checkable", "void")}}
    out["met_share"] = share(met, len(chk))
    out["met_or_beat_share"] = share(sum(1 for r in hib if r["status"] == "within" or r["label"] == "beat"), len(hib))
    return out


def signal_stats(rows: list[dict]) -> dict:
    c = {k: sum(1 for r in rows if r["status"] == k) for k in ("yes", "no", "void", "open")}
    decided = [r for r in rows if r["status"] in ("yes", "no")]
    out = {**c, "hit_rate": share(c["yes"], len(decided)), "void_share": share(c["void"], len(decided) + c["void"]),
           "mean_excess_return": None, "median_excess_return": None}
    if len(decided) >= MIN_N:
        ex = [r["excess_return"] for r in decided if r["excess_return"] is not None]
        out["mean_excess_return"] = fmean(ex) if ex else None
        out["median_excess_return"] = median(ex)
    return out


def group(rows: list[dict], key) -> dict:
    out: dict = {}
    for r in rows:
        out.setdefault(key(r), []).append(r)
    return out


def metric_label(m: str) -> str:
    return pick(METRIC_LABELS.get(m)) or m.replace("_", " ")


def signal_label(s: str) -> str:
    return pick(SIGNAL_LABELS.get(s)) or s


def consensus_by_metric(rows: list[dict]) -> list[dict]:
    g = group(rows, lambda r: r["metric"])
    order = list(METRIC_LABELS)
    return [{"metric": m, "label": metric_label(m), "more_is_better": m in CONS_HIB, **consensus_stats(rs)}
            for m, rs in sorted(g.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 99)]


def signals_by_rule(rows: list[dict]) -> list[dict]:
    from app.accuracy.signals import RULES
    g = group(rows, lambda r: (r["signal"], r["horizon_months"], r["origin"]))
    order = list(RULES)
    out = []
    for (sig, h, origin), rs in sorted(g.items(), key=lambda kv: (order.index(kv[0][0]) if kv[0][0] in order else 99, kv[0][1], kv[0][2])):
        out.append({"signal": sig, "label": signal_label(sig), "horizon_months": h, "origin": origin,
                    "expectation": RULES[sig][0] if sig in RULES else None, **signal_stats(rs)})
    return out
