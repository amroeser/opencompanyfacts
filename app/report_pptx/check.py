"""What a finished deck must satisfy. Returns a list of findings; empty = fine."""
from __future__ import annotations

import io
import posixpath
import re
import zipfile
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE as ST

from app.report_pptx import fit, layout
from app.report_pptx import template as T
from app.report_pptx.deck import NB, NUM, look

FIXED = re.compile(r"(letzten?|last) 4 (Quartalen?|quarters)|12 (Monate|months) (bis|to)|\b\d\d/(19|20)\d\d\b|IDW S 1|(Of|Per) [A-Z]{3} 100|(Von|Je) 100|\b\d{1,2} (January|February|March|April|May|June|July|August|September|October|November|December)\b|§ 32d|Von 100|Je 100|\b1\. (Planjahr|Jahr)|\bCC BY(-SA)? \d\.\d|\b(19|20)\d\d\b|\b\d{1,2}\. (Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\b")


def _size(para, key: str, idx: int | None) -> float:
    for r in para.runs:
        if r.font.size:
            return r.font.size.pt
    return T.spec(key, idx)[6] if idx is not None else 18.0


def keys(prs) -> list[str]:
    names = {q: k for k, v in T.LAYOUTS.items() for q in (v["name"], T.EN[v["name"]])}
    return [names[s.slide_layout.name] for s in prs.slides]


def overflow(prs) -> list[str]:
    out = []
    for n, (s, key) in enumerate(zip(prs.slides, keys(prs)), 1):
        for sh in s.shapes:
            if (sh.left < -10 or sh.top < -10 or sh.left + sh.width > prs.slide_width + 10 or sh.top + sh.height > prs.slide_height + 10) and not sh.name.startswith("Form "):
                out.append(f"slide {n}: {sh.name} leaves the slide")
            if sh.has_text_frame and sh.text_frame.text.strip():
                idx = sh.placeholder_format.idx if sh.is_placeholder else None
                if idx in (11, 12):
                    continue
                head = idx == 0 or any("+mj-lt" == r.font.name for p in sh.text_frame.paragraphs for r in p.runs)
                font, box = (T.HEAD if head else T.BODY), sh.width / 12700
                paras = [(p.text, _size(p, key, idx), any(r.font.bold for r in p.runs)) for p in sh.text_frame.paragraphs]
                h = fit.height(paras, font, box, 8 if idx in (21, 24) else 0, .92 if idx == 0 else 1)
                if h > sh.height / 12700 + 1:
                    out.append(f"slide {n}: text higher than its box: {sh.text_frame.text[:50]}")
            if sh.has_table:
                ws = [c.width / 12700 for c in sh.table.columns]
                total = 0.0
                for r in sh.table.rows:
                    need = max(fit.height([(p.text, _size(p, key, None), any(x.font.bold for x in p.runs)) for p in c.text_frame.paragraphs], T.BODY, w - (c.margin_left + c.margin_right) / 12700) + (c.margin_top + c.margin_bottom) / 12700 for c, w in zip(r.cells, ws))
                    total += max(need, r.height / 12700)
                if sh.top / 12700 + total > (T.BOTTOM + .06) * 72:
                    out.append(f"slide {n}: table ends at {sh.top / 914400 + total / 72:.2f} in")
    return out


def package(path: Path) -> list[str]:
    """Every part is well-formed, every relation has its target, every id on a slide is used once: what PowerPoint would repair."""
    out = []
    z = zipfile.ZipFile(path)
    names = set(z.namelist())
    if len(names) != len(z.namelist()):
        out.append("a part is stored twice")
    for n in sorted(names):
        if n.endswith(".xlsx"):
            if zipfile.ZipFile(io.BytesIO(z.read(n))).testzip():
                out.append(f"{n}: broken workbook")
        if not n.endswith((".xml", ".rels")):
            continue
        try:
            root = etree.fromstring(z.read(n))
        except etree.XMLSyntaxError as e:
            out.append(f"{n}: {e}")
            continue
        if n.endswith(".rels"):
            base = posixpath.dirname(posixpath.dirname(n))
            for r in root:
                t = r.get("Target")
                full = t.lstrip("/") if t.startswith("/") else posixpath.normpath(posixpath.join(base, t))
                if r.get("TargetMode") != "External" and full not in names:
                    out.append(f"{n}: target {t} is missing")
        elif re.match(r"ppt/slides/slide\d+\.xml", n):
            ids = [e.get("id") for e in root.iter(f"{{{T.P}}}cNvPr")]
            if len(ids) != len(set(ids)):
                out.append(f"{n}: shape ids used twice")
    return out


