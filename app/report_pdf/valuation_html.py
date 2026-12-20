"""Pages for the calculation parts beside the planning value: Marktsicht, equity value of financial companies, finance arm, plain reasons.
Tables made at import time hold (German, English) pairs; resolve them with T()."""
from __future__ import annotations

from app.report_pdf.charts import de, pct
from app.report_pdf.lang import L, T, is_en, million

LIMITS = {
    "short_history": ("Nur zwei Geschäftsjahre sind gespeichert. Das Wachstum ist deshalb auf −5 % bis +5 % begrenzt.",
                      "Only two fiscal years are stored. Growth is therefore limited to −5% to +5%."),
    "margin_years": ("Für eines der letzten drei Jahre fehlt die Marge. Der Schnitt nutzt die übrigen zwei.",
                     "The margin is missing for one of the last three years. The average uses the other two."),
    "margin_cycle": ("Die Marge der letzten drei Jahre weicht stark vom Üblichen ab oder enthält Verluste. Angesetzt ist die Mitte aus diesem Schnitt und dem mittleren Wert aller gespeicherten Jahre.",
                     "The margin of the last three years differs strongly from the usual level or includes losses. The plan uses the midpoint of this average and the median of all stored years."),
    "tax_statutory": ("Eine nutzbare eigene Steuerquote fehlt. Angesetzt ist der gesetzliche Satz des Sitzlandes (Damodaran, Ländertabelle).",
                      "A usable tax rate of the company's own is missing. The plan uses the statutory rate of the home country (Damodaran, country table)."),
    "pbt_estimated": ("Das Ergebnis vor Steuern fehlt. Es ist aus dem Jahresüberschuss und dem gesetzlichen Steuersatz zurückgerechnet.",
                      "Profit before tax is missing. It is worked back from net income and the statutory tax rate."),
    "minority_estimated": ("Der Gewinnanteil anderer Gesellschafter fehlt. Angesetzt ist ihr Anteil am Eigenkapital.",
                           "The share of profit of minority shareholders is missing. The plan uses their share of equity."),
    "shares_implied": ("Die Aktienzahl ist aus Gewinn und Gewinn je Aktie berechnet (gewichteter Durchschnitt).",
                       "The number of shares is calculated from earnings and earnings per share (weighted average)."),
    "shares_conflict": ("Die gespeicherte Aktienzahl passt nicht zum Gewinn je Aktie. Verwendet ist die daraus berechnete Zahl.",
                        "The stored number of shares does not match earnings per share. The number calculated from them is used."),
    "shares_earlier": ("Die Aktienzahl stammt aus einem Vorjahr und passt zum Gewinn je Aktie oder zur Dividende des letzten Jahres.",
                       "The number of shares comes from an earlier year. It matches earnings per share or the dividend of the last year."),
    "shares_text": ("Die Aktienzahl ist aus dem Satz des Geschäftsberichts über die Einteilung des Grundkapitals gelesen. Eigene Aktien sind nicht abgezogen.",
                    "The number of shares is read from the sentence of the annual report on how the share capital is divided. Treasury shares are not deducted."),
    "beta_peers": ("Das eigene Beta ist statistisch nicht belastbar. Angesetzt ist der mittlere Wert der Branchenklasse, an die eigene Verschuldung angepasst.",
                   "The company's own beta is not statistically reliable. The plan uses the median of its industry class, adjusted to the company's own debt."),
    "beta_market": ("Weder eigenes Beta noch Branchenwert sind belastbar. Angesetzt ist das Beta des Marktes (1,0).",
                    "Neither the own beta nor the industry value is reliable. The plan uses the beta of the market (1.0)."),
    "base_rate_substitute": ("Für die Währung ist keine Zinskurve gespeichert. Der Basiszins ist ein Ersatz aus zehnjährigen Staatsanleihen und dem Verlauf der Euro-Kurve.",
                             "No yield curve is stored for the currency. The base rate is a substitute from ten-year government bonds and the shape of the euro curve."),
    "captive": ("Das Finanzierungsgeschäft ist nicht getrennt lesbar. Planung und Wert gelten für den ganzen Konzern; das Eigenkapital muss mit der Bilanz wachsen.",
                "The financing business cannot be read separately. Plan and value cover the whole group; equity has to grow with the balance sheet."),
    "finance_arm": ("Industrie- und Finanzierungsgeschäft sind getrennt bewertet, nach den eigenen Tabellen des Berichts. Summe der Teile und Konzern sind abgeglichen.",
                    "The industrial and the financing business are valued separately, from the report's own tables. The sum of the parts is reconciled with the group."),
    "capex_cross": ("Investitionen oder Abschreibungen fehlen. Der Kapitalbedarf folgt allein aus dem betrieblichen Vermögen je Euro Umsatz.",
                    "Capital expenditure or depreciation is missing. The capital need follows from operating assets per euro of revenue alone.")}
