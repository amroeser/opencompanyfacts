"""Reading test for the finished report: what a reader would stumble over, found in the page text, for every company.

python -m app.report_pdf.audit [--limit N] [--lang de|en] [--workers K] [--out FILE] [company ...]

Builds the report model and the HTML (no printing, no files written to the database) and runs text checks on what the
reader sees. One JSON line per company to --out; a summary per finding key (count of reports, examples) on stdout.
Pure part: check(html, m) -> list of {key, text}; each key is one kind of flaw, WEIGHT says how much it hurts a reader."""
from __future__ import annotations

import argparse
import html as _html
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

WEIGHT = {
    "placeholder": 5,     # None, nan, {name}: a program shows through
    "raw_code": 4,        # net_income, oics_code: a field name instead of a word
    "markdown": 4,        # ** or ## left in the text
    "empty_paren": 3,     # "( )" or "(, )": a value is missing in a sentence
    "lang_mix": 3,        # an English sentence in a German report or the other way round
    "number_format": 3,   # 12.5 in a German text, 12,5 in an English one
    "long_float": 3,      # 0.123456: a number that was not rounded
    "double_word": 2,     # "die die"
    "dup_sentence": 2,    # the same long sentence twice
    "empty_section": 2,   # a heading with nothing under it
    "dup_heading": 1,     # a heading and the sub heading under it say the same
    "value_far": 2,       # value per share far from the price: the reader asks why first
    "value_negative": 3,  # a negative value per share
    "long_sentence": 1,   # more than 40 words
    "direction": 2,       # "steigt" with a negative change in the same sentence
}

BLOCK = re.compile(r"</?(?:p|div|li|h[1-6]|tr|td|th|section|footer|br|table|ul|ol|figcaption|caption)\b[^>]*>", re.I)
TAG = re.compile(r"<[^>]+>")
HEAD = re.compile(r"<(h[1-4])\b[^>]*>(.*?)</\1>", re.I | re.S)
SENT = re.compile(r"(?<=[.!?])\s+(?=[A-ZÄÖÜ])")
EN_WORDS = {"the", "and", "of", "is", "are", "with", "which", "this", "that", "for", "from", "has", "were", "its", "their"}
DE_WORDS = {"und", "der", "die", "das", "ist", "sind", "nicht", "mit", "für", "wird", "werden", "eine", "einen", "des", "dem"}
UP = re.compile(r"\b(steig\w*|stieg\w*|gestiegen|wächst|wuchs|gewachsen|zunahm|zugenommen|erhöht\w*|rises?|rose|grew|grows?|increased?)\b", re.I)
DOWN = re.compile(r"\b(sink\w*|sank|gesunken|fällt|fiel|gefallen|schrumpf\w*|zurückgegangen|ging \w+ zurück|falls?|fell|declined?|decreased?|shr[ai]nk\w*)\b", re.I)
NEG_PCT = re.compile(r"(?:−|-)\s?\d+(?:[.,]\d+)?\s?%")
POS_PCT = re.compile(r"(?<![−\-\d.,])\+?\d+(?:[.,]\d+)?\s?%")


def text_blocks(html: str) -> list[str]:
    """The visible text, one entry per paragraph, cell or heading; styles and scripts out."""
    body = re.sub(r"<(style|script|svg)\b.*?</\1>", " ", html, flags=re.S | re.I)
    parts = BLOCK.split(body)
    out = []
    for p in parts:
        t = re.sub(r"\s+", " ", _html.unescape(TAG.sub(" ", p))).strip()
        if t:
            out.append(re.sub(r"\s+([.,;:!?])", r"\1", t))
    return out


QUOTE = re.compile(r"[„“\"][^„“”\"]{0,3000}?[“”\"]")


def unquoted(t: str) -> str:
    """A quote stays in its own language and its own figures: the checks read the report's words only."""
    return QUOTE.sub("„…“", t)


def _sentences(blocks: list[str]) -> list[str]:
    out = []
    for b in blocks:
        if len(b.split()) < 5:      # labels, cells, figures: not sentences
            continue
        out.extend(s.strip() for s in SENT.split(b) if s.strip())
    return out


def _words(s: str) -> list[str]:
    return re.findall(r"[A-Za-zÄÖÜäöüß]+", s.lower())


