"""Save so that the same input gives the same bytes: fixed times in the zip and in the workbooks inside the charts."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

from lxml import etree

STAMP = (2000, 1, 1, 0, 0, 0)


A = "http://schemas.openxmlformats.org/drawingml/2006/main"
C = "http://schemas.openxmlformats.org/drawingml/2006/chart"
LANG = "de-DE"


def german(name: str, blob: bytes, lang: str = LANG) -> bytes:
    """Every text carries its proofreading language. Without it PowerPoint falls back to a language code it shows as "Afar".
    Runs that a slide marks as English (quotes from English reports) keep en-US; everything else is German."""
    if not name.startswith("ppt/") or not name.endswith(".xml"):
        return blob
    root = etree.fromstring(blob)
    slide = re.match(r"ppt/slides/slide\d+\.xml", name)
    for p in root.iter(f"{{{A}}}p"):
        for r in [*p.findall(f"{{{A}}}r"), *p.findall(f"{{{A}}}fld"), *p.findall(f"{{{A}}}br")]:
            if r.find(f"{{{A}}}rPr") is None:
                r.insert(0, etree.Element(f"{{{A}}}rPr"))
        if p.find(f"{{{A}}}endParaRPr") is None:
            etree.SubElement(p, f"{{{A}}}endParaRPr")
    for tag in ("rPr", "defRPr", "endParaRPr"):
        for e in root.iter(f"{{{A}}}{tag}"):
            if not (slide and tag == "rPr" and e.get("lang") in ("de-DE", "en-GB", "en-US")):
                e.set("lang", lang)
    if root.tag == f"{{{C}}}chartSpace":
        e = root.find(f"{{{C}}}lang")
        if e is None:
            e = etree.Element(f"{{{C}}}lang")
            first = root.find(f"{{{C}}}date1904")
            root.insert(0 if first is None else 1, e)
        e.set("val", lang)
    if name == "ppt/presentation.xml":
        P = root.nsmap["p"]
        st = root.find(f"{{{P}}}defaultTextStyle")
        if st is None:
            st = etree.SubElement(root, f"{{{P}}}defaultTextStyle")
            ext = root.find(f"{{{P}}}extLst")
            if ext is not None:
                ext.addprevious(st)
        if st.find(f"{{{A}}}defPPr") is None:
            d = etree.Element(f"{{{A}}}defPPr")
            etree.SubElement(d, f"{{{A}}}defRPr").set("lang", lang)
            st.insert(0, d)
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _rezip(data: bytes, when: str, lang: str = LANG) -> bytes:
    src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for name in src.namelist():
            blob = german(name, src.read(name), lang)
            if name.endswith(".xlsx"):
                blob = _rezip(blob, when)
            elif name == "docProps/core.xml":
                blob = re.sub(rb"(<dcterms:(created|modified)[^>]*>)[^<]*", lambda m: m.group(1) + when.encode(), blob)
            elif name.endswith((".jpg", ".jpeg", ".png")):
                z.writestr(zipfile.ZipInfo(name, STAMP), blob, zipfile.ZIP_STORED)
                continue
            z.writestr(zipfile.ZipInfo(name, STAMP), blob, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def save(prs, path: Path, day: str, lang: str = LANG) -> int:
    buf = io.BytesIO()
    prs.save(buf)
    data = _rezip(buf.getvalue(), f"{day}T00:00:00Z", lang)
    path.write_bytes(data)
    return len(data)