LIMITS["finance_gains"] = ("Gewinne aus Anlagen im Finanzergebnis werden nicht fortgeschrieben. Nur Zinsen kehren jedes Jahr wieder.",
                           "Gains on investments in the financial result are not carried forward. Only interest comes back every year.")
LIMITS["fy_for_split"] = ("Neuere Quartale sind gespeichert, aber ohne Trennung von Industrie und Finanzierung. Die Rechnung nutzt deshalb das letzte volle Geschäftsjahr.",
                          "More recent quarters are stored, but without a split between industry and financing. The calculation therefore uses the last full fiscal year.")
LIMITS["outlook_not_used"] = ("Das Unternehmen nennt ein eigenes Wachstumsziel für das Geschäftsjahr. Die Planung startet mit den letzten vier Quartalen und nutzt es nicht; beide können voneinander abweichen.",
                              "The company gives its own growth target for the fiscal year. The plan starts with the last four quarters and does not use it; the two can differ.")
LIMITS["margin_trend"] = ("Die Marge bewegt sich seit drei Jahren in eine Richtung. Angesetzt ist deshalb das letzte Jahr, nicht der Schnitt. Der Trend wird nicht verlängert.",
                          "The margin has moved in one direction for three years. The plan therefore uses the last year, not the average. The trend is not extended.")
LIMITS["tax_converges"] = ("Die eigene Steuerquote liegt mehr als fünf Punkte über dem gesetzlichen Satz. Das kommt von Verlusten ohne Steuerentlastung und nicht abziehbaren Kosten, deren Gewicht mit dem Gewinn sinkt. Der Plan führt die Quote deshalb in gleichen Schritten auf den gesetzlichen Satz.",
                           "The company's own tax rate is more than five points above the statutory rate. That comes from losses without tax relief and costs that are not deductible, whose weight falls as profit grows. The plan therefore moves the rate in equal steps to the statutory rate.")
MISSING = {"check_failed": ("eine Rechnung, die die eigenen Prüfungen besteht; der Wert ist deshalb zurückgehalten", "a calculation that passes its own checks; the value is therefore held back"),
           "loss_year": ("ein Gewinn im letzten Jahr: Auf ein Verlustjahr lässt sich kein Wert stützen", "a profit in the last year: a value cannot rest on a loss year"),
           "margin_swing": ("eine stabile Marge: Sie schwankt in den letzten drei Jahren so stark, dass ein Wert nur genau aussähe",
                            "a stable margin: it swings so much over the last three years that a value would only look exact"),
           "paid_in": ("eine tragfähige Finanzierung: Das geplante Wachstum bräuchte viel mehr Geld, als das Unternehmen verdient",
                       "sustainable financing: the planned growth would need much more money than the company earns"),
           "far_from_price": ("ein plausibles Ergebnis: Die Rechnung liegt unter einem Fünftel oder über dem Doppelten des Kurses. Mindestens eine Annahme passt nicht zu diesem Unternehmen. Der Wert ist deshalb nicht belastbar",
                              "a plausible result: the calculation is below a fifth or above twice the share price. At least one assumption does not fit this company. The value is therefore not reliable"),
           "ebit": ("ein Ergebnis vor Steuern für mindestens zwei der letzten drei Jahre", "profit before tax for at least two of the last three years"),
           "history": ("mindestens zwei aufeinanderfolgende Geschäftsjahre mit Umsatz", "at least two consecutive fiscal years with revenue"),
           "no_value": ("ein positiver Wert aus den eigenen Ergebnissen (auf Verluste lässt sich kein Ertragswert stützen)", "a positive value from the company's own results (an earnings value cannot rest on losses)"),
           "shares": ("eine belastbare Aktienzahl (gespeichert, aus dem Bericht oder aus Gewinn je Aktie)", "a reliable number of shares (stored, from the report or from earnings per share)")}
