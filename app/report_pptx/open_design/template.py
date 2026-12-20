"""Theme B: colours, fonts and layouts. Tokens from design-systems/publication/tokens.css of nexu-io/open-design, commit
de4359c6ee6b4f36f9585b7d6c146e26ccb7f2bf (Apache-2.0): --bg, --fg, --fg-2, --surface, --border, --accent, --font-display (its second
choice, Arial), --font-body (Georgia), radius 0, no shadow. Both fonts come with Windows, macOS and Office."""
from __future__ import annotations

from lxml import etree
from pptx import Presentation

from app.report_pptx.classic import template as A

HEAD, BODY = "Arial", "Georgia"
COLORS = {"dk1": "0B0B0B", "lt1": "FFFFFF", "dk2": "333333", "lt2": "F6F6F6", "accent1": "C1121F", "accent2": "0B0B0B", "accent3": "B4B4B4", "accent4": "6E6E6E",
          "accent5": "8E0D17", "accent6": "595959", "hlink": "0B0B0B", "folHlink": "595959"}
W, H, M = 13.333, 7.5, 0.6
TOP, BOTTOM, CW = 1.95, 6.5, W - 2 * M
emu = A.emu
NS, P, AN = A.NS, A.P, A.A
# idx, type, x, y, w, h, size, font, colour, bold, prompt
KICK = (14, "body", M, 0.46, 6.0, 0.28, 13, HEAD, "accent1", True, "Rubrik")
TITLE = (0, "title", M, 0.84, 11.0, 1.1, 30, HEAD, "tx1", True, "Schlagzeile")
SRC = (22, "body", M, 6.62, 9.6, 0.26, 10, HEAD, "accent6", False, "Quellen")
TXT = [(21, "body", 9.0, 2.0, 3.7, 4.4, 18, BODY, "tx1", False, "Text"), (24, "body", 9.0, 2.0, 3.7, 4.4, 18, BODY, "tx1", False, "Text")]
HDS = [(25, "body", M, 2.0, 5, .36, 15, HEAD, "tx1", True, "Zwischentitel"), (26, "body", 7, 2.0, 5, .36, 15, HEAD, "tx1", True, "Zwischentitel")]
LAYOUTS: dict[str, dict] = {
    "cover": {"name": "Titelseite", "ph": [(13, "pic", 5.35, 0, 7.983, H, 14, BODY, "tx1", False, "Bild"), (14, "body", M, 1.05, 4.2, .36, 14, HEAD, "bg1", True, "Rubrik"), (0, "title", M, 1.75, 4.45, 2.3, 44, HEAD, "tx1", True, "Unternehmen"),
              (15, "body", M, 4.2, 4.3, 1.5, 19, BODY, "dk2", False, "Vorspann"), (16, "body", M, 6.35, 4.45, .75, 11, HEAD, "accent6", False, "Art, Datum, Hinweis"), (17, "body", 9.6, 7.2, 3.733, .3, 9, HEAD, "bg1", False, "Bildnachweis")]},
    "divider": {"name": "Kapitel", "ph": [(13, "pic", 0, 0, 8.5, H, 14, BODY, "tx1", False, "Bild"), (14, "body", 9.0, .6, 3.8, .36, 15, HEAD, "bg1", True, "Teil"), (0, "title", 9.0, 1.5, 3.85, 2.9, 38, HEAD, "bg1", True, "Kapitel"),
                (15, "body", 9.0, 4.6, 3.8, 2.2, 19, BODY, "bg1", False, "Vorspann"), (17, "body", 0, 7.2, 3.733, .3, 9, HEAD, "bg1", False, "Bildnachweis")]},
    "statement": {"name": "Kernaussage", "foot": True, "ph": [(14, "body", M, .6, 4.4, .36, 15, HEAD, "accent3", True, "Rubrik"), (0, "title", M, 1.5, 4.35, 3.2, 36, HEAD, "bg1", True, "Kernaussage"),
                  (21, "body", 6.0, 5.2, 6.73, 1.2, 18, BODY, "tx1", False, "Einordnung"), (22, "body", 6.0, 6.62, 6.73, .26, 10, HEAD, "accent6", False, "Quellen")]},
    "chart": {"name": "Diagramm und Text", "foot": True, "ph": [KICK, TITLE, (20, "chart", M, TOP, 8, 4.4, 14, HEAD, "tx1", False, "Diagramm"), TXT[0], SRC]},
    "charts": {"name": "Zwei Diagramme", "foot": True, "ph": [KICK, TITLE, (20, "chart", M, TOP, 6, 3.4, 14, HEAD, "tx1", False, "Diagramm"), (23, "chart", 7, TOP, 5.7, 3.4, 14, HEAD, "tx1", False, "Diagramm"), *HDS, TXT[0], SRC]},
    "table": {"name": "Tabelle und Text", "foot": True, "ph": [KICK, TITLE, (20, "tbl", M, TOP, 8, 4.4, 14, HEAD, "tx1", False, "Tabelle"), TXT[0], SRC]},
    "wide": {"name": "Tabelle", "foot": True, "ph": [KICK, TITLE, (20, "tbl", M, TOP, CW, 4.4, 14, HEAD, "tx1", False, "Tabelle"), SRC]},
    "columns": {"name": "Zwei Spalten", "foot": True, "ph": [KICK, TITLE, *HDS, *TXT, SRC]},
    "free": {"name": "Inhalt", "foot": True, "ph": [KICK, TITLE, SRC]},
    "tiles": {"name": "Zahlen und Diagramm", "foot": True, "ph": [KICK, TITLE, HDS[0], (20, "chart", 7.5, TOP, 5.2, 4.4, 14, HEAD, "tx1", False, "Diagramm"), SRC]},
}
ORDER = list(LAYOUTS)
SCHEME = {"dk2": "tx2"}


