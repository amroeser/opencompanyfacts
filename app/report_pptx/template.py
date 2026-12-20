"""Theme, master and layouts: everything a person can change in one place in PowerPoint (View > Slide Master)."""
from __future__ import annotations

from lxml import etree
from pptx import Presentation
from pptx.util import Inches

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS = f'xmlns:a="{A}" xmlns:p="{P}" xmlns:r="{R}"'
# Cambria and Calibri come with every Office (Windows and Mac) and have free twins of the same width (Caladea, Carlito).
HEAD, BODY = "Cambria", "Calibri"
COLORS = {"dk1": "14212B", "lt1": "FFFFFF", "dk2": "0B1E25", "lt2": "EDF2F2", "accent1": "1B5E6B", "accent2": "B4531F", "accent3": "8FB4BB", "accent4": "D9A441",
          "accent5": "A3352B", "accent6": "5F6F7A", "hlink": "1B5E6B", "folHlink": "5F6F7A"}
W, H, M = 13.333, 7.5, 0.7      # inches; M = margin left and right
CW = W - 2 * M
TOP, BOTTOM = 2.05, 6.42        # content area of the light slides

# placeholder: idx, type, x, y, w, h, size, font, colour, bold, prompt
KICK = (14, "body", M, 0.48, CW, 0.34, 14, BODY, "accent2", True, "Abschnitt")
TITLE = (0, "title", M, 0.82, CW, 1.08, 29, HEAD, "tx1", False, "Eine Aussage je Folie")
SRC = (22, "body", M, 6.5, CW, 0.3, 11, BODY, "accent6", False, "Quellen")
LAYOUTS: dict[str, dict] = {
    "cover": {"name": "Titelbild", "dark": True, "ph": [(13, "pic", 0, 0, W, H, 18, BODY, "bg1", False, "Bild 16:9"), (14, "body", M, 2.3, 7.2, 0.4, 18, BODY, "accent4", True, "Stimmung"),
              (0, "title", M, 2.72, 8.2, 1.75, 50, HEAD, "bg1", False, "Unternehmen"), (15, "body", M, 4.65, 6.9, 1.15, 20, BODY, "bg1", False, "Unterzeile"),
              (16, "body", M, 6.42, 8.6, 0.62, 12, BODY, "bg1", False, "Art, Datum, Hinweis"), (17, "body", 9.2, 6.75, 3.43, 0.28, 10, BODY, "bg1", False, "Bildnachweis")]},
    "divider": {"name": "Trennbild", "dark": True, "ph": [(13, "pic", 0, 0, W, H, 18, BODY, "bg1", False, "Bild 16:9"), (14, "body", M, 2.5, 7.2, 0.4, 18, BODY, "accent4", True, "Teil"),
                (0, "title", M, 2.92, 7.9, 1.75, 44, HEAD, "bg1", False, "Kapitel"), (15, "body", M, 4.85, 6.4, 1.5, 20, BODY, "bg1", False, "Worum es geht"),
                (17, "body", 9.2, 6.75, 3.43, 0.28, 10, BODY, "bg1", False, "Bildnachweis")]},
    "statement": {"name": "Kernaussage", "dark": True, "foot": True, "ph": [(14, "body", M, 0.75, CW, 0.4, 18, BODY, "accent4", True, "Abschnitt"), (0, "title", M, 1.2, 10.8, 1.75, 40, HEAD, "bg1", False, "Die wichtigste Aussage"),
                  (21, "body", M, 5.3, 10.4, 0.95, 18, BODY, "bg1", False, "Einordnung"), (*SRC[:8], "accent3", *SRC[9:])]},
    "chart": {"name": "Diagramm und Text", "foot": True, "ph": [KICK, TITLE, (20, "chart", M, TOP, 7.9, BOTTOM - TOP, 14, BODY, "tx1", False, "Diagramm"),
              (21, "body", 9.2, TOP + 0.25, 3.43, 4.0, 18, BODY, "tx1", False, "Text"), SRC]},
    "charts": {"name": "Zwei Diagramme", "foot": True, "ph": [KICK, TITLE, (20, "chart", M, TOP + 0.36, 5.75, 3.35, 14, BODY, "tx1", False, "Diagramm"), (23, "chart", 6.88, TOP + 0.36, 5.75, 3.35, 14, BODY, "tx1", False, "Diagramm"),
               (25, "body", M, TOP, 5.75, 0.34, 14, BODY, "tx1", True, "Titel"), (26, "body", 6.88, TOP, 5.75, 0.34, 14, BODY, "tx1", True, "Titel"), (21, "body", M, 5.82, CW, 0.62, 16, BODY, "tx1", False, "Text"), SRC]},
    "table": {"name": "Tabelle und Text", "foot": True, "ph": [KICK, TITLE, (20, "tbl", M, TOP, 7.9, BOTTOM - TOP, 14, BODY, "tx1", False, "Tabelle"),
              (21, "body", 9.2, TOP + 0.25, 3.43, 4.0, 18, BODY, "tx1", False, "Text"), SRC]},
    "wide": {"name": "Tabelle breit", "foot": True, "ph": [KICK, TITLE, (20, "tbl", M, TOP, CW, BOTTOM - TOP, 14, BODY, "tx1", False, "Tabelle"), SRC]},
    "columns": {"name": "Zwei Spalten", "foot": True, "ph": [KICK, TITLE, (25, "body", M, TOP, 5.6, 0.42, 20, BODY, "accent1", True, "Links"), (26, "body", 7.03, TOP, 5.6, 0.42, 20, BODY, "accent2", True, "Rechts"),
                (21, "body", M, TOP + 0.55, 5.6, 3.8, 17, BODY, "tx1", False, "Text"), (24, "body", 7.03, TOP + 0.55, 5.6, 3.8, 17, BODY, "tx1", False, "Text"), SRC]},
    "free": {"name": "Freie Fläche", "foot": True, "ph": [KICK, TITLE, SRC]},
    "tiles": {"name": "Große Zahlen und Diagramm", "foot": True, "ph": [KICK, TITLE, (25, "body", 7.45, TOP, 5.18, 0.34, 14, BODY, "tx1", True, "Titel"), (20, "chart", 7.45, TOP + 0.36, 5.18, 4.0, 14, BODY, "tx1", False, "Diagramm"), SRC]},
}
ORDER = list(LAYOUTS)
EN = {"Titelbild": "Title picture", "Trennbild": "Divider picture", "Kernaussage": "Key statement", "Diagramm und Text": "Chart and text", "Zwei Diagramme": "Two charts", "Tabelle und Text": "Table and text", "Tabelle breit": "Wide table",
      "Zwei Spalten": "Two columns", "Freie Fläche": "Free area", "Große Zahlen und Diagramm": "Large figures and chart", "Bild 16:9": "Picture 16:9", "Stimmung": "Line above", "Unternehmen": "Company", "Unterzeile": "Subtitle", "Art, Datum, Hinweis": "Type, date, notice",
      "Bildnachweis": "Picture credit", "Teil": "Part", "Kapitel": "Chapter", "Worum es geht": "About", "Abschnitt": "Section", "Die wichtigste Aussage": "Key message", "Einordnung": "Context", "Quellen": "Sources", "Eine Aussage je Folie": "One message per slide",
      "Diagramm": "Chart", "Text": "Text", "Titel": "Title", "Tabelle": "Table", "Links": "Left", "Rechts": "Right", "Fußzeile": "Footer", "Foliennummer": "Slide number", "Nur für Forschung und private Nutzung, keine Anlageberatung": "For research and private use only, not investment advice", "‹Nr.›": "‹#›"}