KIND = {"a property company": ("ein Immobilienunternehmen", "a property company"), "a holding company": ("eine Beteiligungsgesellschaft", "a holding company")}
EXCLUDED = {"size": ("zu groß oder zu klein", "too large or too small"), "margin": ("Marge zu weit entfernt", "margin too far away"),
            "no_margin": ("keine positive Marge gespeichert", "no positive margin stored"), "no_market_value": ("kein nutzbarer Marktwert", "no usable market value")}
MULT = {"pe": ("Kurs-Gewinn", "Price to earnings"), "pb": ("Kurs-Buchwert", "Price to book"), "ev_ebit": ("Unternehmenswert zu EBIT", "Enterprise value to EBIT")}
SC_NAMES = (("Vorsicht", "Cautious"), ("Basis", "Base"), ("Zuversicht", "Optimistic"))


def faub_label(f: dict) -> str:
    y, m, d = f["from"].split("-")
    return L(f"IDW, Fachausschuss für Unternehmensbewertung und Betriebswirtschaft (FAUB), Empfehlung zur Marktrisikoprämie vom {d}.{m}.{y}",
             f"IDW, Expert Committee on Business Valuation and Economics (FAUB), recommendation on the market risk premium of {y}-{m}-{d}")


def peer_notes(pe: dict) -> str:
    ex = ", ".join(f"{n} {T(EXCLUDED.get(k, k))}" for k, n in (pe.get("excluded") or {}).items())
    return (f"{pe['note']}. " if pe.get("note") else "") + (L(f"Aussortiert: {ex}.", f"Left out: {ex}.") if ex else "")


