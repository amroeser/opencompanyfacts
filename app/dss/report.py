"""Output layer (Röser 2026, section 3.2.4): category outputs O_k = γ_k(D_k, S_k, C_k, P) and the assembled report.

Each category "agent" is a deterministic function that turns the category's data, score and criteria into short
sentences with a source. The optional LLM synthesis (app.dss.llm) only rephrases these items with citations.
`build` runs the whole pipeline for one company; the profile-independent analysis is cached for an hour.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

from app.dss import CITATION, hedging, llm, risk, scoring, sentiment
from app.dss.profile import PROFILES
from app.dss.scoring import PROFILE_DE
from app.i18n import lang, tl

_CACHE: dict[str, tuple[float, dict]] = {}
TTL = 3600
DISCLAIMER = ("Teaching tool after Röser (2026). Not investment advice, not a recommendation to buy, hold or sell, and not "
              "a MiFID II suitability assessment. Scores are rule-based and depend on the data available in this instance.",
              "Lehrwerkzeug nach Röser (2026). Keine Anlageberatung, keine Empfehlung zum Kauf, Halten oder Verkauf und keine "
              "Geeignetheitsprüfung nach MiFID II. Die Scores folgen festen Regeln und hängen von den in dieser Instanz "
              "verfügbaren Daten ab.")
SENTIMENT_DE = {"positive": "positiv", "neutral": "neutral", "negative": "negativ"}
ZONE_DE = {"safe": "sichere", "grey": "graue", "distress": "gefährdete"}


def _de(text: str) -> str:
    """Decimal comma in German text."""
    return text.replace(".", ",") if lang() == "de" else text


def pct(x: float | None, digits: int = 1) -> str:
    if x is None:
        return tl("n/a", "k. A.")
    return f"{x * 100:.{digits}f}%" if lang() != "de" else f"{x * 100:.{digits}f} %".replace(".", ",")


def _num(x: float | None) -> str:
    return tl("n/a", "k. A.") if x is None else _de(f"{x:.2f}")


def _line(text: str, source: str | None = None) -> dict:
    return {"text": text, "source": source}


# ---------------------------------------------------------------- category agents
def agent_fundamentals(scores: dict, cat: dict | None, profile: str) -> dict:
    if not cat:
        if scores.get("has_financials"):
            return {"lines": [_line(tl("Standardised figures exist, but too few inputs (such as net income, operating cash flow or "
                                       "share count) to compute the quality, Piotroski or Altman score, so fundamentals are not scored.",
                                       "Standardisierte Kennzahlen liegen vor, aber zu wenige Eingaben (etwa Jahresüberschuss, "
                                       "operativer Cashflow oder Aktienzahl) für den Qualitäts-, Piotroski- oder Altman-Score, "
                                       "daher werden die Fundamentaldaten nicht bewertet."))]}
        return {"lines": [_line(tl("No standardised financial statements yet, so fundamentals are not scored.",
                                   "Noch keine standardisierten Abschlüsse, daher werden die Fundamentaldaten nicht bewertet."))]}
    src = tl(f"filing {scores.get('source_filing_id')}", f"Bericht {scores.get('source_filing_id')}") \
        if scores.get("source_filing_id") else tl("Open Company Facts scores", "Scores von Open Company Facts")
    fy = scores.get("fiscal_year")
    lines = []
    q = scores.get("quality") or {}
    if q.get("value") is not None:
        lines.append(_line(tl(f"Quality score {q['value']:.0f}/100 ({q.get('zone')}) for fiscal year {fy}.",
                              f"Qualitätsscore {q['value']:.0f}/100 ({q.get('zone')}) für das Geschäftsjahr {fy}."), src))
    f = scores.get("piotroski") or {}
    if f.get("value") is not None:
        lines.append(_line(tl(f"Piotroski F-score {f['value']:.0f} of 9 ({f.get('zone')}).",
                              f"Piotroski-F-Score {f['value']:.0f} von 9 ({f.get('zone')})."), src))
    z = scores.get("altman") or {}
    if z.get("zone"):
        lines.append(_line(tl(f"Altman Z-score {z['value']:.2f}, {z['zone']} zone (book-value variant).",
                              f"Altman-Z-Score {_num(z['value'])}, {ZONE_DE.get(z['zone'], z['zone'])} Zone (Buchwertvariante)."), src))
    b = scores.get("beneish") or {}
    if b.get("zone") == "possible manipulator":
        lines.append(_line(tl("Beneish M-score flags possible earnings manipulation: a screening signal, not proof.",
                              "Der Beneish-M-Score weist auf eine mögliche Ergebnismanipulation hin: ein Prüfsignal, kein Beweis."), src))
    if profile == "averse" and z.get("zone") in ("grey", "distress"):
        lines.append(_line(tl("For a risk-averse profile the Altman zone calls for particular caution.",
                              "Für ein risikoscheues Profil mahnt die Altman-Zone zu besonderer Vorsicht.")))
    return {"lines": lines}


def agent_risk(r: dict, cat: dict | None, profile: str) -> dict:
    if not r.get("available"):
        return {"lines": [_line(tl(f"Risk metrics unavailable: {r.get('reason')}.", f"Risikokennzahlen nicht verfügbar: {r.get('reason')}."))]}
    src = tl(f"daily prices {r['from']} to {r['to']} (opt-in price provider)",
             f"Tageskurse {r['from']} bis {r['to']} (optionaler Kursanbieter)")
    v = r["volatility"]
    eg = r["egarch"]
    bt = r["backtest"]["levels"]["0.99"]
    lines = [
        _line(tl(f"Annualised volatility over the last 252 trading days: {pct(v['annual_rolling_252'])} "
                 f"(volatility class: {v['class']}).",
                 f"Annualisierte Volatilität der letzten 252 Handelstage: {pct(v['annual_rolling_252'])} "
                 f"(Volatilitätsklasse: {PROFILE_DE.get(v['class'], v['class'])})."), src),
        _line(tl(f"EGARCH(1,1,1) one-day Value-at-Risk: {pct(eg['var']['0.95'], 2)} at 95%, {pct(eg['var']['0.99'], 2)} at 99%, "
                 f"{pct(eg['var']['0.999'], 2)} at 99.9% (parametric 99%: {pct(r['parametric_var']['0.99'], 2)}).",
                 f"EGARCH(1,1,1)-Value-at-Risk für einen Tag: {pct(eg['var']['0.95'], 2)} bei 95 %, {pct(eg['var']['0.99'], 2)} "
                 f"bei 99 %, {pct(eg['var']['0.999'], 2)} bei 99,9 % (parametrisch 99 %: {pct(r['parametric_var']['0.99'], 2)})."), src),
        _line(tl(f"Backtest over {r['backtest']['days']} days at 99%: {bt['egarch']['exceedances']} exceedances for EGARCH and "
                 f"{bt['parametric']['exceedances']} for parametric VaR, against {bt['expected']:.1f} expected "
                 f"(Kupiec p = {bt['egarch']['kupiec']['p_value']:.2f}).",
                 f"Backtest über {r['backtest']['days']} Tage bei 99 %: {bt['egarch']['exceedances']} Überschreitungen beim "
                 f"EGARCH- und {bt['parametric']['exceedances']} beim parametrischen VaR, bei {_de(format(bt['expected'], '.1f'))} "
                 f"erwarteten (Kupiec p = {_num(bt['egarch']['kupiec']['p_value'])})."), src),
        _line(tl(f"Maximum drawdown over the period: {pct(r['performance']['full']['max_drawdown'])}.",
                 f"Maximaler Kursrückgang im Zeitraum: {pct(r['performance']['full']['max_drawdown'])}."), src),
    ]
    if eg["leverage_effect"]:
        lines.append(_line(tl(f"Leverage effect present (γ = {eg['params']['gamma']:.3f}): falling prices raise volatility "
                              "more than rising prices of the same size.",
                              f"Leverage-Effekt vorhanden (γ = {_de(format(eg['params']['gamma'], '.3f'))}): fallende Kurse "
                              "erhöhen die Volatilität stärker als gleich große Kursanstiege."), src))
    return {"lines": lines}


def agent_performance(r: dict, cat: dict | None, profile: str) -> dict:
    if not r.get("available"):
        return {"lines": [_line(tl("Performance unavailable without share prices.",
                                   "Ohne Aktienkurse ist keine Wertentwicklung verfügbar."))]}
    full, one = r["performance"]["full"], r["performance"]["one_year"]
    src = tl(f"daily prices {r['from']} to {r['to']}", f"Tageskurse {r['from']} bis {r['to']}")
    return {"lines": [
        _line(tl(f"Annualised return {pct(full['annual_return'])} over {r['from'][:4]}–{r['to'][:4]}, last 12 months "
                 f"{pct(one['annual_return'])}.",
                 f"Annualisierte Rendite {pct(full['annual_return'])} über {r['from'][:4]}–{r['to'][:4]}, letzte 12 Monate "
                 f"{pct(one['annual_return'])}."), src),
        _line(tl(f"Sharpe ratio {_num(full['sharpe'])}, Sortino ratio {_num(full['sortino'])} "
                 f"(risk-free rate {pct(full['risk_free'], 2)}).",
                 f"Sharpe-Ratio {_num(full['sharpe'])}, Sortino-Ratio {_num(full['sortino'])} "
                 f"(risikoloser Zins {pct(full['risk_free'], 2)})."), src),
    ]}


def agent_hedging(h: dict, cat: dict | None, profile: str) -> dict:
    lines = []
    rep = h.get("report")
    if rep:
        ex = h["exposures"]
        found = [*ex["commodities"], *ex["currencies"]]
        named = ", ".join(hedging.commodity_name(k) if k in hedging.COMMODITIES else k for k in found[:8])
        fy = rep.get('fiscal_year')
        lines.append(_line(tl(f"Hedging passages of the {fy} annual report name: {named}.",
                              f"Die Passagen zur Absicherung im Geschäftsbericht {fy} nennen: {named}.") if found else
                           tl(f"The hedging passages of the {fy} annual report name no specific commodity or currency.",
                              f"Die Passagen zur Absicherung im Geschäftsbericht {fy} nennen keinen bestimmten Rohstoff "
                              "und keine bestimmte Währung."),
                           tl(f"filing {rep['id']}", f"Bericht {rep['id']}")))
        if h.get("factor_basis") == "industry default":
            lines.append(_line(tl("Commodity factors were therefore chosen from the company's industry.",
                                  "Die Rohstofffaktoren wurden daher nach der Branche des Unternehmens gewählt.")))
        for q in ex["quotes"][:2]:
            lines.append(_line(tl(f"Report passage (page {q['page']}): “{q['text'][:220]}”",
                                  f"Berichtspassage (Seite {q['page']}): „{q['text'][:220]}“"),
                               tl(f"filing {q['filing_id']}, page {q['page']}", f"Bericht {q['filing_id']}, Seite {q['page']}")))
    reg = h.get("regression") or {}
    if reg.get("available"):
        flagged = [k for k, v in reg["flags"].items() if v]
        names = h.get("factors", {})
        for k, u in reg["univariate"].items():
            lines.append(_line(tl(f"{names.get(k, k)}: correlation with the share's monthly returns r = {u['pearson_r']:.2f} "
                                  f"(p = {u['p_value']:.3f}, beta {u['beta']:.2f}, {reg['months']} months).",
                                  f"{names.get(k, k)}: Korrelation mit den Monatsrenditen der Aktie r = {_de(format(u['pearson_r'], '.2f'))} "
                                  f"(p = {_de(format(u['p_value'], '.3f'))}, Beta {_de(format(u['beta'], '.2f'))}, {reg['months']} Monate)."),
                               h["sources"]["commodities"] if k in hedging.COMMODITIES else h["sources"]["fx"]))
        lines.append(_line(tl("Possibly uncovered risks: ", "Möglicherweise nicht abgesicherte Risiken: ")
                           + (", ".join(names.get(k, k) for k in flagged) if flagged
                              else tl("none at the 5% level", "keine auf dem 5-%-Niveau")) + "."))
    else:
        lines.append(_line(tl(f"Coverage regression not run: {reg.get('reason')}.",
                              f"Regression zur Absicherung nicht gerechnet: {reg.get('reason')}.")))
    return {"lines": lines, "caveat": h.get("caveat")}


def agent_sentiment(s: dict, cat: dict | None, profile: str) -> dict:
    c = s["combined"]
    if not c["n"]:
        return {"lines": [_line(s.get("note") or tl("No news in the window.", "Keine Nachrichten im Zeitraum."))]}
    return {"lines": [_line(tl(
        f"{c['n']} headline(s) in the last {s['window_days']} days, recency-weighted sentiment {c['score']:+.2f} ({c['label']}): "
        f"{c['counts']['positive']} positive, {c['counts']['neutral']} neutral, {c['counts']['negative']} negative "
        f"({s['provider']} model).",
        f"{c['n']} Schlagzeile(n) in den letzten {s['window_days']} Tagen, nach Aktualität gewichtete Stimmung "
        f"{_de(format(c['score'], '+.2f'))} ({SENTIMENT_DE.get(c['label'], c['label'])}): {c['counts']['positive']} positiv, "
        f"{c['counts']['neutral']} neutral, {c['counts']['negative']} negativ (Modell {s['provider']})."),
        tl("news metadata (titles only)", "Nachrichten-Metadaten (nur Titel)"))]}


def agent_esg(values: list[dict], cat: dict | None, profile: str) -> dict:
    if not cat:
        return {"lines": [_line(tl("No sustainability figures extracted for this company yet.",
                                   "Für dieses Unternehmen wurden noch keine Nachhaltigkeitskennzahlen erfasst."))]}
    lines = []
    for crit in cat["criteria"]:
        if crit["value"] is not None:
            if "(%)" in crit["name"]:
                val = pct(crit["value"] / 100)  # reported in percent already
            elif "share" in crit["name"] or "change" in crit["name"]:
                val = pct(crit["value"])
            else:
                val = _de(f"{crit['value']:.1f}")
            lines.append(_line(f"{crit.get('label') or crit['name']}: {val}.",
                               tl("sustainability report (esg_values)", "Nachhaltigkeitsbericht (esg_values)")))
    return {"lines": lines}


# ---------------------------------------------------------------- data loading
def _scores(conn, cid: str) -> dict:
    rows = conn.execute(
        """select distinct on (score) score, fiscal_year, value, zone, details->>'source_filing_id' as src
           from company_scores where company_id = %s and value is not null order by score, fiscal_year desc""", (cid,)).fetchall()
    out: dict = {r["score"]: {"value": float(r["value"]), "zone": r["zone"]} for r in rows}
    if rows:
        out["fiscal_year"] = max(r["fiscal_year"] for r in rows)
        out["source_filing_id"] = next((r["src"] for r in rows if r["src"]), None)
    fin = conn.execute("select exists(select 1 from financial_values where company_id = %s and known_to is null) as x", (cid,)).fetchone()
    out["has_financials"] = bool(fin and fin["x"])
    return out


def _esg(conn, cid: str) -> list[dict]:
    return [dict(r) for r in conn.execute(
        "select code, fiscal_year, value from esg_values where company_id = %s and value is not null", (cid,)).fetchall()]


def analysis(conn, cid: str) -> dict:
    """Profile-independent part (data analysis layer), cached per company for an hour."""
    key = f"{cid}:{lang()}"  # the analysis holds texts (reasons, notes) in the request's language
    hit = _CACHE.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    c = conn.execute("select id::text, name, slug, industry_label, country_code from companies where id = %s", (cid,)).fetchone()
    dates, prices, volumes, ccy = risk.load_prices(conn, cid)
    if not ccy:
        row = conn.execute("select max(currency) as c from financial_values where company_id = %s and known_to is null", (cid,)).fetchone()
        ccy = row["c"] if row else None
    try:
        from app.analysis import reference
        rf = reference.risk_free(ccy or "EUR")
        rf_rate = rf.get("value")
    except Exception:  # noqa: BLE001 - offline: Sharpe against 0
        rf, rf_rate = None, None
    r = risk.analyse(dates, prices, volumes, risk_free=float(rf_rate) if rf_rate is not None else 0.0)
    h = hedging.analyse(conn, cid, ccy, c["industry_label"], list(zip(dates, prices)))
    s = sentiment.analyse(conn, cid, c["name"])
    data = {"company": dict(c), "currency": ccy, "risk": r, "hedging": h, "sentiment": s,
            "scores": _scores(conn, cid), "esg": _esg(conn, cid),
            "risk_free": {"rate": rf_rate, "source": (rf or {}).get("label"), "as_of": (rf or {}).get("as_of")}, "computed_at": datetime.now(timezone.utc).isoformat()}
    _CACHE[key] = (time.time(), data)
    return data


def build(conn, cid: str, profile: str = "neutral", use_llm: bool = False, byok: dict | None = None) -> dict:
    if profile not in PROFILES:
        raise ValueError(tl("profile must be averse, neutral or seeking", "Profil muss averse, neutral oder seeking sein"))
    d = analysis(conn, cid)
    cats = {
        "fundamentals": scoring.fundamentals(d["scores"]),
        "risk": scoring.risk(d["risk"]),
        "performance": scoring.performance(d["risk"]),
        "hedging": scoring.hedging(d["hedging"]),
        "sentiment": scoring.sentiment(d["sentiment"]),
        "esg": scoring.esg(d["esg"]),
    }
    tot = scoring.total(cats, profile)
    fit = scoring.risk_fit(d["risk"]["volatility"]["class"] if d["risk"].get("available") else None, profile)
    outputs = {
        "fundamentals": agent_fundamentals(d["scores"], cats["fundamentals"], profile),
        "risk": agent_risk(d["risk"], cats["risk"], profile),
        "performance": agent_performance(d["risk"], cats["performance"], profile),
        "hedging": agent_hedging(d["hedging"], cats["hedging"], profile),
        "sentiment": agent_sentiment(d["sentiment"], cats["sentiment"], profile),
        "esg": agent_esg(d["esg"], cats["esg"], profile),
    }
    summary = llm.synthesise(outputs, tot, fit, profile, byok=byok) if use_llm else {"available": False, "reason": tl("not requested (llm=true)", "nicht angefordert (llm=true)")}
    return {
        "company": d["company"], "profile": profile, "currency": d["currency"],
        "total": tot, "risk_fit": fit, "categories": cats, "outputs": outputs, "summary": summary,
        "data": {"risk": d["risk"], "hedging": d["hedging"], "sentiment": d["sentiment"]},
        "method": {"citation": CITATION, "doc": "docs/methods/decision-support.md", "weights": scoring.WEIGHTS,
                   "risk_free": d["risk_free"], "llm_available": llm.enabled()},
        "disclaimer": tl(*DISCLAIMER), "computed_at": d["computed_at"],
    }
