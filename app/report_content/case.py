"""Investment case by rule: one sentence, value against price, arguments, what would change the view. No recommendation."""
from __future__ import annotations

import re

from app.report_content.hypotheses import p
from app.report_pdf.lang import L, is_en


def n2(x: float) -> str:
    if is_en():
        return f"{x:,.2f}".replace("-", "−")
    return f"{x:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".").replace("-", "−")


def values(m: dict) -> dict:
    """Values per share and price, from whichever calculation the report uses."""
    out = {"currency": m["currency"], "price": (m.get("price") or {}).get("close"), "price_date": (m.get("price") or {}).get("date"), "down": None, "base": None, "up": None, "method": None}
    if m["type"] == "full" and m.get("scenarios"):
        out.update({k: m["scenarios"]["items"][k]["per_share"] for k in ("down", "base", "up")}, method=L("Ertragswert in Anlehnung an IDW S 1", "Capitalised earnings value based on IDW S 1"))
    elif m["type"] == "financial" and (m.get("equity_value") or {}).get("items"):
        out.update({k: m["equity_value"]["items"][k].get("idw") for k in ("down", "base", "up")}, method=L("Ertragswert aus Eigenkapital und Rendite, in Anlehnung an IDW S 1", "Earnings value from equity and returns, based on IDW S 1"))
    mv = m.get("market_view") or {}
    out["market_view"] = (mv.get("dcf") or {}).get("per_share")
    known = [out[k] for k in ("down", "base", "up") if out[k]]
    out["low"], out["high"] = (min(known), max(known)) if known else (None, None)
    out["deviation"] = out["base"] / out["price"] - 1 if out["base"] and out["price"] else None
    return out


def thesis(m: dict, v: dict, hyp: list[dict]) -> str:
    sup, bad = (sum(h["status"] == s for h in hyp) for s in ("supported", "not_supported"))
    head = L(f"Von {len(hyp)} Annahmen sind {sup} durch Zahlen gestützt, {bad} nicht", f"Of {len(hyp)} assumptions, figures support {sup} and do not support {bad}")
    if v["base"] is None:
        return head + L("; ein Wert je Aktie ist nicht berechnet, weil Angaben fehlen.", ". There is no value per share because data are missing.")
    rng = L(f"{n2(v['low'])} bis {n2(v['high'])} {v['currency'] or ''}", f"{n2(v['low'])} to {n2(v['high'])} {v['currency'] or ''}").strip()
    if v["price"] is None:
        return head + L(f"; die Fortschreibung ergibt {rng} je Aktie, ein nutzbarer Kurs fehlt.", f". The extrapolation gives {rng} per share; a usable price is missing.")
    pos = "unter" if v["price"] > v["high"] else "über" if v["price"] < v["low"] else None
    if pos is None:
        return head + L(f"; der Kurs von {n2(v['price'])} liegt in der Spanne der Fortschreibung ({rng}).", f". The price of {n2(v['price'])} lies within the range of the extrapolation ({rng}).")
    return head + L(f"; die ganze Spanne der Fortschreibung ({rng}) liegt {pos} dem Kurs von {n2(v['price'])}.",
                    f". The whole range of the extrapolation ({rng}) lies {'below' if pos == 'unter' else 'above'} the price of {n2(v['price'])}.")