def market_section(doc, esc) -> None:
    """Marktsicht: clearly apart from the value following IDW S 1."""
    m, mv = doc.m, doc.m.get("market_view")
    if not mv:
        return
    base = m["scenarios"]["items"]["base"]["per_share"]
    body = '<p class="lead">' + L("Diese Seite rechnet, wie viele Anleger rechnen: vor persönlichen Steuern und mit Vergleichswerten der Börse. Sie ist vom Ertragswert getrennt und ändert ihn nicht.",
                                  "This page calculates the way many investors do: before personal taxes and with market multiples of similar companies. It is kept apart from the earnings value and does not change it.") + "</p>"
    rows = [[L("<b>Ertragswert in Anlehnung an IDW S 1</b> (nach Steuern des Anlegers)", "<b>Earnings value based on IDW S 1</b> (after investor taxes)"), f"<b>{de(base, 2)}</b>", "", ""]]
    d = mv.get("dcf")
    if d:
        rows.append([L("Marktsicht: Zahlungsüberschüsse vor Steuern des Anlegers", "Market view: cash surpluses before investor taxes"), de(d["per_share"], 2),
                     L(f"Zins {pct(d['k'], 2)}, Wachstum danach {pct(d['growth'])}", f"Rate {pct(d['k'], 2)}, growth after the plan {pct(d['growth'])}"), ""])
    x = mv.get("dcf_last_margin")
    if x:
        rows.append([L("Dieselbe Rechnung mit der Marge des letzten Jahres", "The same calculation with last year's margin"), de(x["per_share"], 2),
                     L(f"Marge {pct(x['margin'])} statt {pct(m['drivers']['margin'])}", f"Margin {pct(x['margin'])} instead of {pct(m['drivers']['margin'])}"), ""])
    for k, a in (mv.get("multiples") or {}).items():
        rows.append([L(f"Vergleich: {T(MULT[k])}", f"Peers: {T(MULT[k])}"), de(a["per_share"], 2), L(f"mittlerer Wert {de(a['median'], 1)}, {a['n']} Unternehmen", f"median {de(a['median'], 1)}, {a['n']} companies"),
                     L(f"{de(a['ps_low'], 1)} bis {de(a['ps_high'], 1)}", f"{de(a['ps_low'], 1)} to {de(a['ps_high'], 1)}")])
    c = mv.get("consensus")
    if c and c.get("per_share"):
        cs = doc.src.other("consensus-eps", L(f"Vom Unternehmen zusammengestellte Analystenschätzungen, {c['on']}", f"Analyst estimates compiled by the company, {c['on']}"), c["url"] or "")
        rows.append([L(f"Konsens: Gewinn je Aktie {c['year']} mal Kurs-Gewinn der Vergleichsgruppe{cs}", f"Consensus: earnings per share {c['year']} times the peers' price to earnings{cs}"), de(c["per_share"], 2),
                     L(f"Gewinn je Aktie {de(c['eps'], 2)}", f"Earnings per share {de(c['eps'], 2)}"), ""])
    if m["price"]:
        rows.append([L("Kurs", "Share price"), de(m["price"]["close"], 2), "",
                     L(f"{de(m['price']['low_52w'], 1)} bis {de(m['price']['high_52w'], 1)} in 52 Wochen", f"{de(m['price']['low_52w'], 1)} to {de(m['price']['high_52w'], 1)} in 52 weeks")])
    body += doc.table(rows, [L(f"{esc(doc.cur)} je Aktie", f"{esc(doc.cur)} per share"), L("Wert", "Value"), L("Grundlage", "Basis"), L("Spanne", "Range")], "small")
    f = m.get("faub")
    ref = doc.src.other("faub", faub_label(f), f["url"]) if f else ""
    kp = doc.src.other("kpmg", L("KPMG, Kapitalkostenstudie 2024 (Erhebung 2023/2024), mittleres nachhaltiges Wachstum",
                                 "KPMG, cost of capital study 2024 (survey 2023/2024), average sustainable growth"))
    lo, hi = mv["mrp_range"]
    body += "<h3>" + L("Was hier anders ist", "What is different here") + "</h3><ul>" + \
        L(f"<li>Der Zins ist Basiszins plus Beta mal Prämie vor Steuern: Mitte von {pct(lo, 2)} bis {pct(hi, 2)}{ref}. Steuern des Anlegers sind nirgends abgezogen, weder bei den Zahlungen noch beim Zins.</li>",
          f"<li>The rate is the base rate plus beta times the premium before taxes: midpoint of {pct(lo, 2)} to {pct(hi, 2)}{ref}. Investor taxes are not deducted anywhere, neither from the payments nor from the rate.</li>") + \
        L(f"<li>Das Wachstum nach der Planung ist der Durchschnitt einer Umfrage{kp}. Im Ertragswert gilt der Wachstumsabschlag.</li>",
          f"<li>Growth after the plan is the average of a survey{kp}. The earnings value uses the growth deduction.</li>") + \
        L("<li>Gezählt wird, was nach dem Kapitalbedarf des Wachstums übrig bleibt. Abschreibungen auf Zukäufe, die nicht ersetzt werden, sind Geld in der Kasse.</li>",
          "<li>What counts is what is left after the capital that growth needs. Amortisation of acquisitions that is not replaced is cash in the till.</li>") + \
        L("<li>Vergleichswerte zeigen Preise, nicht Werte. Sind ähnliche Unternehmen teuer, wird auch dieses Ergebnis hoch.</li></ul>",
          "<li>Multiples show prices, not values. If similar companies are expensive, this result is high as well.</li></ul>")
    if f and "after_personal_tax" not in (f.get("verified") or []):
        body += "<p class='note'>" + L("Die Spanne nach Steuern ist nicht auf einer Seite des IDW geprüft.", "The range after taxes is not checked against a page of the IDW.") + "</p>"
    doc.section(L("Marktsicht", "Market view"), body, L("Teil B", "Part B"))