def font_ref(font: str) -> str:
    return "+mj-lt" if font == HEAD else "+mn-lt"


def _rect(i: int, name: str, x: float, y: float, w: float, h: float, colour: str) -> str:
    return f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name}"/><p:cNvSpPr/><p:nvPr userDrawn="1"/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:solidFill><a:schemeClr val="{colour}"/></a:solidFill><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:endParaRPr lang="de-DE"/></a:p></p:txBody></p:sp>'


def _ph(i: int, spec: tuple) -> str:
    idx, typ, x, y, w, h, size, font, colour, bold, prompt = spec
    ph = '<p:ph type="title"/>' if typ == "title" else f'<p:ph type="{typ}" idx="{idx}"' + (' sz="quarter"' if typ != "pic" else "") + "/>"
    after = 900 if idx in (21, 24) else 0
    ln = '<a:lnSpc><a:spcPct val="95000"/></a:lnSpc>' if typ == "title" else '<a:lnSpc><a:spcPct val="104000"/></a:lnSpc>' if idx in (15, 21, 24) else ""
    spc = ' spc="-30"' if typ == "title" else ' spc="20"' if idx == 14 else ""
    style = f'<a:lvl1pPr marL="0" indent="0" algn="l">{ln}<a:spcBef><a:spcPts val="0"/></a:spcBef><a:spcAft><a:spcPts val="{after}"/></a:spcAft><a:buNone/><a:defRPr sz="{int(size * 100)}" b="{int(bold)}"{spc}><a:solidFill><a:schemeClr val="{SCHEME.get(colour, colour)}"/></a:solidFill><a:latin typeface="{font_ref(font)}"/></a:defRPr></a:lvl1pPr>'
    return f'''<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{prompt} {idx}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr>{ph}</p:nvPr></p:nvSpPr>
<p:spPr><a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(h)}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
<p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"><a:noAutofit/></a:bodyPr><a:lstStyle>{style}</a:lstStyle><a:p><a:r><a:rPr lang="de-DE"/><a:t>{prompt}</a:t></a:r></a:p></p:txBody></p:sp>'''


