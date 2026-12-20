"""Ratios of the last years as numbered facts: the only numbers an AI hypothesis may use as a threshold besides quoted text."""
from __future__ import annotations

from app.report_content import hypotheses as H
from app.report_content import metrics as M
from app.report_pdf.lang import L


def figure_facts(conn, company_id: str) -> list[dict]:
    from app.report_pdf import data
    m = data.build(conn, company_id)
    r, base, out = M.ratios(m), m["base"], []
    if not base:
        return []
    for k in H.MEASURES:
        s = M.summary(r.get(k) or {}, base)
        if s:
            ys = [y for y in sorted(r[k])][-4:]
            avg = L(f"; Schnitt der {s['years']} Jahre davor: {H.show(k, s['avg'])}", f"; average of the {s['years']} years before: {H.show(k, s['avg'])}") if s["avg"] is not None else ""
            out.append({"id": f"M{len(out) + 1}", "kind": "figure", "text": f"{M.label(k)}: " + ", ".join(f"{y}: {H.show(k, r[k][y])}" for y in ys) + avg + ".",
                        "source": {"type": "table", "title": L("Kennzahlen aus gespeicherten Abschlüssen, Open Company Facts", "Ratios from stored accounts, Open Company Facts")}})
    return out