def equity_section(doc, esc) -> None:
    """Value from equity and return on equity: banks, insurers, property, holdings."""
    m, e = doc.m, doc.m.get("equity_value")
    if not e:
        return
    title = L("Wert aus Eigenkapital und Rendite", "Value from equity and returns")
    if e.get("missing"):
        from app.report_pdf.html import MISSING as ALL
        from app.report_pdf.html import tr      # its own texts are Pairs (German str with .en); ours are (German, English) tuples
        li = "".join(f"<li>{esc(tr(ALL.get(x, x)))}</li>" for x in e["missing"])
        doc.section(title, f"<div class='box'><p><b>{L('Ein Wert ist nicht berechnet.', 'No value is calculated.')}</b> {L('Es fehlt:', 'Missing:')}</p><ul>{li}</ul></div>", L("Teil A", "Part A"))
        return
    it, f = e["items"], e["faub"]
    body = '<p class="lead">' + L("Bei diesem Unternehmen zählt, welche Rendite das Eigenkapital bringt und wie viel davon für das Wachstum der Bilanz im Haus bleiben muss.",
                                  "For this company, what counts is the return its equity earns and how much of it has to stay in the company so the balance sheet can grow.") + "</p>"
    body += '<div class="box"><p>' + L("In Anlehnung an IDW S 1. Kein Gutachten eines Wirtschaftsprüfers.", "Based on IDW S 1. Not an expert opinion of an auditor.") + "</p></div>"

    def ps(k: str, v: str) -> str:
        return de(it[k][v], 2) if it[k].get(v) else L("kein positiver Wert", "no positive value")
    rows = [[L("Eigenkapitalrendite, Ausgangspunkt", "Return on equity, starting point")] + [pct(it[k]["roe"]) for k in ("down", "base", "up")],
            [L("<b>Ertragswert in Anlehnung an IDW S 1</b> (nach Steuern des Anlegers)", "<b>Earnings value based on IDW S 1</b> (after investor taxes)")] + [f"<b>{ps(k, 'idw')}</b>" for k in ("down", "base", "up")],
            [L("Marktsicht: Eigenkapital plus Übergewinne (vor Steuern des Anlegers)", "Market view: equity plus excess returns (before investor taxes)")] + [ps(k, "market") for k in ("down", "base", "up")]]
    if m["price"]:
        rows.append([L("Kurs", "Share price"), "", de(m["price"]["close"], 2), ""])
    body += doc.table(rows, [L(f"{esc(doc.cur)} je Aktie", f"{esc(doc.cur)} per share")] + [T(x) for x in SC_NAMES], "num")
    ref = doc.src.other("faub", faub_label(f), f["url"])
    bt, br = e["beta"], e["base_rate"]
    brs = doc.src.other("curve", L(f"{br['label']}, Stand {br['to']}", f"{br['label']}, as of {br['to']}"), br["url"])
    src = {"own": L(f"eigene Regression, {bt['n']} Monate", f"own regression, {bt['n']} months"), "peers": bt["market"], "market": L("Marktdurchschnitt", "market average")}[bt["source"]]
    body += "<h3>" + L("Regeln", "Rules") + "</h3><ul>" + \
        L(f"<li>Start ist das Eigenkapital der Aktionäre von {doc.money(e['equity'])}. Es wächst mit {pct(e['growth'])} im Jahr; dieser Teil des Gewinns bleibt im Unternehmen.</li>",
          f"<li>The start is shareholders' equity of {doc.money(e['equity'])}. It grows by {pct(e['growth'])} a year; this part of the profit stays in the company.</li>") + \
        L("<li>Liegt die Rendite über dem geforderten Satz, sinkt sie in zehn Jahren dorthin. Liegt sie darunter, bleibt sie, wo sie ist. Eine Besserung, die noch niemand gezeigt hat, wird nicht angesetzt.</li>",
          "<li>If the return is above the required rate, it falls to that rate over ten years. If it is below, it stays where it is. An improvement that nobody has shown yet is not assumed.</li>") + \
        L(f"<li>Zins nach Steuern {pct(e['k_after'], 2)}, vor Steuern {pct(e['k_before'], 2)}: Basiszins {pct(br['rate'], 2)}{brs}, Beta {de(bt['beta'], 2)} ({esc(src)}), Mitte der empfohlenen Prämie{ref}.</li>",
          f"<li>Rate after taxes {pct(e['k_after'], 2)}, before taxes {pct(e['k_before'], 2)}: base rate {pct(br['rate'], 2)}{brs}, beta {de(bt['beta'], 2)} ({esc(src)}), midpoint of the recommended premium{ref}.</li>") + \
        L(f"<li>Ausschüttung {pct(e['payout'], 0)}", f"<li>Payout {pct(e['payout'], 0)}") + \
        ("" if e["payout_stored"] else L(" (Vereinbarung, Dividenden sind nicht gespeichert)", " (convention, dividends are not stored)")) + \
        L(". Vorsicht und Zuversicht sind das untere und obere Viertel der eigenen Renditen.</li>", ". The cautious and the optimistic case are the lower and upper quarter of the company's own returns.</li>") + \
        L("<li>Aufsichtsrechtliches Kapital, stille Reserven und Sondereffekte sind nicht gesondert geprüft.</li></ul>",
          "<li>Regulatory capital, hidden reserves and one-off effects are not checked separately.</li></ul>")
    agg = e["peers"]["agg"]
    if agg:
        body += doc.table([[T(MULT[k]), de(a["median"], 1), str(a["n"]), de(a["per_share"], 2)] for k, a in agg.items()],
                          [L("Vergleichsgruppe", "Peer group"), L("mittlerer Wert", "median"), L("Unternehmen", "Companies"), L(f"{esc(doc.cur)} je Aktie", f"{esc(doc.cur)} per share")], "num small")
    doc.section(title, body, L("Teil A", "Part A"))


