"""Three to five testable hypotheses. Without AI only by rule, from figures and stated targets. The status follows from numbers alone.

status: supported | open | not_supported | not_testable. A hypothesis of the AI run uses the same measures and the same test."""
from __future__ import annotations

import re
from statistics import median

from app.report_content import metrics as M
from app.report_pdf.lang import L, T, is_en, na

STATUS = {"supported": ("gestützt", "supported"), "open": ("offen", "open"), "not_supported": ("nicht gestützt", "not supported"), "not_testable": ("nicht prüfbar", "not testable")}
DRIVER = {"growth": ("Wachstum", "Growth"), "margin": ("Marge", "Margin"), "cash": ("Geldzufluss", "Cash inflow"), "return": ("Rendite auf das Kapital", "Return on capital"), "risk": ("Finanzrisiko", "Financial risk"),
          "guidance": ("Ziel des Unternehmens", "Company target")}
RULE, AI = ("Regel", "Rule"), ("KI-Text, geprüft", "AI text, checked")      # origin of a hypothesis, as printed
# which passages of chapter 2 speak about a driver: by topic, not by judgement
TOPIC = {"growth": (("targets", "demand", "outlook", "opportunities", "guidance", "pending"), ("weakness", "competition", "risk_market", "substitutes")),
         "margin": (("position", "strength", "barriers"), ("competition", "buyers", "suppliers", "costs", "weakness")),
         "cash": ((), ("buyers", "weakness")), "return": (("strategy", "capital", "position"), ("competition", "substitutes")),
         "risk": (("risk_overall",), ("risk_financial", "risk_legal")), "guidance": (("outlook", "record", "guidance"), ("outlook_risk", "risk_market"))}
MEASURES = {"growth": "growth", "ebit_margin": "margin", "net_margin": "margin", "cash_conversion": "cash", "roe": "return", "roic": "return", "net_debt_ebitda": "risk", "equity_ratio": "risk"}


# a passage belongs to a driver only when it speaks about it, and to a side only when its words point there
WORDS = {"growth": r"revenue|sales|demand|growth|grow|order|market share|umsatz|nachfrage|wachs|auftrag|absatz", "margin": r"margin|price|pricing|cost|profitab|efficien|marge|preis|kosten|profit|ertrag",
         "cash": r"cash|receivable|collect|working capital|payment|inventor|zahlung|forderung|geldfluss|cashflow|vorrät", "return": r"invest|capital|return|capacity|acqui|rendite|kapital|investition|kapazität",
         "risk": r"debt|liquidity|financ|covenant|rating|interest rate|credit|schuld|liquidit|finanzier|zins|kredit", "guidance": r"expect|outlook|target|forecast|guidance|erwart|prognose|ziel|ausblick"}
UP = re.compile(r"increas|grow|grew|strong|improv|higher|expand|record|lead|gain|steig|stieg|wachs|wuchs|stark|verbesser|höher|führend|ausbau|rekord|zugenommen", re.I)
DOWN = re.compile(r"decreas|declin|lower|weak|adverse|risk|uncertain|pressure|loss|reduc|fail|shortage|competit|harm|difficult|sink|sank|rückgang|schwäch|niedriger|risik|unsicher|druck|verlust|belast|wettbewerb|engpass|verfehl|gefähr", re.I)


def fits(driver: str, side: str, text: str) -> bool:
    """Does the passage speak about the driver, and do its words point to this side more than to the other? Pure."""
    if not re.search(WORDS.get(driver, r"(?!)"), text, re.I):
        return False
    up, down = len(UP.findall(text)), len(DOWN.findall(text))
    return up > down if side == "evidence_for" else down > up


def p(x: float, n: int = 1) -> str:
    if is_en():
        return f"{x * 100:.{n}f}".replace("-", "−") + "%"
    return f"{x * 100:.{n}f}".replace(".", ",").replace("-", "−") + " %"


def t(x: float) -> str:
    if is_en():
        return f"{x:.1f}".replace("-", "−") + " times"
    return f"{x:.1f}".replace(".", ",").replace("-", "−") + "-fach"


def status_text(st: str) -> str:
    return T(STATUS[st])


def is_ai(h: dict) -> bool:
    return h.get("origin") in AI


def show(measure: str, x: float) -> str:
    return t(x) if measure in M.TIMES else p(x)


def judge(series: dict[int, float], base: int, op: str, threshold: float) -> tuple[str, list[str], list[str]]:
    """(status, years for, years against). Supported: the last year and most of the last three fit. Not supported: neither."""
    ys = [y for y in (base - 2, base - 1, base) if y in series]
    if base not in series or len(ys) < 2:
        return "not_testable", [], []
    ok = {y: (series[y] >= threshold - 1e-9 if op == ">=" else series[y] <= threshold + 1e-9) for y in ys}
    good, bad = [y for y in ys if ok[y]], [y for y in ys if not ok[y]]
    st = "supported" if ok[base] and len(good) > len(ys) / 2 else "not_supported" if not ok[base] and len(bad) > len(ys) / 2 else "open"
    return st, [str(y) for y in good], [str(y) for y in bad]