def emu(x: float) -> int:
    return int(Inches(x))


def font_ref(font: str) -> str:
    return "+mj-lt" if font == HEAD else "+mn-lt"


def _ph(i: int, spec: tuple) -> str:
    idx, typ, x, y, w, h, size, font, colour, bold, prompt = spec
    ph = '<p:ph type="title"/>' if typ == "title" else f'<p:ph type="{typ}" idx="{idx}"' + (' sz="quarter"' if typ != "pic" else "") + "/>"
    after = "<a:spcAft><a:spcPts val=\"800\"/></a:spcAft>" if idx in (21, 24) else "<a:spcAft><a:spcPts val=\"0\"/></a:spcAft>"
    ln = '<a:lnSpc><a:spcPct val="92000"/></a:lnSpc>' if typ == "title" else ""
    style = f'<a:lvl1pPr marL="0" indent="0" algn="l">{ln}<a:spcBef><a:spcPts val="0"/></a:spcBef>{after}<a:buNone/><a:defRPr sz="{int(size * 100)}" b="{int(bold)}"><a:solidFill><a:schemeClr val="{colour}"/></a:solidFill><a:latin typeface="{font_ref(font)}"/></a:defRPr></a:lvl1pPr>'
    anchor = "b" if typ == "title" and size >= 44 else "t"
    return f'''<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{prompt} {idx}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr>
<p:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
<p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0" anchor="{anchor}"><a:noAutofit/></a:bodyPr><a:lstStyle>{style}</a:lstStyle><a:p><a:r><a:rPr lang="de-DE"/><a:t>{prompt}</a:t></a:r></a:p></p:txBody></p:sp>'''


