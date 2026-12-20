"""Plausibility checks that run on every report. A failed check is a warning in the report; the ones in HOLD take the value out.

Pure: the model of the report (m, with m["content"] when it is built) -> list of {key, level: "warn" | "hold", text}."""
from __future__ import annotations

from datetime import date

from app.report_pdf.lang import L

HOLD = {"value_parts", "scenario_order", "balance", "plan_unexplained", "bad_figure"}
TOP = ("Vorsitz (CEO)", "Chief Executive Officer", "Finanzen (CFO)", "Chief Financial Officer")


def _v(m: dict, code: str, y) -> float | None:
    d = m["v"].get(code) or {}
    return d.get(y, d.get(str(y)))


def run(m: dict, stored: dict[str, float] | None = None) -> list[dict]:
    out: list[dict] = []

    def add(key: str, text: str) -> None:
        out.append({"key": key, "level": "hold" if key in HOLD else "warn", "text": text})
    b = m.get("base")
    if b:
        rev, ta, eq, ni, nip = (_v(m, c, b) for c in ("revenue", "total_assets", "equity_parent", "net_income", "net_income_parent"))
        if ta is not None and ta <= 0:
            add("bad_figure", L("Die Bilanzsumme ist nicht positiv.", "Total assets are not positive."))
        if eq is not None and ta and eq > ta * 1.001:
            add("bad_figure", L("Das Eigenkapital ist größer als die Bilanzsumme.", "Equity is larger than total assets."))
        if ni and nip and ni * nip < 0 and abs(nip) > 0.05 * abs(ni):
            add("sign", L("Jahresüberschuss und Anteil der Aktionäre haben verschiedene Vorzeichen.", "Net income and the shareholders' share of it have different signs."))
        if rev and nip and abs(nip) > 1.5 * rev and m["type"] == "full":
            add("sign", L("Der Gewinn ist viel größer als der Umsatz.", "Profit is much larger than revenue."))
        tax, pbt = _v(m, "income_tax", b), _v(m, "profit_before_tax", b)
        if None not in (tax, pbt, ni) and abs(pbt) > 0 and abs(pbt - tax - ni) > 0.15 * abs(pbt) and not m.get("limits", []).count("pbt_estimated"):
            add("profit_chain", L("Ergebnis vor Steuern minus Steuern ergibt nicht den Jahresüberschuss. Ein Grund kann ein aufgegebener Bereich sein.", "Profit before tax minus tax does not give net income. One reason can be a discontinued business."))
        eps = ((m.get("now") or {}).get("eps") or {}).get("value")
        if eps and nip and m.get("shares") and eps * nip > 0 and not 0.7 <= (nip / m["shares"]) / eps <= 1.4:
            add("eps", L("Gewinn je Aktie passt nicht zu Gewinn und Aktienzahl.", "Earnings per share do not match profit and the number of shares."))
    if m.get("period_end") and m["period_end"] > m["date"]:
        add("dates", L("Das Ende der Grundlage liegt nach dem Bewertungstag.", "The end of the base period is after the valuation date."))
    if m.get("period_end") and (date.fromisoformat(m["date"]) - date.fromisoformat(m["period_end"])).days > 480:
        add("old_base", L("Die Grundlage ist älter als 16 Monate.", "The base period is older than 16 months."))
    for k, x in (m.get("now") or {}).items():      # the app's own page must show the same
        s = (stored or {}).get(k)
        if s is not None and x.get("value") is not None and abs(x["value"] - s) > 0.005 * max(abs(s), 1e-9):
            add("app_differs", L(f"Die Kennzahl {k} weicht von der Seite des Unternehmens ab.", f"The ratio {k} differs from the company's page."))
    if m["type"] == "full":
        it, val = m["scenarios"]["items"], m["value"]
        ps = [it[k]["per_share"] for k in ("down", "base", "up")]
        known = [x for x in ps if x is not None]
        if known != sorted(known) and not m["scenarios"].get("changed"):
            add("scenario_order", L("Die Szenarien sind nicht geordnet.", "The scenarios are not in order."))
        parts = val["operating"] + (val["non_operating"] or 0.0) + (val.get("other_parts") or 0.0)
        if abs(parts - val["equity_value"]) > 1e-6 * abs(parts) or (m["shares"] and abs(val["equity_value"] / m["shares"] - val["per_share"]) > 1e-6 * abs(val["per_share"])):
            add("value_parts", L("Die Teile ergeben nicht den Wert.", "The parts do not add up to the value."))
        br = m.get("bridge")
        if br:
            if abs(br["rest"]) > 0.001 * abs(br["start"] or 1.0):
                add("plan_unexplained", L("Der Schritt vom letzten Ergebnis zum ersten Planjahr ist nicht erklärt.", "The step from the last result to the first plan year is not explained."))
            elif br["change"] is not None and abs(br["change"]) > 0.25:
                add("plan_step", L(f"Das Ergebnis des ersten Planjahres liegt {abs(br['change']) * 100:.0f} % {'über' if br['change'] > 0 else 'unter'} der letzten Periode. Die Gründe stehen in der Überleitung.",
                      f"The result of the first plan year is {abs(br['change']) * 100:.0f}% {'above' if br['change'] > 0 else 'below'} the last period. The reasons are in the bridge."))
        d = m["drivers"]
        lo, hi = it["down"]["drivers"]["margin"], it["up"]["drivers"]["margin"]
        if d.get("margin0") is not None and not m["scenarios"].get("changed") and not lo - 1e-9 <= d["margin0"] <= hi + 1e-9:
            add("scenario_reality", L("Die Margen der Szenarien schließen die letzte Periode nicht ein.", "The margins of the scenarios do not include the last period."))
    c = m.get("content") or {}
    plan = c.get("plan") or {}
    if plan.get("available"):
        for x in plan.get("checks", []):
            if x["key"] == "balance" and not x["ok"]:
                add("balance", x["text"])
            if x["key"] in ("cash", "finance") and not x["ok"]:
                add("cash", x["text"])
        if plan.get("kind") == "integrated":
            for r in plan["rows"]:
                if r["cash"] < -1.0:
                    add("cash", L(f"Die Zahlungsmittel sind im Planjahr {r['year']} negativ.", f"Cash is negative in plan year {r['year']}."))
                    break
    q = m.get("qual") or {}
    names: dict[str, list[str]] = {}
    for e in q.get("evidence", []):
        if e.get("kind") == "people" or str(e.get("id", "")).startswith("P"):
            for role in TOP:
                for part in str(e.get("text", "")).split(","):
                    if role in part and "Co-" not in part:
                        names.setdefault(role, []).append(part.strip())
    for role, xs in names.items():
        if len(set(xs)) > 1:
            add("roles", L(f"Mehrere Personen tragen dieselbe Rolle: {role}.", f"Several people hold the same role: {role}."))
    seen: set[str] = set()
    for h in c.get("hypotheses") or []:
        for i in [*h.get("evidence_for", []), *h.get("evidence_against", [])]:
            k = i if isinstance(i, str) else str(i.get("id") or i.get("text"))
            if k in seen:
                add("duplicate_quote", L("Ein Beleg steht bei mehreren Annahmen.", "One piece of evidence is used for several assumptions."))
            seen.add(k)
        if h.get("measure") == "growth" and (h.get("threshold") or 0) > 0.40:
            add("threshold", L("Die Prüfschwelle für das Wachstum ist unrealistisch hoch.", "The test threshold for growth is unrealistically high."))
    uniq, keys = [], set()
    for x in out:
        if (x["key"], x["text"]) not in keys:
            keys.add((x["key"], x["text"]))
            uniq.append(x)
    return uniq


def apply(m: dict, rebuild, stored: dict[str, float] | None = None) -> dict:
    """Runs the checks; a held value becomes a short report that names the reason."""
    m["checks"] = run(m, stored)
    if m["type"] == "full" and any(x["level"] == "hold" for x in m["checks"]):
        m["type"], m["missing"] = "short", ["check_failed"]
        m.pop("bridge", None)
        rebuild(m)
    return m