def make(hid: str, measure: str, op: str, threshold: float, statement: str, why: str, horizon: str, ratios: dict, base: int | None, origin: str | None = None, extra: dict | None = None) -> dict:
    s = ratios.get(measure) or {}
    st, good, bad = judge(s, base, op, threshold) if base else ("not_testable", [], [])
    word = (L("mindestens", "at least") if op == ">=" else L("höchstens", "at most"))
    names = {str(y): y for y in s}
    num = lambda ys: ", ".join(f"{y}: {show(measure, s[names[y]])}" for y in ys)  # noqa: E731
    return {"id": hid, "statement": statement, "why": why, "driver": MEASURES[measure], "driver_text": T(DRIVER[MEASURES[measure]]), "measure": measure, "measure_text": M.label(measure), "formula": M.formula(measure), "op": op,
            "threshold": threshold, "threshold_text": f"{word} {show(measure, threshold)}", "refuted_text": L(f"{'unter' if op == '>=' else 'über'} {show(measure, threshold)} in zwei Jahren in Folge", f"{'below' if op == '>=' else 'above'} {show(measure, threshold)} in two years in a row"),
            "last": s.get(base), "last_text": show(measure, s[base]) if base in s else na(),
            "horizon": horizon, "origin": origin or T(RULE), "status": st, "status_text": status_text(st), "numbers_for": num(good), "numbers_against": num(bad), "missing": M.NEEDS[measure] if st == "not_testable" else [], "evidence_for": [], "evidence_against": [], **(extra or {})}