def foot(i: int, dark: bool, text: str, layout: bool) -> str:
    """Footer and slide number; on the layout with position, on a slide it inherits."""
    c = "accent3" if dark else "accent6"
    def one(k: int, typ: str, idx: int, x: float, w: float, algn: str, body: str) -> str:
        xf = f'<a:xfrm><a:off x="{emu(x)}" y="{emu(7.0)}"/><a:ext cx="{emu(w)}" cy="{emu(0.26)}"/></a:xfrm>' if layout else ""
        st = f'<a:lvl1pPr algn="{algn}"><a:defRPr sz="1000"><a:solidFill><a:schemeClr val="{c}"/></a:solidFill><a:latin typeface="+mn-lt"/></a:defRPr></a:lvl1pPr>' if layout else ""
        return f'<p:sp><p:nvSpPr><p:cNvPr id="{i + k}" name="{"Fußzeile" if typ == "ftr" else "Foliennummer"}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="{typ}" sz="quarter" idx="{idx}"/></p:nvPr></p:nvSpPr><p:spPr>{xf}</p:spPr><p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"/><a:lstStyle>{st}</a:lstStyle><a:p>{body}</a:p></p:txBody></p:sp>'
    return one(0, "ftr", 11, M, 10.6, "l", f'<a:r><a:rPr lang="de-DE"/><a:t>{text}</a:t></a:r>') + one(1, "sldNum", 12, W - M - 1.0, 1.0, "r", '<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr lang="de-DE"/><a:t>‹Nr.›</a:t></a:fld>')


TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'


def _csld(name: str, body: str, dark: bool) -> etree._Element:
    bg = '<p:bg><p:bgPr><a:solidFill><a:schemeClr val="tx2"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>' if dark else ""
    return etree.fromstring(f'<p:cSld {NS} name="{name}">{bg}<p:spTree>{TREE}{body}</p:spTree></p:cSld>')


def english(prs) -> None:
    """Names and prompts of the layouts in English."""
    for lay in prs.slide_layouts:
        root = lay._element.find(f"{{{P}}}cSld")
        root.set("name", EN[root.get("name")])
        for e in root.iter(f"{{{P}}}cNvPr"):
            n, _, i = e.get("name", "").rpartition(" ")
            e.set("name", f"{EN[n]} {i}" if n in EN and i.isdigit() else EN.get(e.get("name"), e.get("name")))
        for t in root.iter(f"{{{A}}}t"):
            t.text = EN.get(t.text, t.text)