def arm_rows(doc) -> str:
    a = doc.m.get("finance_arm")
    if not a:
        return ""
    ref = "".join(doc.src.filing(s["filing_id"], s["page"]) for s in a["sources"][:2])
    return L(f"<h3>Finanzierungsgeschäft{ref}</h3><p>Das Finanzierungsgeschäft ist getrennt bewertet: Eigenkapital {doc.money(a['equity'])}, Rendite nach Steuern {pct(a['roe'])}. "
             f"Sein Ertragswert beträgt {doc.money(a['idw'])} und ist im Gesamtwert enthalten. Die Planung oben zeigt nur das Industriegeschäft. "
             "Gewinne und Eigenkapital beider Teile ergeben zusammen die Konzernzahlen des Berichts.</p>",
             f"<h3>Financing business{ref}</h3><p>The financing business is valued separately: equity {doc.money(a['equity'])}, return after taxes {pct(a['roe'])}. "
             f"Its earnings value is {doc.money(a['idw'])} and is included in the total value. The plan above shows only the industrial business. "
             "Profits and equity of both parts add up to the group figures of the report.</p>")


def base_line(m: dict, day, esc) -> str:
    """Which figures the report rests on, with their date."""
    if not m.get("period_end"):
        return ""
    if m.get("basis") == "ttm":
        q = (m.get("ltm") or {}).get("balance") == "quarter"
        bal = L("Bilanz vom selben Tag.", "Balance sheet of the same day.") if q else L("Bilanz vom letzten Geschäftsjahr.", "Balance sheet of the last fiscal year.")
        return '<p class="note">' + L(f"Grundlage: die letzten vier Quartale bis {day(m['period_end'])} (Meldungen an die US-Börsenaufsicht). {bal}",
                                      f"Basis: the last four quarters to {day(m['period_end'])} (filings with the US Securities and Exchange Commission). {bal}") + "</p>"
    fy = m.get("base") or str(m["period_end"])[:4]      # a report without revenue lines has no base year, its balance sheet still has a date
    return '<p class="note">' + L(f"Grundlage: Geschäftsjahr {fy}, endete am {day(m['period_end'])}. Neuere vollständige Zahlen sind nicht gespeichert.",
                                  f"Basis: fiscal year {fy}, ended on {day(m['period_end'])}. No more recent complete figures are stored.") + "</p>"