def by_rule(m: dict, ratios: dict, qual: dict | None) -> list[dict]:
    """Candidates in a fixed order; at least three, at most five."""
    base, out = m["base"], []
    fin = m["type"] == "financial"
    nxt = (L("in den nächsten drei Jahren", "in the next three years") if m.get("basis") == "ttm" else L(f"{base + 1} bis {base + 3}", f"{base + 1} to {base + 3}")) if base else L("offen", "open")

    def avg5(k: str) -> float | None:
        s = M.summary(ratios.get(k) or {}, base) if base else None
        return s["avg"] if s else None

    goal = None if fin else target(qual, base)
    if goal:
        out.append(goal)
    if fin:
        k = (m.get("equity_value") or {}).get("k_before")
        if k and base in (ratios.get("roe") or {}):
            out.append(make("H", "roe", ">=", k, L(f"Das Unternehmen verdient auf sein Eigenkapital mindestens {p(k)}.", f"The company earns at least {p(k)} on its equity."),
                              L("So viel verlangen Anleger. Liegt die Rendite darunter, ist das Eigenkapital an der Börse weniger wert als in der Bilanz.", "This is what investors ask for. If the return is lower, the market values the equity below its book value."), nxt, ratios, base))
        a = avg5("roe")
        if a is not None:
            out.append(make("H", "roe", ">=", a, L(f"Die Eigenkapitalrendite bleibt mindestens auf dem Schnitt der Jahre davor ({p(a)}).", f"Return on equity stays at least at the average of the years before ({p(a)})."),
                              L("Die Rendite entscheidet, wie viel jeder Euro Eigenkapital wert ist.", "The return decides what each unit of equity is worth."), nxt, ratios, base))
        e = avg5("equity_ratio")
        if e is not None:
            out.append(make("H", "equity_ratio", ">=", e * 0.95, L(f"Das Polster aus Eigenkapital schrumpft nicht (Quote mindestens {p(e * 0.95)}).", f"The equity cushion does not shrink (ratio at least {p(e * 0.95)})."),
                              L("Weniger Polster heißt mehr Risiko und weniger Ausschüttung.", "A smaller cushion means more risk and lower payouts."), nxt, ratios, base))
    else:
        s = ratios.get("growth") or {}
        hist = [s[y] for y in sorted(s)][-6:-1]
        if len(hist) >= 2:
            rows = (((m.get("scenarios") or {}).get("items") or {}).get("base") or {}).get("rows") or []
            plan = (rows[2]["revenue"] / rows[0]["revenue"] * (1 + rows[0]["growth"])) ** (1 / 3) - 1 if len(rows) >= 3 and rows[0]["revenue"] > 0 else None
            # a test that nobody expects to be met tests nothing: never above what the plan assumes, and not above 15 % without a plan
            g = min(median(hist), plan) if plan is not None else 0.0
            how = L("Ohne Planung prüft der Bericht nur, ob der Umsatz hält.", "Without a plan the report only tests whether revenue holds.") if plan is None else \
                L("So viel setzt die Planung im Schnitt der nächsten drei Jahre an.", "This is what the plan assumes on average for the next three years.") if g == plan else \
                L("So schnell war das mittlere Jahr der Vergangenheit.", "This is how fast the middle year of the past was.")
            st = L(f"Der Umsatz wächst im Jahr um mindestens {p(g)}.", f"Revenue grows by at least {p(g)} a year.") if g > 0 else L("Der Umsatz schrumpft nicht.", "Revenue does not shrink.") if g == 0 else \
                L(f"Der Umsatz fällt im Jahr um höchstens {p(-g)}.", f"Revenue falls by at most {p(-g)} a year.")
            out.append(make("H", "growth", ">=", g, st, how + L(" Wachstum bestimmt, wie groß die künftigen Überschüsse werden.", " Growth decides how large future surpluses become."), nxt, ratios, base))
        key = "ebit_margin" if base in (ratios.get("ebit_margin") or {}) else "net_margin"
        a = avg5(key)
        if a is not None:
            s3 = ratios.get(key) or {}
            below = all(s3.get(y) is not None and s3[y] < a for y in (base - 1, base))
            up = below and s3[base] > s3[base - 1]
            st = L(f"Die {M.label(key)} kehrt zum Schnitt der Jahre davor zurück ({p(a)}).", f"The {M.label(key)} returns to the average of the years before ({p(a)}).") if below else \
                L(f"Die {M.label(key)} bleibt mindestens auf dem Schnitt der Jahre davor ({p(a)}).", f"The {M.label(key)} stays at least at the average of the years before ({p(a)}).")
            h = make("H", key, ">=", a, st, L("Die Marge wirkt auf jeden Euro Umsatz. Sie ist meist der stärkste Hebel auf den Wert.", "The margin acts on every unit of revenue. It is usually the strongest lever on the value."), nxt, ratios, base)
            if up and h["status"] == "not_supported":      # still below the average, but on the way back: not decided
                h["status"], h["status_text"] = "open", status_text("open")
            out.append(h)
        out.append(make("H", "cash_conversion", ">=", 1.0, L("Der Gewinn kommt als Geld an.", "Profit turns into cash."),
                        L("Nur Geld kann ausgeschüttet oder investiert werden. Bleibt es aus, ist der Gewinn weniger wert.", "Only cash can be paid out or invested. Without it, profit is worth less."), nxt, ratios, base))
        k = ((m.get("market_view") or {}).get("dcf") or {}).get("k")
        if k and base in (ratios.get("roic") or {}):
            out.append(make("H", "roic", ">=", k, L(f"Das eingesetzte Kapital bringt mehr als den geforderten Zins ({p(k)}).", f"The capital employed earns more than the required return ({p(k)})."), L("Nur dann schafft Wachstum Wert.", "Only then does growth create value."), nxt, ratios, base))
        if base in (ratios.get("net_debt_ebitda") or {}):
            out.append(make("H", "net_debt_ebitda", "<=", 3.0, L("Die Schulden bleiben tragbar (übliche Schwelle: das Dreifache des EBITDA).", "Debt stays bearable (usual limit: three times EBITDA)."),
                            L("Hohe Schulden machen das Eigenkapital anfälliger und teurer.", "High debt makes equity more fragile and more expensive."), nxt, ratios, base))
        elif avg5("equity_ratio") is not None:
            e = avg5("equity_ratio")
            out.append(make("H", "equity_ratio", ">=", e * 0.9, L(f"Die Eigenkapitalquote sinkt nicht deutlich (mindestens {p(e * 0.9)}).", f"The equity ratio does not fall much (at least {p(e * 0.9)})."), L("Weniger Eigenkapital heißt mehr Risiko.", "Less equity means more risk."), nxt, ratios, base))
    # named as not testable instead of left out: the reader sees what is missing
    for k, thr, st, why in (("roe", 0.0, L("Das Unternehmen verdient Geld auf sein Eigenkapital.", "The company earns money on its equity."), L("Ohne Gewinn gibt es nichts zu verteilen.", "Without profit there is nothing to pay out.")),
                            ("growth", 0.0, L("Der Umsatz schrumpft nicht.", "Revenue does not shrink."), L("Ohne Umsatz kein Überschuss.", "No revenue, no surplus.")),
                            ("cash_conversion", 1.0, L("Der Gewinn kommt als Geld an.", "Profit turns into cash."), L("Nur Geld kann ausgeschüttet werden.", "Only cash can be paid out.")),
                            ("equity_ratio", 0.0, L("Das Eigenkapital bleibt positiv.", "Equity stays positive."), L("Es fängt Verluste auf.", "It absorbs losses."))):
        if len(out) >= 3:
            break
        if fin and k in ("growth", "cash_conversion"):
            continue
        if not any(h["measure"] == k for h in out):
            out.append(make("H", k, ">=", thr, st, why, nxt, ratios, base))
    out = out[:5]
    used: set[str] = set()
    for i, h in enumerate(out, 1):
        h["id"] = f"H{i}"
        link(h, qual, used)
    return out