def _lum(h: str) -> float:
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


def contrast(a: str, b: str) -> float:
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + .05) / (y + .05)


def tinted(hue: float) -> dict[str, str]:
    """The two warm accents take the colour of the cover picture: dark enough for text on white, light enough on the dark ground."""
    import colorsys

    def pick(levels: list[float], sat: float, on: str) -> str:
        for v in levels:
            h = "".join(f"{round(c * 255):02X}" for c in colorsys.hls_to_rgb(hue, v, sat))
            if contrast(h, on) >= 4.6:
                return h
        return COLORS["accent2"]
    return {**COLORS, "accent2": pick([.46 - i * .02 for i in range(20)], .62, COLORS["lt1"]), "accent4": pick([.55 + i * .02 for i in range(20)], .68, COLORS["dk2"])}


def new(colors: dict[str, str] | None = None):
    prs = Presentation()
    prs.slide_width, prs.slide_height = emu(W), emu(H)
    prs.part._element.find(f"{{{P}}}sldSz").attrib.pop("type", None)      # the template says 4:3
    master = prs.slide_master
    layouts = list(prs.slide_layouts)
    for old in layouts[len(ORDER):]:
        prs.slide_layouts.remove(old)
    for lay, key in zip(list(prs.slide_layouts), ORDER):
        spec = LAYOUTS[key]
        body = "".join(_ph(i, s) for i, s in enumerate(spec["ph"], start=2)) + (foot(40, bool(spec.get("dark")), "Nur für Forschung und private Nutzung, keine Anlageberatung", True) if spec.get("foot") else "")
        el = lay._element
        el.replace(el.find(f"{{{P}}}cSld"), _csld(spec["name"], body, bool(spec.get("dark"))))
        for k in ("type", "preserve"):
            el.attrib.pop(k, None)
        el.set("preserve", "1")
        el.set("userDrawn", "1")
    # master: same grid, so a new slide from any layout fits
    sp = {"title": (M, 0.82, CW, 1.08), "body": (M, TOP, CW, BOTTOM - TOP), "dt": (M, 7.0, 1.5, 0.26), "ftr": (M, 7.0, 10.6, 0.26), "sldNum": (W - M - 1, 7.0, 1.0, 0.26)}
    for s in master.placeholders:
        typ = s._element.find(f".//{{{P}}}ph").get("type")
        if typ in sp:
            s.left, s.top, s.width, s.height = (emu(v) for v in sp[typ])
    tx = master._element.find(f"{{{P}}}txStyles")
    for st, size in (("titleStyle", 3000),):
        lv = tx.find(f"{{{P}}}{st}").find(f"{{{A}}}lvl1pPr")
        lv.set("algn", "l")
        lv.find(f"{{{A}}}defRPr").set("sz", str(size))
    theme = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
    root = etree.fromstring(theme.blob)
    root.set("name", "Open Company Facts")
    cs = root.find(f".//{{{A}}}clrScheme")
    cs.set("name", "Open Company Facts")
    for k, v in (colors or COLORS).items():
        e = cs.find(f"{{{A}}}{k}")
        for c in list(e):
            e.remove(c)
        etree.SubElement(e, f"{{{A}}}srgbClr").set("val", v)
    fs = root.find(f".//{{{A}}}fontScheme")
    fs.set("name", "Open Company Facts")
    for k, f in (("majorFont", HEAD), ("minorFont", BODY)):
        fs.find(f"{{{A}}}{k}").find(f"{{{A}}}latin").set("typeface", f)
    theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return prs


def layout(prs, key: str):
    return prs.slide_layouts[ORDER.index(key)]


def spec(key: str, idx: int) -> tuple:
    return next(s for s in LAYOUTS[key]["ph"] if s[0] == idx)
