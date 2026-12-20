"""PDF pages from the content object. Draws what the object holds; computes nothing."""
from __future__ import annotations

from html import escape as esc

from app.qualitative.pages import Flow, lines
from app.report_pdf import charts as CH
from app.report_pdf.charts import de
from app.report_pdf.lang import L

CSS = """.st{display:inline-block;font-size:7.4pt;font-weight:600;padding:.3mm 1.6mm;border-radius:1mm;background:#e6eaec}.st.supported{background:#d7e8ea}.st.not_supported{background:#f4dfd2}.hy{border-top:1pt solid #14212b;padding-top:2mm;margin:0 0 3.5mm}.hy p{margin:0 0 1.2mm}.big{font:300 15pt/1.35 PlexSerif,serif;margin:0 0 5mm}"""


def refs(doc, c: dict, rs: list[dict]) -> str:
    by = {s["id"]: s for s in c["sources"]}
    out, seen = "", set()
    for r in rs or []:
        s = by.get(r["s"])
        if not s or (r["s"], r.get("p")) in seen:
            continue
        seen.add((r["s"], r.get("p")))
        if s["key"] in doc.src.filings:
            out += doc.src.filing(s["key"], r.get("p"))
        else:
            out += doc.src.other(s["key"], s["text"], s["url"] or "")
    return out


def hyp(doc, c: dict, h: dict, view: str) -> tuple[str, float]:
    head = f'<p><b>{h["id"]}.</b> {esc(h["statement"])} <span class="st {h["status"]}">{esc(h["status_text"])}</span></p>' if view != "intro" else f'<p><b>{h["id"]}.</b> {esc(h["statement"])}</p>'
    ls: list[str] = []
    if view == "intro":
        ls = [L(f"Warum es zählt: {h['why']}", f"Why it matters: {h['why']}"),
              L(f"Wirkt auf: {h['driver_text']}. Messgröße: {h['measure_text']}, {h['threshold_text']}. Zeitraum: {h['horizon']}.", f"Acts on: {h['driver_text']}. Measure: {h['measure_text']}, {h['threshold_text']}. Period: {h['horizon']}."),
              L(f"Widerlegt durch: {h['refuted_text']}. Herkunft: {h['origin']}.", f"Refuted by: {h['refuted_text']}. Origin: {h['origin']}.")]
    elif view == "numbers":
        none = L("kein Jahr", "no year")
        ls = [L(f"{h['measure_text']}: zuletzt {h['last_text']}, Schwelle {h['threshold_text']}.", f"{h['measure_text']}: latest {h['last_text']}, threshold {h['threshold_text']}."),
              L(f"Dafür: {h['numbers_for'] or none}. Dagegen: {h['numbers_against'] or none}.", f"For: {h['numbers_for'] or none}. Against: {h['numbers_against'] or none}.")] if h["status"] != "not_testable" and h["threshold"] is not None else \
             [(L("Nicht prüfbar mit den gespeicherten Zahlen", "Not testable with the stored figures") + (L(". Es fehlt: ", ". Missing: ") + ", ".join(h["missing"]) if h["missing"] else "") + ".") if h["status"] == "not_testable" else
              L(f"Noch offen. Ziel: {h['threshold_text']}.", f"Still open. Target: {h['threshold_text']}.")]
    elif view == "result":
        ls = [L(f"{h['measure_text']}: {h['last_text']} gegen {h['threshold_text']}. Ändert sich, wenn: {h['refuted_text']}.", f"{h['measure_text']}: {h['last_text']} against {h['threshold_text']}. Changes if: {h['refuted_text']}.")]
    body = head + "".join(f"<p class='note' style='font-size:8.6pt'>{esc(x)}</p>" for x in ls)
    n = lines(h["statement"]) + sum(lines(x, 0.9) + 0.3 for x in ls) + 1.6
    if view == "evidence":
        for side, lab in (("evidence_for", L("Dafür", "For")), ("evidence_against", L("Dagegen", "Against"))):
            for e in h[side]:
                t = e["text"][:240] + (" […]" if len(e["text"]) > 240 else "")
                body += f'<p class="q"><span class="tag">{lab}:</span> {L("„", "“")}{esc(t)}{L("“", "”")}{refs(doc, c, e["refs"])}</p>'
                n += lines(t + " " * 12, 0.93) + 0.7
    if view == "evidence" and not h["evidence_for"] and not h["evidence_against"]:
        body += "<p class='note'>" + L("Kein Auszug passt zu dieser Annahme. Die Zahlen in Kapitel 3 entscheiden.", "No passage fits this assumption. The figures in chapter 3 decide.") + "</p>"
        n += 1
    if view in ("numbers", "result") and h.get("refs"):
        body += f"<p class='note'>{L('Quelle', 'Source')}{refs(doc, c, h['refs'])}</p>"
        n += 1
    return f'<div class="hy">{body}</div>', n