def native(prs) -> list[str]:
    """Pictures only where a picture is meant; every chart has its data sheet; every slide has a title and notes with sources; theme colours only."""
    out = []
    for n, (s, key) in enumerate(zip(prs.slides, keys(prs)), 1):
        for sh in s.shapes:
            if (sh.shape_type == ST.PICTURE or sh.element.tag.endswith("}pic")) and key not in ("cover", "divider") and sh.name != "Bildband":
                out.append(f"slide {n}: a picture on a content slide")
            if sh.has_chart and sh.chart.part.chart_workbook.xlsx_part is None:
                out.append(f"slide {n}: chart without data sheet")
            if sh.has_text_frame and any(True for _ in sh.element.iter(f"{{{T.A}}}srgbClr")):
                out.append(f"slide {n}: fixed colour in {sh.name}")
        body = [sh for sh in s.shapes if not (sh.is_placeholder and sh.placeholder_format.idx in (0, 11, 12, 14, 17, 22)) and not sh.name.startswith("Bildband") and (sh.has_chart or sh.has_table or (sh.has_text_frame and len(sh.text_frame.text.strip()) > 3))]
        if not body:
            out.append(f"slide {n}: nothing on it but the title")
        if not (s.shapes.title and s.shapes.title.text_frame.text.strip()):
            out.append(f"slide {n}: no title")
        if not s.has_notes_slide or not re.search("Quelle|Source", s.notes_slide.notes_text_frame.text):
            out.append(f"slide {n}: notes without sources")
    return out


def _tokens(text: str) -> set[str]:
    return set(NUM.findall(FIXED.sub(" ", text.replace(NB, " "))))


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(b))


def traceable(prs, ledger: list[dict], model: dict, sources: int) -> list[str]:
    """Every number on a slide is in the ledger of that slide; every ledger entry with a path equals the model."""
    out = []
    for x in ledger:
        if x["path"]:
            v = look(model, x["path"])
            if isinstance(v, (int, float)) and not _same(v, x["value"]):
                out.append(f"slide {x['slide']}: {x['path']} is {v}, printed from {x['value']}")
        if not x["source"]:
            out.append(f"slide {x['slide']}: {x['label']} has no source")
    for n, s in enumerate(prs.slides, 1):
        mine = [x for x in ledger if x["slide"] == n]
        known = set().union(*[_tokens(x["text"]) for x in mine])
        values = [x["value"] for x in mine if isinstance(x["value"], (int, float))]
        texts = []
        for sh in s.shapes:
            idx = sh.placeholder_format.idx if sh.is_placeholder else None
            if sh.has_text_frame and idx not in (11, 12, 17) and not sh.name.startswith(("Seite ", "Bildband")):
                t = sh.text_frame.text
                if idx == 22:
                    if any(int(q) > sources for q in re.findall(r"\[(\d+)\]", t)):
                        out.append(f"slide {n}: unknown source in {t}")
                else:
                    texts.append(t)
            if sh.has_table:
                texts += [c.text_frame.text for r in sh.table.rows for c in r.cells]
            if sh.has_chart:
                for p in sh.chart.plots:
                    for ser in p.series:
                        for v in ser.values:
                            if v is not None and not any(abs(v - q / k) <= .5000001 * 10.0 ** -dig for q in values for k in (1, 1e6, 1e9, .01) for dig in ((2,) if k == 1 else (0,))) and not any(abs(v - q) <= .0500001 for q in values):
                                out.append(f"slide {n}: chart value {v} has no source")
        name = model["company"]["name"]
        for t in texts:
            extra = {q for q in _tokens(t.replace(NB, " ").replace(name, " ")) if q not in known}
            if extra:
                out.append(f"slide {n}: numbers without source {sorted(extra)} in: {t[:80]}")
    return out