def foot(i: int, text: str, layout: bool, key: str = "") -> str:
    def one(k: int, typ: str, idx: int, x: float, y: float, w: float, algn: str, size: int, bold: int, body: str) -> str:
        xf = f'<a:xfrm><a:off x="{emu(x)}" y="{emu(y)}"/><a:ext cx="{emu(w)}" cy="{emu(.26)}"/></a:xfrm>' if layout else ""
        st = f'<a:lvl1pPr algn="{algn}"><a:defRPr sz="{size}" b="{bold}"><a:solidFill><a:schemeClr val="{"tx1" if bold else "accent6"}"/></a:solidFill><a:latin typeface="+mj-lt"/></a:defRPr></a:lvl1pPr>' if layout else ""
        return f'<p:sp><p:nvSpPr><p:cNvPr id="{i + k}" name="{"Fußzeile" if typ == "ftr" else "Foliennummer"}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="{typ}" sz="quarter" idx="{idx}"/></p:nvPr></p:nvSpPr><p:spPr>{xf}</p:spPr><p:txBody><a:bodyPr lIns="0" tIns="0" rIns="0" bIns="0" anchor="t"/><a:lstStyle>{st}</a:lstStyle><a:p>{body}</a:p></p:txBody></p:sp>'
    return one(0, "ftr", 11, 6.0 if key == "statement" else M, 7.02, 6.73 if key == "statement" else 10.5, "l", 900, 0, f'<a:r><a:rPr lang="de-DE"/><a:t>{text}</a:t></a:r>') + one(1, "sldNum", 12, W - M - 1, .46, 1.0, "r", 1300, 1, '<a:fld id="{B6F15528-21DE-4FAA-801E-634DDDAF4B2B}" type="slidenum"><a:rPr lang="de-DE"/><a:t>‹Nr.›</a:t></a:fld>')


def new():
    prs = Presentation()
    prs.slide_width, prs.slide_height = emu(W), emu(H)
    master = prs.slide_master
    for old in list(prs.slide_layouts)[len(ORDER):]:
        prs.slide_layouts.remove(old)
    for lay, key in zip(list(prs.slide_layouts), ORDER):
        spec = LAYOUTS[key]
        fixed = {"cover": _rect(60, "Schild", M - .12, 1.0, 4.45, .42, "accent1"), "divider": _rect(60, "Fläche", 8.5, 0, W - 8.5, H, "accent1"), "statement": _rect(60, "Fläche", 0, 0, 5.4, H, "tx1")}.get(key, _rect(60, "Kopflinie", M, .3, W - 2 * M, .045, "tx1"))
        pics = [s for s in spec["ph"] if s[1] == "pic"]
        body = "".join(_ph(2 + i, s) for i, s in enumerate(pics)) + fixed + "".join(_ph(5 + i, s) for i, s in enumerate(s for s in spec["ph"] if s[1] != "pic")) + (foot(40, "Nur für Forschung und private Nutzung, keine Anlageberatung", True, key) if spec.get("foot") else "")
        el = lay._element
        el.replace(el.find(f"{{{P}}}cSld"), etree.fromstring(f'<p:cSld {NS} name="{spec["name"]}"><p:spTree>{A.TREE}{body}</p:spTree></p:cSld>'))
        el.attrib.pop("type", None)
        el.set("preserve", "1")
        el.set("userDrawn", "1")
    for s in master.placeholders:
        typ = s._element.find(f".//{{{P}}}ph").get("type")
        box = {"title": (M, .84, 11.0, 1.1), "body": (M, TOP, CW, BOTTOM - TOP), "dt": (M, 7.02, 1.5, .26), "ftr": (M, 7.02, 10.5, .26), "sldNum": (W - M - 1, .46, 1.0, .26)}.get(typ)
        if box:
            s.left, s.top, s.width, s.height = (emu(v) for v in box)
    lv = master._element.find(f"{{{P}}}txStyles").find(f"{{{P}}}titleStyle").find(f"{{{AN}}}lvl1pPr")
    lv.set("algn", "l")
    lv.find(f"{{{AN}}}defRPr").set("sz", "3000")
    theme = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
    root = etree.fromstring(theme.blob)
    root.set("name", "Open Company Facts B")
    sc = root.find(f".//{{{AN}}}clrScheme")
    sc.set("name", "Publication")
    for k, v in COLORS.items():
        e = sc.find(f"{{{AN}}}{k}")
        for c in list(e):
            e.remove(c)
        etree.SubElement(e, f"{{{AN}}}srgbClr").set("val", v)
    fs = root.find(f".//{{{AN}}}fontScheme")
    fs.set("name", "Publication")
    for k, f in (("majorFont", HEAD), ("minorFont", BODY)):
        fs.find(f"{{{AN}}}{k}").find(f"{{{AN}}}latin").set("typeface", f)
    theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return prs


def layout(prs, key: str):
    return prs.slide_layouts[ORDER.index(key)]


def spec(key: str, idx: int) -> tuple:
    return next(s for s in LAYOUTS[key]["ph"] if s[0] == idx)