def block(doc, c: dict, b: dict, f: Flow) -> None:
    k = b["kind"]
    if k == "text":
        cls = "gap" if b.get("tag") == "gap" else "big" if b.get("tag") == "thesis" else ""
        tag = f' <span class="tag">{esc(b["tag"])}</span>' if b.get("tag") and b["tag"] not in ("gap", "thesis") else ""
        f.put(f'<p class="{cls}">{esc(b["text"])}{refs(doc, c, b["refs"])}{tag}</p>', lines(b["text"], 1.45 if cls == "big" else 1) + 0.8)
    elif k == "list":
        f.put((f"<h3>{esc(b['title'])}</h3>" if b.get("title") else "") + "<ul>" + "".join(f'<li>{esc(i["text"])}{refs(doc, c, i.get("refs"))}</li>' for i in b["items"]) + "</ul>", (1.8 if b.get("title") else 0.4) + sum(lines(i["text"] + " " * 8) + 0.35 for i in b["items"]))
    elif k == "kpis":
        f.put('<div class="tiles">' + "".join(f'<div class="tile"><b style="font-size:13pt">{esc(i["text"])}</b><span>{esc(i["label"])}{refs(doc, c, i["refs"])}</span></div>' for i in b["items"]) + "</div>", 4.6 * ((len(b["items"]) + 2) // 3))
    elif k == "table":
        rows = [[esc(r[0] if isinstance(r[0], str) else r[0]["text"])] + [esc(x["text"]) for x in r[1:]] for r in b["rows"]]
        num = any(x["value"] is not None for r in b["rows"] for x in r[1:])
        wide = max((len(r[0]) for r in rows), default=0)
        tall = sum(max(1, -(-max(len(x) for x in r[1:] or [""]) // max(14, 90 // max(1, len(r))))) if not num else 1 for r in rows)
        same = b["title"] == getattr(f, "section", None)      # "Margen" over a table "Margen" says it twice: the sources go under the table
        head = "" if same else f"<h3>{esc(b['title'])}{refs(doc, c, b['refs'])}</h3>"
        note = esc(b.get("note") or "") + (f' {L("Quelle", "Source")}{refs(doc, c, b["refs"])}' if same and b["refs"] else "")
        f.put(head + doc.table(rows, [esc(x) for x in b["columns"]], "num small" if num else "small") + (f'<p class="note">{note.strip()}</p>' if note.strip() else ""), (2 if same else 4) + 1.55 * tall + (0.8 * sum(len(r[0]) > 34 for r in rows) if wide > 34 else 0) + (lines(b["note"], 0.8) if b.get("note") else 0))
    elif k == "series" and any(v is not None for v in b["values"]):
        scale = 1e6 if max(abs(v) for v in b["values"] if v is not None) >= 1e6 else 1.0
        fn = lambda v: de(v / scale, 0 if scale > 1 else 1)  # noqa: E731
        pts = list(zip(b["labels"], b["values"]))
        long = max(len(x) for x in b["labels"]) > 8
        svg = CH.hbars(pts, b["title"], fn) if long else CH.bars(pts, b["title"], fn, h=170)
        f.put(f'<h3>{esc(b["title"])}{L(", in Mio.", ", in millions") if scale > 1 else ""}{refs(doc, c, b["refs"])}</h3>{svg}', 13 if not long else 4 + 2.4 * len(pts))
    elif k == "quotes":
        for j, i in enumerate(b["items"]):
            t = L(f"„{i['text']}“", f"“{i['text']}”") if i["kind"] == "quote" else i["text"]
            tag = (L("Zitat", "Quote") + (L(", Englisch", ", German") if i["lang"] == L("en", "de") else "") + (L(" · Aussage des Unternehmens", " · company statement") if i["claim"] else "")) if i["kind"] == "quote" else ""
            f.put((f"<h3>{esc(b['title'])}</h3>" if b.get("title") and j == 0 else "") + f'<p class="q{"" if i["kind"] == "quote" else " f"}">{esc(t)}{refs(doc, c, i["refs"])} <span class="tag">{esc(tag)}</span></p>', (1.9 if j == 0 and b.get("title") else 0) + lines(t + tag, 0.93) + 0.8)
    elif k == "hypotheses":
        by = {h["id"]: h for h in c["hypotheses"]}
        for i in b["items"]:
            f.put(*hyp(doc, c, by[i], b["view"]))


def sections(doc, c: dict, no: int, keys: set[str] | None = None, skip: set[str] = frozenset()) -> None:
    ch = c["chapters"][no - 1]
    f = Flow(doc, L(f"Kapitel {no}", f"Chapter {no}"))
    for s in ch["sections"]:
        if (keys is not None and s["key"] not in keys) or s["key"] in skip:
            continue
        f.start(s["title"])
        for b in s["blocks"]:
            block(doc, c, b, f)
    f.end()


def together(doc, c: dict, parts: list[tuple[int, set[str]]]) -> None:
    """Sections of several chapters one after the other on shared pages; sections without content are left out."""
    f = Flow(doc, L("Zusammenfassung", "Summary"))
    for no, keys in parts:
        for s in c["chapters"][no - 1]["sections"]:
            if s["key"] not in keys or not s["blocks"]:
                continue
            f.start(s["title"])
            for b in s["blocks"]:
                block(doc, c, b, f)
    f.end()