def cover(prs) -> list[str]:
    """A content slide below a third looks unfinished; white space above that is meant."""
    return [f"slide {n}: covers {c:.0%} of the usable area" for n, c in layout.measure(prs, keys(prs)) if c < 0.35]


WORDS, ELEMENTS, AREA = 100, 16, .62      # words and elements: ninetieth percentile of the deck of 3 December 2026; area: stricter than that deck


def calm(prs) -> list[str]:
    """Limits of the calm deck on every content slide; contents, sources and credits are lists and only have to fit."""
    out, cov, total = [], dict(layout.measure(prs, keys(prs))), len(prs.slides)
    if total > 20:
        out.append(f"slide 21: {total} slides, twenty is the limit")
    for n, (s, key) in enumerate(zip(prs.slides, keys(prs)), 1):
        if key in ("cover", "divider", "wide") or n == 2:
            continue
        words = visuals = elements = 0
        for sh in s.shapes:
            idx = sh.placeholder_format.idx if sh.is_placeholder else None
            if idx in (11, 12, 22):
                continue
            t = sh.text_frame.text if sh.has_text_frame else " ".join(c.text_frame.text for r in sh.table.rows for c in r.cells) if sh.has_table else ""
            visuals += bool(sh.has_chart or sh.has_table or sh.element.tag.endswith("}pic"))
            elements += bool(t.strip() or sh.has_chart)
            words += len(t.split())
            if idx == 21 and sh.has_text_frame and (len(sh.text_frame.paragraphs) > 3 or len(t.split()) > 34):
                out.append(f"slide {n}: side text of {len(t.split())} words")
        if words > WORDS or elements > ELEMENTS or visuals > 1 or cov[n] > AREA:
            out.append(f"slide {n}: {words} words, {elements} elements, {visuals} visuals, {cov[n]:.0%} of the area")
    return out


BAND = {"words": (37, 110), "elements": (4, 16), "area": (.42, .93)}      # lowest and highest content slide of the deck of 3 December 2026


def values(prs) -> list[tuple[int, int, int, float]]:
    """(slide, words, elements, area) of every content slide; contents, sources and credits are lists and stay out."""
    out, cov = [], dict(layout.measure(prs, keys(prs)))
    for n, (s, key) in enumerate(zip(prs.slides, keys(prs)), 1):
        if key in ("cover", "divider", "wide") or n == 2:
            continue
        words = elements = 0
        for sh in s.shapes:
            if sh.is_placeholder and sh.placeholder_format.idx in (11, 12, 22):
                continue
            t = sh.text_frame.text if sh.has_text_frame else " ".join(c.text_frame.text for r in sh.table.rows for c in r.cells) if sh.has_table else ""
            elements += bool(t.strip() or sh.has_chart)
            words += len(t.split())
        out.append((n, words, elements, cov[n]))
    return out


def band(prs) -> list[str]:
    out = [] if len(prs.slides) <= 20 else [f"slide 21: {len(prs.slides)} slides, twenty is the limit"]
    for n, *vals in values(prs):
        for (name, (lo, hi)), x in zip(BAND.items(), vals):
            if not lo - 1e-9 <= round(x, 2) <= hi + 1e-9:
                out.append(f"slide {n}: {name} {x:.2f} outside {lo} to {hi}")
    return out


def run(path: Path, result: dict, model: dict) -> list[str]:
    prs = Presentation(str(path))
    if result.get("standard"):
        return package(path) + overflow(prs) + native(prs) + band(prs) + traceable(prs, result["ledger"], model, len(result["sources"]))
    if result.get("calm"):
        return package(path) + overflow(prs) + native(prs) + calm(prs) + traceable(prs, result["ledger"], model, len(result["sources"]))
    few = [] if result.get("long") or len(prs.slides) <= 20 else [f"slide 21: {len(prs.slides)} slides, twenty is the limit"]
    return few + package(path) + overflow(prs) + native(prs) + cover(prs) + traceable(prs, result["ledger"], model, len(result["sources"]))
