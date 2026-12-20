"""AI assessment of a fund: a language model reads numbered facts taken from the stored N-PORT history (app.funds.analysis.gather)
and writes what stands out, what the fund costs, how it behaved and what a reader should check, citing a fact for every
statement. Numbers it writes that are in no fact are removed with their sentence (app.ai.grounding). No buy or sell advice.

    facts(m, words) -> [{"kind": "fact", "label", "text"}]     (pure: what the model sees)
    run(conn, fund_id, language, byok) -> stored row            (raises app.ai.AIUnavailable when no model can be used)
    stored(conn, fund_id, language) -> row | None"""
from __future__ import annotations

import json
import re

from app import ai
from app.ai import grounding
from app.funds.labels import ASSET, COUNTRY, DERIV, ISSUER, label

SYSTEM = (
    "You write a short assessment of an investment fund for private investors and students on an open research platform. Rules: "
    "1) Use only the numbered facts; cite every statement with its fact id in square brackets, e.g. [F3]. "
    "2) Never invent, estimate or recompute numbers; copy numbers exactly as written in the facts. If something is missing, say so. "
    "3) No recommendation to buy, sell or hold, no price or return forecast. Say what stands out and what a reader should check. "
    "4) Plain language, short sentences, no jargon without a word of explanation. "
    "5) Write in the language the request asks for."
)
RATIOS = {"dividend_yield", "fcf_yield", "roe", "operating_margin", "net_margin", "revenue_growth", "eps_growth", "equity_ratio"}
NAMES = {"pe": "price-earnings ratio", "pb": "price-to-book ratio", "ev_ebitda": "EV/EBITDA", "dividend_yield": "dividend yield",
         "fcf_yield": "free cash flow yield", "roe": "return on equity", "operating_margin": "operating margin", "net_margin": "net margin",
         "revenue_growth": "revenue growth", "eps_growth": "earnings per share growth", "net_debt_to_ebitda": "net debt to EBITDA",
         "equity_ratio": "equity ratio", "quality": "quality score (0 to 100)", "piotroski": "Piotroski F-score (0 to 9)", "altman": "Altman Z-score"}