def check(html: str, m: dict, lang: str = "de") -> list[dict]:
    out: list[dict] = []

    def add(key: str, text: str) -> None:
        out.append({"key": key, "text": text[:240]})
    blocks = text_blocks(html)
    text = "\n".join(blocks)
    own = [unquoted(re.sub(r"https?://\S+", " ", b)) for b in blocks]
    own_text = "\n".join(own)
    for x in re.finditer(r"\b(None|nan|NaN|undefined|TODO|XXX|inf)\b|\{[a-z_]+\}" + (r"|\bnull\b" if lang == "en" else ""), text):   # "über null" is German
        add("placeholder", _around(text, x))
    for x in re.finditer(r"\b[a-z]{2,}_[a-z_]{2,}\b", re.sub(r"https?://\S+", " ", text)):
        add("raw_code", _around(text, x))
    for x in re.finditer(r"\*\*|^#{1,4} |__\w", re.sub(r"https?://\S+", " ", text), re.M):
        add("markdown", _around(text, x))
    for x in re.finditer(r"\(\s*[,;/–-]?\s*\)", text):
        add("empty_paren", _around(text, x))
    for x in re.finditer(r"(?<![\d.,])\d+[.,]\d{5,}(?![\d.,])", text):     # four places are a discount factor, 26,375 % a tax rate
        add("long_float", _around(text, x))
    wrong = r"(?<![\d.,/:])\d+\.\d{1,2}(?![\d.]|\.\d)\s?(?:%|Mio|Mrd|EUR|USD|x\b)" if lang == "de" else r"(?<![\d.,/:])\d+,\d{1,2}(?![\d,])\s?(?:%|m\b|bn|EUR|USD|x\b)"
    for x in re.finditer(wrong, own_text):
        add("number_format", _around(own_text, x))
    sents = _sentences(own)
    other = EN_WORDS if lang == "de" else DE_WORDS
    for s in sents:
        w = _words(s)
        if len(w) >= 6 and sum(1 for x in w if x in other) >= max(3, len(w) // 6) and not re.search(r"[„“\"].{20,}[“\"]", s):
            add("lang_mix", s)
        if len(w) > 40:
            add("long_sentence", s)
        if UP.search(s) and NEG_PCT.search(s) and not DOWN.search(s) and not POS_PCT.search(s):
            add("direction", s)
    for x in re.finditer(r"\b([A-Za-zÄÖÜäöüß]{2,}) +\1\b", text, re.I):     # within one block: a cell beside a cell is not a slip
        if x.group(1).lower() not in {"das", "die", "der", "dass", "had", "that"}:      # "Kosten, die die Firma trägt" is right
            add("double_word", _around(text, x))
    # a table repeats a row label, a hypothesis is followed through the chapters and the summary page restates the result: on purpose
    body = re.sub(r"<table\b.*?</table>|<div class=\"hy\">.*?</div>|<li>[^<]*(?:Mehr in Kapitel|More in chapter)[^<]*</li>", " ", html, flags=re.S)
    body = re.sub(r'<section class="page[^"]*" id="p\d+"[^>]*><div class="body">(?:(?!</section>).)*?<h2>(?:Auf einen Blick|At a glance)</h2>.*?</section>', " ", body, flags=re.S)
    prose = _sentences(text_blocks(body))
    seen = Counter(s for s in prose if len(s.split()) >= 12 and not s.startswith(("Quelle", "Source")))
    for s, n in seen.items():
        if n > 1:
            add("dup_sentence", f"{n}× {s}")
    for h in HEAD.finditer(html):
        nxt = re.match(r"\s*(?:<(?:div|section)[^>]*>\s*|</(?:div|section)>\s*)*(?:<(h[1-4])\b[^>]*>(.*?)</\1>|(<footer|$))", html[h.end():h.end() + 600], re.S)
        if not nxt:
            continue
        title = TAG.sub("", h.group(2)).strip()
        if nxt.group(1) and int(nxt.group(1)[1]) <= int(h.group(1)[1]) or nxt.group(3) is not None:
            add("empty_section", title)
        elif nxt.group(1) and TAG.sub("", nxt.group(2)).strip() == title:
            add("dup_heading", title)
    sc = (m.get("scenarios") or {}).get("items") or {}
    ps = (sc.get("base") or {}).get("per_share")
    price = (m.get("price") or {}).get("close")
    if ps is not None and ps < 0:
        add("value_negative", f"{ps:.2f}")
    elif ps and price and not 0.2 <= ps / price <= 5:
        add("value_far", f"value {ps:.2f} price {price:.2f}")
    return out


def _around(text: str, x: re.Match, n: int = 60) -> str:
    return text[max(0, x.start() - n):x.end() + n].replace("\n", " / ")


# what may never reach a reader: a report with one of these fails the nightly run (worker job report_audit) and is named
# in the log of the report worker. The other keys are style and are counted, not failed.
HARD = frozenset({"placeholder", "raw_code", "markdown", "empty_paren", "direction", "long_float"})


def hard(found: list[dict]) -> list[dict]:
    return [f for f in found if f["key"] in HARD]


def score(found: list[dict]) -> int:
    return sum(WEIGHT.get(f["key"], 1) for f in found)


def one(conn, company: str, lang: str) -> dict:
    """The report as the worker builds it, without pictures and without printing."""
    from app.qualitative.attach import attach
    from app.report_pdf import data, html
    from app.report_pdf.lang import language
    t = time.monotonic()
    with language(lang):
        m = data.build(conn, company)
        attach(conn, m, {"language": lang})
        m["language"] = lang
        conn.rollback()
        doc, info = html.render(m, [])
        found = check(doc, m, lang)
    return {"company": company, "type": m["type"], "pages": info["pages"], "score": score(found), "found": found, "s": round(time.monotonic() - t, 2)}


def _companies(conn, limit: int | None, rotate: bool = False) -> list[str]:
    """Companies with figures; rotate: another sample every day, so a nightly limit covers all of them within weeks."""
    salt = "current_date::text" if rotate else "''"
    q = ("select c.slug from companies c where c.merged_into_id is null and exists (select 1 from financial_values f where f.company_id = c.id) "
         f"order by md5(c.slug || {salt})" + (f" limit {int(limit)}" if limit else ""))
    return [r["slug"] for r in conn.execute(q).fetchall()]


def _work(args: tuple[list[str], str, str]) -> int:
    from app.db import connect
    slugs, lang, out = args
    n = 0
    with connect() as conn, open(out, "a", encoding="utf-8") as f:
        for s in slugs:
            try:
                r = one(conn, s, lang)
            except Exception as e:  # noqa: BLE001 - a failure is a finding too
                conn.rollback()
                r = {"company": s, "error": f"{e.__class__.__name__}: {e}"[:300], "score": 50, "found": []}
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            f.flush()
            n += 1
    return n


def summary(rows: list[dict], examples: int = 3) -> dict:
    reports, total, ex = Counter(), Counter(), defaultdict(list)
    for r in rows:
        keys = Counter(f["key"] for f in r["found"])
        for k, n in keys.items():
            reports[k] += 1
            total[k] += n
        for f in r["found"]:
            if len(ex[f["key"]]) < examples and not any(e["company"] == r["company"] for e in ex[f["key"]]):
                ex[f["key"]].append({"company": r["company"], "text": f["text"]})
    errors = [r for r in rows if r.get("error")]
    keys = sorted(reports, key=lambda k: -reports[k] * WEIGHT.get(k, 1))
    return {"reports": len(rows), "errors": len(errors), "error_examples": [(r["company"], r["error"]) for r in errors[:5]],
            "clean": sum(1 for r in rows if not r["found"] and not r.get("error")),
            "mean_score": round(sum(r["score"] for r in rows) / max(len(rows), 1), 2),
            "keys": [{"key": k, "reports": reports[k], "found": total[k], "weight": WEIGHT.get(k, 1), "examples": ex[k]} for k in keys]}


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.report_pdf.audit")
    p.add_argument("companies", nargs="*")
    p.add_argument("--limit", type=int)
    p.add_argument("--lang", default="de", choices=("de", "en"))
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--out", type=Path, default=Path("audit.jsonl"))
    p.add_argument("--rotate", action="store_true", help="another sample of --limit companies each day")
    p.add_argument("--fail-on-hard", action="store_true", help="exit code 1 when a report has a hard finding or fails to build")
    a = p.parse_args(argv)
    from app.db import connect
    slugs = a.companies
    if not slugs:
        with connect() as conn:
            slugs = _companies(conn, a.limit, a.rotate)
    a.out.write_text("")
    parts = [slugs[i::a.workers] for i in range(a.workers)]
    if a.workers > 1:
        from multiprocessing import Pool
        with Pool(a.workers) as pool:
            pool.map(_work, [(x, a.lang, str(a.out)) for x in parts])
    else:
        _work((slugs, a.lang, str(a.out)))
    rows = [json.loads(x) for x in a.out.read_text(encoding="utf-8").splitlines() if x.strip()]
    print(json.dumps(summary(rows), ensure_ascii=False, indent=1))
    bad = [r for r in rows if r.get("error") or hard(r["found"])]
    for r in bad:
        why = r.get("error") or "; ".join(f"{f['key']}: {f['text'][:120]}" for f in hard(r["found"]))
        print(f"HARD {r['company']}: {why}", flush=True)
    return 1 if a.fail_on_hard and bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
