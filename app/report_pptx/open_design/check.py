"""Checks for theme B: package, overflow, native objects, cover, traceability; and the comparison of two ledgers."""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.enum.text import PP_ALIGN

from app.report_pptx import check as A
from app.report_pptx import fit
from app.report_pptx.open_design import template as T


def keys(prs) -> list[str]:
    names = {v["name"]: k for k, v in T.LAYOUTS.items()}
    return [names[s.slide_layout.name] for s in prs.slides]


def _para(sh, p, key: str) -> tuple[float, str, bool]:
    idx = sh.placeholder_format.idx if sh.is_placeholder else None
    sp = T.spec(key, idx) if idx is not None else None
    k = next((r.font.size.pt for r in p.runs if r.font.size), sp[6] if sp else 18)
    font = sp[7] if sp else T.HEAD if any(r.font.name == "+mj-lt" for r in p.runs) else T.BODY
    return k, font, bool(sp and sp[9]) or any(r.font.bold for r in p.runs)


def overflow(prs) -> list[str]:
    out = []
    for n, (s, key) in enumerate(zip(prs.slides, keys(prs)), 1):
        for sh in s.shapes:
            if sh.left < -10 or sh.top < -10 or sh.left + sh.width > prs.slide_width + 10 or sh.top + sh.height > prs.slide_height + 10:
                out.append(f"slide {n}: {sh.name} leaves the slide")
            idx = sh.placeholder_format.idx if sh.is_placeholder else None
            if sh.has_text_frame and sh.text_frame.text.strip() and idx not in (11, 12):
                after, space = (9 if idx in (21, 24) else 0), (.95 if idx == 0 else 1.04 if idx in (15, 21, 24) else 1)
                h = sum(fit.height([(p.text, *(_para(sh, p, key)[i] for i in (0, 2)))], _para(sh, p, key)[1], sh.width / 12700, 0, space) for p in sh.text_frame.paragraphs) + after * (len(sh.text_frame.paragraphs) - 1)
                if h > sh.height / 12700 + 1.5:
                    out.append(f"slide {n}: text higher than its box: {sh.text_frame.text[:50]}")
            if sh.has_table and (sh.top + sum(r.height for r in sh.table.rows)) / 914400 > T.BOTTOM + .06:
                out.append(f"slide {n}: table too long")
    return out


def cover(prs) -> list[tuple[int, float]]:
    out = []
    for n, (s, key) in enumerate(zip(prs.slides, keys(prs)), 1):
        if key in ("cover", "divider"):
            continue
        x0, x1, y0, y1 = (6.0, T.W - T.M, .85, 6.45) if key == "statement" else (T.M, T.W - T.M, 0, T.BOTTOM)
        if key != "statement":
            t = s.shapes.title
            k = next((r.font.size.pt for p in t.text_frame.paragraphs for r in p.runs if r.font.size), T.spec(key, 0)[6])
            y0 = .84 + fit.lines(t.text_frame.text, T.HEAD, k, T.CW * 72, True) * k * 1.15 * .95 / 72 + .3
        nx, ny = round((x1 - x0) * 10), round((y1 - y0) * 10)
        grid = [[False] * nx for _ in range(ny)]
        for sh in s.shapes:
            idx = sh.placeholder_format.idx if sh.is_placeholder else None
            if idx in (0, 11, 12, 14, 17, 22):
                continue
            x, y, w, h = (v / 914400 for v in (sh.left, sh.top, sh.width, sh.height))
            rects = []
            if sh.has_chart or sh.name == "Bildband" or sh.name.startswith("Form"):
                rects = [(x, y, w, h)]
            elif sh.has_table:
                rects = [(x, y, w, sum(r.height for r in sh.table.rows) / 914400)]
            elif sh.has_text_frame and sh.text_frame.text.strip():
                cy = y
                for p in sh.text_frame.paragraphs:
                    k, font, bold = _para(sh, p, key)
                    ln = fit.lines(p.text, font, k, w * 72, bold)
                    tw = w if ln > 1 else min(w, fit.width(p.text, font, k, bold) / 72)
                    ph = ln * k * fit.LINE[font] / 72
                    rects.append((x + w - tw if p.alignment == PP_ALIGN.RIGHT else x, cy, tw + .12, ph + .1))
                    cy += ph + (9 / 72 if idx in (21, 24) else 0)
            for a, b, c, d in rects:
                for j in range(max(0, round((b - y0) * 10)), min(ny, round((b + d - y0) * 10))):
                    for i in range(max(0, round((a - x0) * 10)), min(nx, round((a + c - x0) * 10))):
                        grid[j][i] = True
        out.append((n, sum(map(sum, grid)) / (nx * ny)))
    return out


def native(prs) -> list[str]:
    out = []
    for n, s in enumerate(prs.slides, 1):
        for sh in s.shapes:
            if sh.has_chart and sh.chart.part.chart_workbook.xlsx_part is None:
                out.append(f"slide {n}: chart without data sheet")
            if sh.element.tag.endswith("}pic") and sh.name not in ("Bild", "Bildband"):
                out.append(f"slide {n}: unexpected picture {sh.name}")
        if not s.shapes.title or not s.shapes.title.text_frame.text.strip():
            out.append(f"slide {n}: no title")
        if not s.has_notes_slide or "Quelle" not in s.notes_slide.notes_text_frame.text:
            out.append(f"slide {n}: notes without sources")
    return out


def run(path: Path, result: dict, model: dict) -> list[str]:
    prs = Presentation(str(path))
    return A.package(path) + overflow(prs) + native(prs) + [f"slide {n}: covers {c:.0%}" for n, c in cover(prs) if c < .6] + A.traceable(prs, result["ledger"], model, len(result["sources"]))


def same_numbers(a: dict, b: dict) -> list[str]:
    """Two results of the same model: every printed number, label and source, slide by slide; the index of the strips of theme B is its own."""
    def rows(r: dict) -> list[tuple]:
        return [(x["slide"], x["text"], x["label"], x["source"], repr(x["value"]), x["path"], x["calc"]) for x in r["ledger"] if x["label"] != "Bildband auf Folie"]
    ra, rb = rows(a), rows(b)
    out = [f"only in A: {x}" for x in ra if x not in rb] + [f"only in B: {x}" for x in rb if x not in ra]
    if a["sources"] != b["sources"]:
        out.append("different sources")
    return out