def target(qual: dict | None, base: int | None) -> dict | None:
    """The company's own stated target; open until the year is reported. Earlier hits and misses are evidence."""
    if not qual or not base:
        return None
    ev = {e["id"]: e for e in qual["evidence"]}
    ch = {c["key"]: {b["key"]: b["items"] for b in c["blocks"]} for c in qual["chapters"]}
    cond = [ev[i] for i in (ch.get("catalysts") or {}).get("conditions", []) if i in ev]
    if not cond:
        return None
    c = cond[0]
    text = re.split(r"gelten: |(?:apply|hold): ", c["text"])[-1].rstrip(".")
    year = re.search(r"(?:Geschäftsjahr|fiscal year|financial year) (\d{4})", c["text"])
    return {"id": "H", "statement": L(f"Das Unternehmen erreicht sein eigenes Ziel: {text}.", f"The company meets its own target: {text}."),
            "why": L("Ein verfehltes Ziel senkt Planung und Vertrauen, ein übertroffenes hebt sie.", "A missed target lowers the plan and trust; a target beaten raises them."), "driver": "guidance", "driver_text": T(DRIVER["guidance"]), "measure": "guidance",
            "measure_text": L("Ziel laut Unternehmen", "Company target"), "formula": L("gemeldeter Wert gegen genanntes Ziel", "reported value against the stated target"), "op": ">=", "threshold": None, "threshold_text": text,
            "refuted_text": L("gemeldeter Wert liegt unter dem Ziel", "reported value is below the target"), "last": None, "last_text": L("noch nicht gemeldet", "not yet reported"),
            "horizon": year.group(1) if year else c["text"].split("Geschäftsjahr ")[-1][:4], "origin": T(RULE), "status": "open", "status_text": status_text("open"), "numbers_for": "", "numbers_against": "", "missing": [], "evidence_for": list(c.get("based_on") or []), "evidence_against": []}


def link(h: dict, qual: dict | None, used: set[str] | None = None) -> None:
    """Passages of chapter 2 on the same topic, kept apart by topic. A passage alone never changes the status."""
    if not qual:
        return
    used = used if used is not None else set()
    texts = {e["id"]: e.get("text") or "" for e in qual["evidence"]}
    for side in ("evidence_for", "evidence_against"):      # each passage once in the whole report
        h[side] = [i for i in h[side] if i not in used and not used.add(i)]
    blocks: dict[str, list[str]] = {}
    for c in qual["chapters"]:
        for b in c["blocks"]:
            blocks.setdefault(b["key"], []).extend(b["items"])
    pro, con = TOPIC[h["driver"]]
    for side, keys in (("evidence_for", pro), ("evidence_against", con)):
        for k in keys:
            hit = next((i for i in blocks.get(k, []) if i not in used and fits(h["driver"], side, texts.get(i, ""))), None)
            if hit and len(h[side]) < 2:
                h[side].append(hit)
                used.add(hit)


def from_ai(items: list[dict], m: dict, ratios: dict) -> list[dict]:
    """Checked hypotheses of the AI run: statement and evidence from there, test and status from here."""
    out = []
    for x in items:
        if x["measure"] in MEASURES:
            h = make("H", x["measure"], x["op"], x["threshold"], x["statement"], x["why"], x["horizon"], ratios, m["base"], T(AI))
        else:
            h = {"id": "H", "statement": x["statement"], "why": x["why"], "driver": "guidance", "driver_text": L("Geschäft", "Business"), "measure": "none", "measure_text": L("keine Kennzahl gespeichert", "no stored ratio"), "formula": "", "op": "",
                 "threshold": None, "threshold_text": x.get("test") or L("nicht messbar", "not measurable"), "refuted_text": L("nicht messbar", "not measurable"), "last": None, "last_text": na(), "horizon": x["horizon"], "origin": T(AI),
                 "status": "not_testable", "status_text": status_text("not_testable"), "numbers_for": "", "numbers_against": "", "missing": [L("eine gespeicherte Kennzahl", "a stored ratio")]}
        h["evidence_for"], h["evidence_against"] = list(x["for"]), list(x["against"])
        out.append(h)
    for i, h in enumerate(out[:5], 1):
        h["id"] = f"H{i}"
    return out[:5]


def build(m: dict, ratios: dict) -> list[dict]:
    qual = m.get("qual")
    ai = ((qual or {}).get("ai") or {}).get("hypotheses") or []
    made = from_ai(ai, m, ratios) if len(ai) >= 3 else []
    return made or by_rule(m, ratios, qual)