def _pct(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None else f"{x:.{d}f} %"


def _frac(x: float | None, d: int = 1) -> str:
    return "n/a" if x is None else f"{x * 100:.{d}f} %"


def _usd(x: float | None) -> str:
    if x is None:
        return "n/a"
    a = abs(x)
    for div, unit in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if a >= div:
            return f"{x / div:.1f} {unit} USD"
    return f"{x:,.0f} USD"


def _mix(d: dict, words: dict, cat: str, n: int = 6) -> str:
    rows = sorted(((k, v) for k, v in (d or {}).items() if v and abs(v) >= 0.05), key=lambda x: -abs(x[1]))[:n]
    return "; ".join(f"{label(words, cat, k)} {_pct(v)}" for k, v in rows) or "n/a"


def facts(m: dict, words: dict) -> list[dict]:
    """The numbered facts for the model, each a sentence with its figures written as the answer may copy them. Pure."""
    out: list[dict] = []

    def add(lab: str, text: str) -> None:
        out.append({"kind": "fact", "label": lab, "text": text})
    f, h = m["fund"], m["history"]
    last, first = h[-1], h[0]
    add("Fund", f"{f['name']} by {f.get('registrant') or 'n/a'}, {'exchange-traded fund' if f.get('is_etf') else 'fund'}, SEC series {f.get('series_id') or 'n/a'}"
        + (f", designated index {f['index']}" if f.get("index") else "") + f"; {len(h)} quarterly reports from {first['date']} to {last['date']}.")
    add("Size", f"Net assets {_usd(last['net_assets'])} on {last['date']}" + (f", against {_usd(first['net_assets'])} on {first['date']}." if len(h) > 1 else "."))
    add("Asset classes", f"On {last['date']}, in % of net assets: {_mix(last['asset_mix'], words, ASSET)}.")
    add("Issuer types", f"On {last['date']}: {_mix(last.get('issuer_mix') or {}, words, ISSUER)}.")
    add("Countries", f"On {last['date']}: {_mix(last['country_mix'], words, COUNTRY)}.")
    if last.get("sectors"):
        add("Sectors of the shares", f"Of the companies covered here, in % of net assets: {'; '.join(f'{k} {_pct(v)}' for k, v in sorted(last['sectors'].items(), key=lambda x: -x[1])[:6])}"
            f" (covered part of net assets: {_pct(last.get('matched_pct'))}).")
    add("Concentration", f"{last['positions']} positions; the ten largest issuers {_pct(last['top10_pct'])} of net assets; the spread equals "
        f"{last['effective_n']} positions of equal size.")
    ch = [x["change_pct"] for x in h if x.get("change_pct") is not None]
    if ch:
        add("Turnover", f"Part of the portfolio exchanged from one quarter to the next: last {_pct(ch[-1], 0)}, average {_pct(sum(ch) / len(ch), 0)} over {len(ch)} quarters.")
    if m.get("top"):
        add("Largest holdings", "; ".join(f"{t['name']} {_pct(t['pct'], 2)}" for t in m["top"][:10]) + f" (on {last['date']}).")
    if m.get("changes"):
        add("Changes", f"Since {m.get('changes_from')}: " + "; ".join(
            f"{c['name']} {c['kind']} ({_pct(c.get('before'), 2)} to {_pct(c.get('after'), 2)})" for c in m["changes"][:6]) + ".")
    for c in m.get("classes") or []:
        st = c.get("stats") or {}
        bits = [f"ongoing costs {_pct(c.get('expense_ratio'), 2)}" if c.get("expense_ratio") is not None else "ongoing costs n/a"]
        if c.get("max_sales_load"):
            bits.append(f"maximum sales load {_pct(c['max_sales_load'], 2)}")
        for k, name in (("r_1y", "return 12 months"), ("r_3y_ann", "return per year over 3 years"), ("r_5y_ann", "return per year over 5 years"),
                        ("vol_ann", "volatility per year"), ("max_drawdown", "largest fall"), ("sharpe", "Sharpe ratio"), ("beta", "beta to the US stock market"),
                        ("alpha_ann", "alpha per year")):
            v = st.get(k)
            if v is not None:
                bits.append(f"{name} {v:.2f}" if k in ("sharpe", "beta") else f"{name} {_frac(v)}")
        if st.get("months"):
            bits.append(f"monthly returns after costs from {st.get('first')} to {st.get('last')} ({st['months']} months)")
        main = " (main class)" if c["class_id"] == m.get("main_class") else ""
        add(f"Share class {c.get('ticker') or c['class_id']}{main}", f"{c.get('name') or ''}: " + "; ".join(bits) + ".")
        if len(out) > 40:
            break
    if m.get("calendar_years"):
        mk = {y["year"]: y for y in m.get("market_years") or []}
        add("Calendar years", "; ".join(f"{y['year']}{' (partial, ' + str(y['months']) + ' months)' if y['partial'] else ''}: fund {_frac(y['return'])}"
                                         + (f", US stock market {_frac(mk[y['year']]['return'])}" if y["year"] in mk else "") for y in m["calendar_years"]) + ".")
    fl = m.get("flows") or {}
    if fl.get("net_12m") is not None:
        add("Flows", f"Net flows over the last twelve reported months {_usd(fl['net_12m'])} ({_pct(fl.get('net_12m_pct'))} of net assets).")
    rk = m.get("risk") or {}
    rbits = [f"assets without a market price (level 3) {_pct(rk.get('level3_pct'), 2)}"]
    if last.get("leverage"):
        rbits.append(f"total assets per dollar of net assets {last['leverage']:.2f}")
    if rk.get("borrowings"):
        rbits.append(f"borrowings {_usd(rk['borrowings'])}")
    if rk.get("lent_usd"):
        rbits.append(f"securities lent {_usd(rk['lent_usd'])}")
    for k, v in (rk.get("derivatives") or {}).items():
        rbits.append(f"{label(words, DERIV, k)}: {v['n']} {'contract' if v['n'] == 1 else 'contracts'}, {_pct(v['pct'], 2)} of net assets")
    if rk.get("dv100") and last.get("net_assets"):
        tot = sum(sum(v or 0 for v in c.values()) for c in rk["dv100"].values())
        rbits.append(f"value change if all interest rates rise by 1 percentage point {_usd(tot)} ({_pct(tot / last['net_assets'] * 100)} of net assets)")
    add("Risk from the portfolio", "; ".join(rbits) + ".")
    if (d := m.get("debt")):
        add("Bonds", f"Bonds {_pct(d.get('pct'))} of net assets; average coupon {_pct(d.get('coupon'), 2)}; fixed rate {_pct(d.get('fixed_pct'))}; "
            f"in default {_pct(d.get('default_pct'), 2)}; average remaining term {d.get('maturity_years')} years.")
    rows = (m.get("fundamentals") or {}).get("rows") or {}
    if rows:
        add("Companies held", "; ".join(f"{NAMES.get(k, k)} {_frac(v['value']) if k in RATIOS else format(v['value'], '.1f')}"
                                        f" (rests on {_pct(v['covered_pct'], 0)} of net assets)" for k, v in rows.items()) + ".")
    for x in (m.get("peers") or [])[:5]:
        add(f"Comparable fund {x['name']}", f"portfolio overlap {_pct(x['overlap_pct'])}, return 12 months {_frac(x.get('r_1y'))}, net assets {_usd(x.get('total_net_assets'))}.")
    return out


def prompt(ctx: str, name: str, language: str) -> str:
    de = language == "de"
    heads = (["Wofür der Fonds steht", "Was er kostet und was er brachte", "Risiken", "Was auffällt", "Was man prüfen sollte"] if de else
             ["What the fund stands for", "What it costs and what it returned", "Risks", "What stands out", "What to check"])
    return ("TASK: fund_assessment\n" f"Assess the fund {name} from the facts below. Five short sections with these headings, each as a line starting with '## ': "
            + "; ".join(heads) + ". 250 to 400 words in total. "
            + ("Write in German, in German number format: decimal comma (99,7 %, 1,7 Billionen USD), dates as '30. Juni 2026'; keep every digit "
               "of a figure as the fact gives it. Name the asset classes and other terms in German. " if de else
               "Write in English; copy figures exactly as written, dates as '30 June 2026'. ")
            + "Compare the fund's return with the US stock market only where a fact gives both. Do not judge whether to buy it.\n\n"
              f"Facts:\n{ctx}")


_SENTENCE = re.compile(r"(?<=[.!?])\s+(?!\[F\d)")         # a citation after the full stop stays with its sentence


def clean(text: str, numbers: list[str], unknown: list[str]) -> tuple[str, list[str]]:
    """Sentences with a number that is in no fact go, and marks of facts that do not exist; headings stay as long as
    something is left under them. Pure."""
    removed, sections, head, body = [], [], None, []

    def close():
        if body:
            sections.append(([head] if head else []) + body)
    for line in (x.strip() for x in text.split("\n")):
        if re.match(r"^#{1,4}\s", line):
            close()
            head, body = line, []
            continue
        if not line:
            continue
        keep = []
        for s in _SENTENCE.split(line):
            if any(re.search(rf"(?<![\d.,]){re.escape(n)}(?![\d])", s) for n in numbers):
                removed.append(s)
            else:
                keep.append(s)
        line = " ".join(keep)
        for u in unknown:
            line = line.replace(f"[{u}]", "")
        if re.sub(r"\[F\d+\]|\s", "", line):
            body.append(line.strip())
    close()
    return "\n\n".join("\n".join(x) for x in sections), removed


def run(conn, fund_id: str, language: str = "de", byok: dict | None = None) -> dict:
    from app.funds import analysis
    from app.funds.labels import labels
    m = analysis.gather(conn, fund_id)
    if m is None or not m.get("history"):
        raise LookupError("no portfolio stored for this fund")
    words = labels(conn)
    blocks = facts(m, words)
    ctx, cmap = grounding.render(blocks)
    conn.rollback()                                 # no transaction stays open while the model writes
    res = ai.complete(prompt(ctx, m["fund"]["name"], language), system=SYSTEM, feature="fund_assessment", max_tokens=4000,
                      effort="medium", byok=byok)
    chk = grounding.check(res.text, ctx, cmap)
    text, removed = clean(res.text, chk["unverified_numbers"], chk["unknown_citations"])
    chk = {**grounding.check(text, ctx, cmap), "removed_sentences": removed}
    fid = m["fund"]["latest_id"]
    row = conn.execute("""insert into fund_ai_texts (fund_id, language, text, facts, "check", ai) values (%s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb)
                          on conflict (fund_id, language) do update set text = excluded.text, facts = excluded.facts, "check" = excluded."check",
                                                                        ai = excluded.ai, created_at = now()
                          returning fund_id::text, language, text, facts, "check", ai, created_at""",
                       (fid, language, text, json.dumps(blocks), json.dumps(chk, default=str), json.dumps(ai.to_json(res)))).fetchone()
    conn.commit()
    return _out(row, m["fund"]["report_date"])


def stored(conn, fund_id: str, language: str) -> dict | None:
    """The assessment written from the newest filing of the fund's series, if there is one."""
    r = conn.execute("""select t.fund_id::text, t.language, t.text, t.facts, t."check", t.ai, t.created_at, l.report_date::text as report_date
                        from funds f join funds l on coalesce(l.series_id, l.accession) = coalesce(f.series_id, f.accession) and l.is_latest
                        join fund_ai_texts t on t.fund_id = l.id and t.language = %s where f.id = %s""", (language, fund_id)).fetchone()
    return _out(r, r["report_date"]) if r else None


def _out(r, report_date) -> dict:
    return {"fund_id": r["fund_id"], "language": r["language"], "text": r["text"], "facts": r["facts"], "check": r["check"], "ai": r["ai"],
            "created_at": r["created_at"].isoformat(), "as_of": str(report_date)}