def arguments(m: dict, hyp: list[dict], plan: dict, v: dict) -> tuple[list[dict], list[dict]]:
    """Up to three for and three against, strongest first: hypotheses, plan checks, value, events. Nothing is added to fill up."""
    pro, con = [], []
    for h in hyp:
        if h["status"] == "supported":
            pro.append({"text": f"{h['statement']} {L('Stand', 'Latest')}: {h['measure_text']} {h['last_text']}.", "hypothesis": h["id"], "evidence": h["evidence_for"][:1]})
        elif h["status"] == "not_supported":
            con.append({"text": f"{L('Nicht gestützt', 'Not supported')}: {h['statement']} {L('Stand', 'Latest')}: {h['measure_text']} {h['last_text']}.", "hypothesis": h["id"], "evidence": h["evidence_against"][:1]})
    if v["deviation"] is not None and abs(v["deviation"]) >= 0.1:
        (pro if v["deviation"] > 0 else con).append({"text": L(f"Der Basiswert liegt {p(abs(v['deviation']), 0)} {'über' if v['deviation'] > 0 else 'unter'} dem Kurs.", f"The base value lies {p(abs(v['deviation']), 0)} {'above' if v['deviation'] > 0 else 'below'} the price."), "hypothesis": None, "evidence": []})
    for c in plan.get("checks") or []:
        if not c["ok"] and c["key"] in ("cash", "margin_peers", "growth", "capital", "capex_da"):
            con.append({"text": c["text"], "hypothesis": None, "evidence": []})
    q = m.get("qual") or {}
    ev = {e["id"]: e for e in q.get("evidence", [])}
    blocks = {b["key"]: b["items"] for c in q.get("chapters", []) for b in c["blocks"]}
    for i in blocks.get("flags", []):
        con.append({"text": ev[i]["text"], "hypothesis": None, "evidence": [i]})
    for h in hyp:       # an open assumption counts on the side most of its years are on; a tie is in neither list (chapter 5 shows it as open)
        if h["status"] == "open" and h["measure"] != "guidance":
            n_for, n_against = (len(re.findall(r"\b(?:19|20)\d{2}:", h.get(k) or "")) for k in ("numbers_for", "numbers_against"))     # "2023: 5,1 %, 2024: 4,0 %"
            if n_against > n_for:
                con.append({"text": L(f"Noch offen, eher dagegen: {h['statement']} Jahre dagegen: {h['numbers_against']}.", f"Still open, leaning against: {h['statement']} Years against: {h['numbers_against']}."), "hypothesis": h["id"], "evidence": []})
            elif n_for > n_against:
                pro.append({"text": L(f"Noch offen, eher dafür: {h['statement']} Jahre dafür: {h['numbers_for']}.", f"Still open, leaning for: {h['statement']} Years for: {h['numbers_for']}."), "hypothesis": h["id"], "evidence": []})
    for key, side, text in (("position", pro, L("Marktstellung, Aussage des Unternehmens", "Market position, as the company says")), ("strength", pro, L("Stärke, Aussage des Unternehmens", "Strength, as the company says")),
                            ("weakness", con, L("Belastung laut Bericht", "Burden according to the report")), ("risk_market", con, L("Risiko laut Bericht", "Risk according to the report"))):
        for i in blocks.get(key, [])[:1]:
            side.append({"text": f"{text}: „{ev[i]['text'][:220]}“", "hypothesis": None, "evidence": [i], "quote": True})
    return pro[:3], con[:3]


def must_be_true(m: dict) -> list[str]:
    g = m.get("gap")
    if not g:
        return []
    out, base = [], m["scenarios"]["items"]["base"]["drivers"]
    for k, text, old in (("implied_margin", L("eine dauerhafte Marge von", "a lasting margin of"), base["margin"]), ("implied_g0", L("ein Umsatzwachstum im ersten Planjahr von", "revenue growth in the first plan year of"), base["g0"]),
                         ("implied_g", L("ein dauerhaftes Wachstum nach der Planung von", "lasting growth after the plan of"), base["growth"]), ("implied_k", L("ein Zins von", "a required return of"), g["k"])):
        if g.get(k) is not None:
            out.append(L(f"Damit der Kurs passt, bräuchte es {text} {p(g[k])} statt {p(old)}. Alles andere bleibt gleich.", f"To match the price, it would take {text} {p(g[k])} instead of {p(old)}. Everything else stays the same."))
    return out or [L("Keine einzelne Annahme erklärt den Kurs in einem sinnvollen Bereich. Mehrere müssten sich zugleich ändern.", "No single assumption explains the price within a sensible range. Several would have to change at once.")]


def build(m: dict, hyp: list[dict], plan: dict, gaps: list[str]) -> dict:
    v = values(m)
    pro, con = arguments(m, hyp, plan, v)
    q = m.get("qual") or {}
    ev = {e["id"]: e for e in q.get("evidence", [])}
    blocks = {b["key"]: b["items"] for c in q.get("chapters", []) for b in c["blocks"]}
    cat = [i for k in ("pending", "dates") for i in blocks.get(k, [])][:4]
    risks = [i for k in ("risk_market", "risk_operations", "risk_financial", "risk_legal", "risk_cyber") for i in blocks.get(k, [])[:1]][:4]
    change = [f"{h['id']}: {h['measure_text']} {h['refuted_text']} ({h['horizon']})." if h["measure"] not in ("guidance", "none") else f"{h['id']}: {h['refuted_text']} ({h['horizon']})." for h in hyp]
    rec = None
    nar = m.get("narrative")        # only a research report the user confirmed reaches the report at all (jobs.narrative_for)
    if nar and (nar.get("recommendation") or {}).get("confirmed"):
        rec = nar["recommendation"]
    return {"thesis": thesis(m, v, hyp), "values": v, "for": pro, "against": con, "for_gap": max(0, 3 - len(pro)), "against_gap": max(0, 3 - len(con)), "catalysts": [i for i in cat if i in ev], "risks": [i for i in risks if i in ev],
            "must_be_true": must_be_true(m), "change_view": change, "gaps": gaps, "recommendation": rec, "recommendation_note": L("Keine Empfehlung. Sie steht hier nur, wenn der Nutzer sie selbst bestätigt hat.", "No recommendation. One appears here only if the user has confirmed it.")}