def now_rows(m: dict) -> list[list[str]]:
    """The ratios of the company's own page, with their period. Empty when there are none."""
    n, out = m.get("now") or {}, []
    for k, name in (("pe", L("Kurs-Gewinn-Verhältnis", "Price-earnings ratio")), ("pb", L("Kurs-Buchwert-Verhältnis", "Price-to-book ratio")), ("ev_ebitda", L("Unternehmenswert zu EBITDA", "Enterprise value to EBITDA"))):
        x = n.get(k) or {}
        if x.get("value") is not None:
            end = (".".join(reversed(x["end"].split("-"))) if not is_en() else x["end"]) if x.get("end") else ""
            when = L("vier Quartale bis ", "four quarters to ") if x["basis"] == "ttm" else L("Bilanz vom ", "balance sheet of ") if x["basis"] == "quarter" or k == "pb" else L("Geschäftsjahr bis ", "fiscal year to ")
            out.append([f"{name} ({when}{end})", de(x["value"], 1)])
    y = (n.get("dividend_yield") or {}).get("value")
    if y:
        out.append([L("Dividendenrendite (letztes Geschäftsjahr)", "Dividend yield (last fiscal year)"), pct(y) if y >= 0.0005 else L("unter 0,1 %", "below 0.1%")])
    return out


def bridge_section(doc, esc) -> None:
    """Why the first plan year differs from the last period."""
    b = doc.m.get("bridge")
    if not b:
        return
    rows = [[esc(s["text"]), de(s["value"] / 1e6, 0) if i == 0 else ("+" if s["value"] > 0 else "") + de(s["value"] / 1e6, 0)] for i, s in enumerate(b["steps"])] + \
        [[f"<b>{L('Erstes Planjahr', 'First plan year')}</b>", f"<b>{de(b['end'] / 1e6, 0)}</b>"]]
    up = (b["change"] or 0) >= 0
    ch = pct(abs(b["change"] or 0.0), 0)
    body = '<p class="lead">' + L(f"Das erste Planjahr liegt {ch} {'über' if up else 'unter'} der letzten Periode. Jeder Schritt hat einen Grund.",
                                  f"The first plan year is {ch} {'above' if up else 'below'} the last period. Each step has a reason.") + "</p>"
    body += doc.table(rows, [L(f"Ergebnis der Aktionäre, {million(esc(doc.cur))}", f"Earnings of shareholders, {million(esc(doc.cur))}"), ""], "num")
    body += "<ul>" + L("<li>Gewinne aus Anlagen und Wertpapieren kommen nicht sicher wieder. Die Planung lässt sie weg.</li><li>Die Marge startet beim letzten Stand. Sie geht in gleichen Schritten zur dauerhaften Marge, weil sich ein Niveau nicht in einem Jahr ändert.</li><li>Hohes Wachstum hält selten lange. Der Teil über 15 % zählt im ersten Jahr halb und halbiert sich danach jedes Jahr.</li>",
                       "<li>Gains on investments and securities do not reliably come back. The plan leaves them out.</li><li>The margin starts at its last level. It moves in equal steps to the lasting margin, because a level does not change within one year.</li><li>High growth rarely lasts long. The part above 15% counts half in the first year and halves every year after that.</li>") + "</ul>"
    doc.section(L("Vom letzten Ergebnis zum ersten Planjahr", "From the last result to the first plan year"), body, L("Teil B", "Part B"))
