"""Presentation: opens cleanly, nothing overflows, charts and tables are native, notes carry sources, every number is traceable, same input gives the same file."""
from __future__ import annotations

import copy
import zipfile

import pytest

pytest.importorskip("pptx")
from PIL import Image  # noqa: E402
from pptx import Presentation  # noqa: E402

from app.report_pptx import check, pictures, slides  # noqa: E402
from app.report_pptx import template as T  # noqa: E402
from tests.api.test_report_pdf import YEARS, model  # noqa: E402

PEERS = {"basis": "OICS IN", "note": "", "excluded": {}, "agg": {"pe": {"median": 15.0, "per_share": 20.0, "n": 5}},
         "rows": [{"name": f"Firma {c}", "country": "DE", "year": 2025, "pe": 10.0 + i, "pb": 2.0, "price_date": "2026-06-30"} for i, c in enumerate("ABCDE")]}
SEGMENTS = {"label": "Revenue by region", "year": 2025, "filing_id": "00000000-0000-0000-0000-000000000001", "page": 3, "items": [["Europe", 8e8], ["Americas", 4.5e8]]}
RATIOS = [{"year": y, "net_income": 9e7, "equity": 7e8, "roe": 0.1 + i / 100, "payout": 0.4, "total_assets": 1e9} for i, y in enumerate(YEARS)]


def equity_value(base: dict) -> dict:
    return {"items": {k: {"roe": r, "idw": v, "market": v} for k, r, v in (("down", .08, 8.0), ("base", .1, 10.0), ("up", .12, 12.0))}, "k_after": .08, "growth": .01,
            "base_rate": base["base_rate"], "beta": base["beta"], "faub": base["faub"], "peers": {"rows": [], "agg": {}}}


CASES = {
    "full": lambda: model(peers=PEERS, segments=SEGMENTS),
    "full_without_price": lambda: model(price=None, price_issue="no_price", gap=None, peers=PEERS),
    "bank": lambda: model("financial", financial="a bank", ratios=RATIOS, equity_value=equity_value(model())),
    "insurer_without_value": lambda: model("financial", financial="an insurer", ratios=[], equity_value={"missing": ["shares"]}),
    "short": lambda: model("short", missing=["tax", "beta"]),
    "nothing": lambda: model("short", missing=["history"], years=[], v={}, src={}, base=None, shares=None, price=None, price_issue="no_price", gap=None),
}


@pytest.fixture(scope="module")
def decks(tmp_path_factory):
    d = tmp_path_factory.mktemp("decks")
    out = {}
    for k, f in CASES.items():
        m = slides.normal(f())
        out[k] = (d / f"{k}.pptx", slides.make(m, [], d / f"{k}.pptx"), m)
    return out


@pytest.mark.parametrize("kind", list(CASES))
def test_every_company_type_gives_a_clean_deck(decks, kind):
    path, r, m = decks[kind]
    assert check.run(path, r, m) == []
    prs = Presentation(str(path))
    assert prs.slide_width / prs.slide_height == pytest.approx(16 / 9, abs=1e-3)
    assert r["slides"] == len(prs.slides) >= 7
    text = "\n".join(_texts(prs))
    for must in ("keine Anlageberatung", "kein Gutachten"):
        assert must in text, must
    assert "Müller & Söhne Größe AG" in text


def test_full_deck_has_native_charts_tables_layouts_and_sections(decks):
    path, _, _ = decks["full"]
    prs = Presentation(str(path))
    shapes = [sh for s in prs.slides for sh in s.shapes]
    assert sum(sh.has_chart for sh in shapes) >= 5 and sum(sh.has_table for sh in shapes) >= 3
    assert [la.name for la in prs.slide_layouts] == [v["name"] for v in T.LAYOUTS.values()]
    z = zipfile.ZipFile(path)
    assert b"sectionLst" in z.read("ppt/presentation.xml")
    theme = z.read("ppt/theme/theme1.xml").decode()
    assert 'typeface="Cambria"' in theme and 'typeface="Calibri"' in theme and T.COLORS["accent1"] in theme
    titles = [s.shapes.title.text_frame.text for s in prs.slides]
    assert all(titles) and not any(t.endswith(".") for t in titles)


def test_the_printed_value_is_the_value_of_the_calculation(decks):
    path, r, m = decks["full"]
    want = m["scenarios"]["items"]["base"]["per_share"]
    hit = [x for x in r["ledger"] if x["path"] == "scenarios.items.base.per_share"]
    assert hit and all(x["value"] == want for x in hit) and f"{want:.2f}".replace(".", ",") in hit[0]["text"]


def test_the_checks_find_planted_faults(decks, tmp_path):
    path, r, m = decks["full"]
    prs = Presentation(str(path))
    prs.slides[2].shapes.title.text_frame.text = "Der Kurs liegt bei 987,65 EUR"
    prs.slides[5].shapes.title.text_frame.text = "Sehr lange Aussage " * 20
    bad = tmp_path / "bad.pptx"
    prs.save(str(bad))
    found = " ".join(check.run(bad, r, m))
    assert "987,65" in found and "higher than its box" in found
    wrong = copy.deepcopy(m)
    wrong["scenarios"]["items"]["base"]["per_share"] += 1
    assert any("per_share" in x for x in check.run(path, r, wrong))


def test_same_input_same_bytes(decks, tmp_path):
    path, _, m = decks["full"]
    slides.make(m, [], tmp_path / "again.pptx")
    assert path.read_bytes() == (tmp_path / "again.pptx").read_bytes()


def test_pictures_are_cut_to_16_9_never_enlarged_and_credited(tmp_path):
    src = tmp_path / "p.jpg"
    Image.effect_noise((900, 1300), 60).convert("RGB").save(src)
    _, size = pictures.crop(src)
    assert size == (900, 506)
    pic = {"file": str(src), "title": "Kristall", "author": "A. Muster", "licence": "CC BY 4.0", "licence_url": "https://creativecommons.org/licenses/by/4.0", "page_url": "https://example.org/p"}
    m = slides.normal(model())
    r = slides.make(m, [pic] * 4, tmp_path / "d.pptx")
    assert check.run(tmp_path / "d.pptx", r, m) == []
    prs = Presentation(str(tmp_path / "d.pptx"))
    text = "\n".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    assert text.count("A. Muster, CC BY 4.0, beschnitten") >= 4      # cover, two dividers, closing, strips
    cells = [c.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_table for row in sh.table.rows for c in row.cells]
    assert sum("Kristall" in c for c in cells) == 1


def _content() -> dict:
    """Example of app.report_content schema 1.0, only the fields the slides read."""
    ref = [{"s": "S1", "p": 12}]
    hyp = [{"id": f"H{i}", "statement": s, "why": "Weil es zählt.", "driver_text": "Marge", "measure_text": "EBIT-Marge", "formula": "EBIT durch Umsatz", "threshold_text": "mindestens 12,7 %", "threshold": 0.127, "op": ">=", "refuted_text": "unter 12,7 % in zwei Jahren in Folge",
            "last_text": "13,5 %", "horizon": "2026 bis 2028", "origin": "Regel", "status": st, "status_text": tx, "numbers_for": "2025: 13,5 %", "numbers_against": "", "refs": ref,
            "evidence_for": [{"text": "We aim to grow by 4 % a year.", "kind": "quote", "refs": ref}] if i == 1 else [], "evidence_against": []}
           for i, (s, st, tx) in enumerate((("Die Marge hält.", "supported", "gestützt"), ("Der Umsatz wächst sehr lange weiter " * 8, "not_supported", "nicht gestützt"), ("Geld kommt an.", "not_testable", "nicht prüfbar")), 1)]
    cell = lambda t: {"value": 1.0, "text": t}  # noqa: E731
    sec = lambda k, t, *b: {"key": k, "title": t, "blocks": list(b)}  # noqa: E731
    table = lambda cols, rows: {"kind": "table", "title": "Gewinn und Verlust, in Mio. EUR", "columns": cols, "rows": rows, "refs": ref}  # noqa: E731
    return {"schema": "1.0", "base_year": 2025, "hypotheses": hyp, "gaps": ["Nicht gespeicherte Zahlen: Schulden."], "sources": [{"id": "S1", "key": "rep", "text": "Geschäftsbericht 2025", "url": "https://example.org/r.pdf"}],
            "chapters": [{"no": 1, "sections": []}, {"no": 2, "gaps": [], "sections": [sec("business", "Geschäft", {"kind": "quotes", "items": [{"text": "We sell 300 machines in 40 countries. " * 12, "kind": "quote", "claim": True, "refs": ref}]})]},
                         {"no": 3, "sections": [sec("margins", "Margen", table(["Kennzahl", "2024", "2025", "Schnitt davor"], [["EBIT-Marge", cell("12,1 %"), cell("13,5 %"), cell("11,9 %")], ["Gewinnmarge", cell("8,1 %"), cell("8,5 %"), cell("7,9 %")]]))]},
                         {"no": 4, "sections": [sec("pnl", "Plan", table(["Posten", "2025 (Ist)", "2026"], [["Umsatz", cell("1.250"), cell("1.301")], ["EBIT", cell("140"), cell("148")]]))]}, {"no": 5, "sections": []}],
            "plan": {"available": True, "kind": "integrated", "note": "Fortschreibung.", "rows": [{"year": 2026, "phase": "Planung", "revenue": 1301e6, "ocf": 1e8}], "checks": [{"key": "balance", "ok": True, "text": "Die Bilanz geht auf."}, {"key": "growth", "ok": False, "text": "Wachstum 4,1 % gegen 3,0 %."}]},
            "investment_case": {"thesis": "Von 3 Annahmen ist 1 gestützt.", "values": {"down": 8.0, "base": 10.0, "up": 12.0, "price": 16.0}, "for": [{"text": "Die Marge liegt bei 13,5 %.", "hypothesis": "H1"}], "against": [], "for_gap": 2, "against_gap": 3,
                                "must_be_true": ["Eine Marge von 23,6 %."], "change_view": ["H1: unter 12,7 %."], "gaps": ["Nicht gespeicherte Zahlen: Schulden."], "recommendation": None, "recommendation_note": "Keine Empfehlung."}}


def _texts(prs) -> list[str]:
    return [sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame] + [c.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_table for r in sh.table.rows for c in r.cells]


def test_the_five_parts_show_the_shared_content_and_nothing_else(tmp_path):
    m = slides.normal(model(content=_content(), peers=PEERS))
    r = slides.make(m, [], tmp_path / "c.pptx", long=True)
    assert check.run(tmp_path / "c.pptx", r, m) == []
    texts = _texts(Presentation(str(tmp_path / "c.pptx")))
    kicks = [t for t in texts if t.startswith("Teil ")]
    assert [k.split(":")[0] for k in kicks] == ["Teil eins", "Teil zwei", "Teil drei", "Teil vier", "Teil fünf"]
    joined = "\n".join(texts)
    for must in ("H1", "nicht prüfbar", "1.301", "Keine Empfehlung", "1 von 3 Annahmen bestehen", "„We sell 300 machines", "laut Unternehmen"):
        assert must in joined, must


def test_without_shared_content_the_parts_say_not_available(decks):
    joined = "\n".join(_texts(Presentation(str(decks["full"][0]))))
    assert joined.count("noch nicht verfügbar") >= 1 and "Unternehmensüberblick und Hypothesen" in joined


def _ratio(a: str, b: str) -> float:
    def lum(h: str) -> float:
        c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        c = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in c]
        return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + .05) / (y + .05)


@pytest.mark.parametrize("fg,bg", [("dk1", "lt1"), ("accent1", "lt1"), ("accent2", "lt1"), ("accent6", "lt1"), ("lt1", "dk2"), ("accent3", "dk2"), ("accent4", "dk2")])
def test_text_colours_have_enough_contrast(fg, bg):
    assert _ratio(T.COLORS[fg], T.COLORS[bg]) >= 4.5


NAMES = [("Kurz AG", "EUR"), ("Sehr Lange Versicherungs-Gesellschaft Aktiengesellschaft in München", "EUR"), ("TOYO MOTOR CORP/", "JPY"), ("Société Générale d'Énergie SA", "EUR"), ("Łódź Przemysł S.A.", "PLN"),
         ("X", "USD"), ("Ærø Shipping A/S", "DKK"), ("Schweizer Uhren AG", "CHF"), ("한국전자", "KRW"), ("Müller & Co. KGaA", "EUR"), ("Alpha Beta Gamma Delta Holdings plc", "GBP"), ("Nordic Pulp AB (publ)", "SEK"),
         ("Deep Sea Energy ASA", "NOK"), ("Banco del Sur", "BRL")]


def named(i: int) -> dict:
    n, c = NAMES[i]
    m = model(peers=PEERS, segments=SEGMENTS, currency=c)
    m["company"] = {**m["company"], "slug": f"c{i}", "name": n}
    if i % 4 == 3:
        m.update(price=None, price_issue="no_price", gap=None)
    return m


COMPANIES = [*CASES.values(), *[(lambda i=i: named(i)) for i in range(len(NAMES))]]


@pytest.mark.parametrize("n", range(20))
def test_theme_a_and_b_show_the_same_numbers_for_twenty_companies(n, tmp_path):
    from app.report_pptx.classic import slides as a
    from app.report_pptx.open_design import check as cb
    from app.report_pptx.open_design import deck as b
    assert len(COMPANIES) == 20
    m = a.normal(COMPANIES[n]())
    ra, rb = a.make(m, [], tmp_path / "a.pptx"), b.make(m, [], tmp_path / "b.pptx")
    assert cb.same_numbers(ra, rb) == []
    assert cb.run(tmp_path / "b.pptx", rb, m) == []


@pytest.mark.parametrize("fg,bg", [("dk1", "lt1"), ("accent1", "lt1"), ("accent6", "lt1"), ("dk2", "lt1"), ("lt1", "accent1"), ("lt1", "dk1"), ("accent3", "dk1"), ("dk1", "accent3")])
def test_theme_b_contrast(fg, bg):
    from app.report_pptx.open_design import template as B
    assert _ratio(B.COLORS[fg], B.COLORS[bg]) >= 4.5


def test_every_text_has_a_language_and_only_english_quotes_are_english(tmp_path):
    from lxml import etree
    c = _content()
    for x in [*c["hypotheses"][0]["evidence_for"], *c["chapters"][1]["sections"][0]["blocks"][0]["items"]]:
        x["lang"] = "en"
    m = slides.normal(model(content=c, peers=PEERS))
    slides.make(m, [], tmp_path / "l.pptx", long=True)
    z, a, english = zipfile.ZipFile(tmp_path / "l.pptx"), "{http://schemas.openxmlformats.org/drawingml/2006/main}", []
    for n in z.namelist():
        if not (n.startswith("ppt/") and n.endswith(".xml")):
            continue
        root = etree.fromstring(z.read(n))
        for e in root.iter(f"{a}rPr", f"{a}defRPr", f"{a}endParaRPr"):
            assert e.get("lang") in ("de-DE", "en-US"), n
            if e.get("lang") == "en-US":
                english.append(e.getparent().findtext(f"{a}t"))
        for p in root.iter(f"{a}p"):
            assert p.find(f"{a}endParaRPr") is not None, n
            assert all(r.find(f"{a}rPr") is not None for r in [*p.findall(f"{a}r"), *p.findall(f"{a}fld")]), n
        if n.startswith("ppt/charts/chart"):
            assert root.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}lang").get("val") == "de-DE"
    assert english and all(t.startswith("„We ") for t in english)
    assert b"de-DE" in z.read("ppt/presentation.xml") and b"de-DE" in z.read("docProps/core.xml")
    assert b"python-pptx" not in z.read("docProps/core.xml")


def test_every_picture_on_a_slide_is_in_the_picture_index(tmp_path):
    src = tmp_path / "p.jpg"
    Image.effect_noise((900, 1300), 60).convert("RGB").save(src)
    pics = [{"file": str(src), "title": f"Kristall {q}", "author": "A. Muster", "licence": "CC BY 4.0", "licence_url": "", "page_url": "https://example.org/p"} for q in "AB"]
    slides.make(slides.normal(model(content=_content(), peers=PEERS)), pics, tmp_path / "p.pptx")
    prs = Presentation(str(tmp_path / "p.pptx"))
    want = {n for n, s in enumerate(prs.slides, 1) for sh in s.shapes if sh.element.tag.endswith("}pic")}
    rows = [[c.text_frame.text for c in r.cells] for s in prs.slides for sh in s.shapes if sh.has_table for r in sh.table.rows]
    listed = {int(x) for r in rows if "Kristall" in r[1] for x in r[0].split(", ")}
    assert listed == want


@pytest.mark.parametrize("kind", list(CASES))
def test_the_standard_deck_has_at_most_twenty_slides(decks, kind):
    assert decks[kind][1]["slides"] <= 20


def test_the_standard_deck_with_shared_content_is_short_and_has_the_scorecard(tmp_path):
    m = slides.normal(model(content=_content(), peers=PEERS, segments=SEGMENTS))
    r = slides.make(m, [], tmp_path / "s.pptx")
    assert r["slides"] <= 20 and check.run(tmp_path / "s.pptx", r, m) == []
    joined = "\n".join(_texts(Presentation(str(tmp_path / "s.pptx"))))
    for must in ("H1", "Was aus den Hypothesen wurde", "Investment Case", "Das fehlt", "Qualitative Analyse"):
        assert must in joined, must


# ---------- the calm standard deck, German and English ----------

GERMAN = __import__("re").compile(r"\b(der|die|das|und|oder|nicht|mit|von|für|bei|auf|eine?|ist|sind|wird|Umsatz|Quellen?|Seite|Kurs|Wert|Marge|Gewinn|Eigenkapital|Folie|Bild|beschnitten|Januar|Februar|März|Mai|Juni|Juli|Oktober|Dezember|Mrd|Mio|eigene)\b")


def _every_text(path) -> list[tuple[str, str]]:
    from lxml import etree
    z, a, out = zipfile.ZipFile(path), "{http://schemas.openxmlformats.org/drawingml/2006/main}", []
    for n in z.namelist():
        if n.startswith("ppt/") and n.endswith(".xml") and "slideMaster" not in n and "notesMaster" not in n:
            root = etree.fromstring(z.read(n))
            out += [(n, t.text) for t in root.iter(f"{a}t") if t.text]
            out += [(n, e.get("descr") or "") for e in root.iter() if e.get("descr")]
            out += [(n, t.text) for t in root.iter("{http://schemas.openxmlformats.org/drawingml/2006/chart}v") if t.text]
    return out


def test_the_catalogue_has_both_languages_with_the_same_fields():
    import string

    from app.report_pptx.texts import TEXT
    for k, v in TEXT.items():
        fields = [{f for _, f, _, _ in string.Formatter().parse(v[lang]) if f} for lang in ("de", "en")]
        assert set(v) == {"de", "en"} and fields[0] == fields[1] and all(v.values()), k


def _calm_case(n: int) -> dict:
    m = COMPANIES[n]()
    if n % 2 == 0:
        m["content"] = _content()
        for h, (q, op, x) in zip(m["content"]["hypotheses"], (("ebit_margin", ">=", .127), ("growth", ">=", -.02), ("cash_conversion", ">=", 1.0))):
            h.update(measure=q, op=op, threshold=x, last=.135)
        m["content"]["plan"]["rows"][0].update(growth=.04, ebit=148e6)
    return m


@pytest.mark.parametrize("n", range(20))
def test_calm_deck_is_clean_and_the_same_in_both_languages(n, tmp_path):
    from app.report_pptx import calm
    m, res = slides.normal(_calm_case(n)), {}
    for lang in ("de", "en"):
        p = tmp_path / f"{lang}.pptx"
        res[lang] = calm.make(m, [], p, lang)
        assert check.run(p, res[lang], m) == []
        assert calm.make(m, [], tmp_path / "again.pptx", lang) and p.read_bytes() == (tmp_path / "again.pptx").read_bytes()
    a, b = ([(x["slide"], x["value"], x["path"]) for x in res[q]["ledger"]] for q in ("de", "en"))
    assert a == b and res["de"]["slides"] == res["en"]["slides"] <= 20
    names = [m["company"]["name"], calm.Calm(m, []).name, "Müller & Söhne", "Geschäftsbericht 2025"]
    for part, t in _every_text(tmp_path / "en.pptx"):
        for x in names:
            t = t.replace(x, " ")
        assert not GERMAN.search(t), (part, t)


def test_english_deck_is_marked_english_and_quotes_keep_their_language(tmp_path):
    from lxml import etree

    from app.report_pptx import calm
    m = slides.normal(_calm_case(0))
    q = m["content"]["chapters"][1]["sections"][0]["blocks"][0]["items"][0]
    q.update(text="We sell machines in many countries every year.", lang="en")
    m["content"]["sources"][0]["key"] = next(iter(m["filings"]))
    for lang, want in (("de", {"de-DE", "en-US"}), ("en", {"en-GB", "en-US"})):
        calm.make(m, [], tmp_path / "q.pptx", lang)
        z, a = zipfile.ZipFile(tmp_path / "q.pptx"), "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        seen = {e.get("lang") for n in z.namelist() if n.startswith("ppt/") and n.endswith(".xml") for e in etree.fromstring(z.read(n)).iter(f"{a}rPr", f"{a}defRPr", f"{a}endParaRPr")}
        assert seen == want


def test_a_clash_of_plan_and_guidance_is_on_the_plan_slide(tmp_path):
    from app.report_pptx import calm
    m = slides.normal(_calm_case(0))
    m["content"]["hypotheses"][0]["evidence_for"] = [{"text": "For 2026 we expect comparable revenue growth between 7.0% and 8.0%.", "lang": "en", "kind": "quote", "refs": []}]
    calm.make(m, [], tmp_path / "g.pptx", "de")
    assert any("Achtung" in t and "7,0" in t and "8,0" in t for t in _texts(Presentation(str(tmp_path / "g.pptx"))))


def test_chart_labels_do_not_depend_on_the_pc(tmp_path):
    from lxml import etree

    from app.report_pptx import calm
    m, c, a = slides.normal(_calm_case(0)), "{http://schemas.openxmlformats.org/drawingml/2006/chart}", "{http://schemas.openxmlformats.org/drawingml/2006/main}"
    for lang, bad in (("de", r"\d\.\d{1,2}(?!\d)"), ("en", r"\d,\d{1,2}(?!\d)")):
        calm.make(m, [], tmp_path / "l.pptx", lang)
        z, n = zipfile.ZipFile(tmp_path / "l.pptx"), 0
        for part in z.namelist():
            if part.startswith("ppt/charts/chart"):
                root = etree.fromstring(z.read(part))
                labels = [t.text for t in root.iter(f"{a}t")]
                assert len(labels) == len(list(root.iter(f"{c}val"))[0].findall(f".//{c}pt"))
                assert not any(__import__("re").search(bad, x) for x in labels), labels
                n += 1
        assert n >= 4


@pytest.mark.parametrize("n", range(20))
def test_standard_deck_is_in_the_band_and_the_same_in_both_languages(n, tmp_path):
    from app.report_pptx import standard
    m, res = slides.normal(_calm_case(n)), {}
    for lang in ("de", "en"):
        p = tmp_path / f"{lang}.pptx"
        res[lang] = standard.make(m, [], p, lang)
        assert check.run(p, res[lang], m) == []
    a, b = ([(x["slide"], x["value"], x["path"]) for x in res[q]["ledger"]] for q in ("de", "en"))
    assert a == b and res["de"]["slides"] == res["en"]["slides"] <= 20
    for part, t in _every_text(tmp_path / "en.pptx"):
        for x in (m["company"]["name"], "Müller & Söhne", "Geschäftsbericht 2025"):
            t = t.replace(x, " ")
        assert not GERMAN.search(t), (part, t)


def test_standard_deck_labels_are_text_of_the_deck_language(tmp_path):
    import re

    from lxml import etree

    from app.report_pptx import standard
    m = slides.normal(_calm_case(0))
    for lang, bad in (("de", r"\d\.\d{1,2}(?!\d)"), ("en", r"\d,\d{1,2}(?!\d)")):
        standard.make(m, [], tmp_path / "l.pptx", lang)
        z, a = zipfile.ZipFile(tmp_path / "l.pptx"), "{http://schemas.openxmlformats.org/drawingml/2006/main}"
        labels = [t.text for n in z.namelist() if n.startswith("ppt/charts/chart") for t in etree.fromstring(z.read(n)).iter(f"{a}t")]
        assert len(labels) > 20 and not any(re.search(bad, x) for x in labels), labels


# ---------- the last four quarters as the newest period ----------

def _ltm_model() -> dict:
    from app.report_pdf.planning import Period
    m = _calm_case(0)
    old, now = m["base"], Period(m["base"] + 1, "LTM 07/2026")
    m["fy_base"], m["base"], m["basis"], m["period_end"], m["growth_now"] = old, now, "ttm", "2026-07-31", 0.123
    m["years"] = [*m["years"], now]
    for d in m["v"].values():
        if old in d:
            d[now] = d[old] * 1.1
    m["checks"] = [{"key": "plan_step", "level": "warn", "text": "x"}]
    return m


@pytest.mark.parametrize("lang,words,short", [("de", "letzten 4 Quartalen bis Juli 2026", "bis 07/2026"), ("en", "last 4 quarters to July 2026", "to 07/2026")])
def test_four_quarters_are_named_and_grow_as_the_calculation_says(tmp_path, lang, words, short):
    from app.report_pptx import standard
    m = slides.normal(_ltm_model())
    assert m["labels"]["2026"] == "LTM 07/2026" and slides.normal(m)["labels"] == m["labels"]
    r = standard.make(m, [], tmp_path / "q.pptx", lang)
    assert check.run(tmp_path / "q.pptx", r, m) == []
    prs = Presentation(str(tmp_path / "q.pptx"))
    joined = "\n".join(_texts(prs))
    assert words in joined and "LTM" not in joined and ("12,3" if lang == "de" else "12.3%") in joined
    cats = [str(c) for s in prs.slides for sh in s.shapes if sh.has_chart for c in sh.chart.plots[0].categories]
    assert short in cats and not any(c.startswith("LTM") for c in cats)
    assert any(("Prüfung:" if lang == "de" else "Check:") in n for s in prs.slides for n in [s.notes_slide.notes_text_frame.text])


def test_a_wide_crop_uses_the_stored_original(tmp_path):
    Image.effect_noise((1900, 2400), 60).convert("RGB").save(tmp_path / "i-1.jpg")
    Image.effect_noise((1240, 1754), 60).convert("RGB").save(tmp_path / "i-1.a4.jpg")
    assert pictures.crop(tmp_path / "i-1.a4.jpg")[1][0] == 1900


def test_report_names_four_quarters_and_long_axis_labels_do_not_touch():
    import re

    from app.report_pdf import charts
    from app.report_pdf.html import period_words
    t = period_words("<th>LTM 07/2026</th><p>Umsatz LTM 07/2026, Plan bis LTM 07/2031. Letztes Zeitraum</p>", "LTM 07/2026")
    assert "LTM" not in t and "letzte 4 Quartale bis Juli 2026" in t and "<th>bis 07/2026</th>" in t and "Letzter Zeitraum" in t
    svg = charts.bars([(f"LTM 07/{2026 + i}", 1e5 + i) for i in range(14)], "x")
    widths = [len(x.group(2)) * float(x.group(1)) * .56 for x in re.finditer(r'font-size="([\d.]+)"[^>]*>(\d\d/\d{4})<', svg)]
    assert len(widths) == 14 and max(widths) <= (640 - 12) / 14


# ---------- the same ratios as the app ----------

def _now_case() -> dict:
    from datetime import date

    from app import current
    m = _ltm_model()
    b, price = m["base"], m["price"]["close"]
    c = current.Current("x", m["currency"], fy=m["fy_base"], basis="ttm", period_end=date(2026, 7, 31), shares=m["shares"])
    c.values = {k: m["v"][k][b] for k in ("net_income_parent", "equity_parent") if b in m["v"].get(k, {})}
    c.values["eps_diluted"] = c.values["net_income_parent"] / m["shares"] * .97      # diluted: less than profit divided by the share count
    c.on = {k: ("ttm", c.period_end) for k in c.values}
    m["now"] = {k: {"value": x["value"], "basis": x["basis"], "end": "2026-07-31"} for k, x in current.ratios(c, price).items()}
    m["now"]["eps"] = {"value": c.values["eps_diluted"], "basis": "ttm", "end": "2026-07-31"}
    return m


@pytest.mark.parametrize("lang", ["de", "en"])
def test_deck_shows_the_ratios_as_the_app_does(tmp_path, lang):
    """Every ratio the deck shows comes from app.current, not from a second calculation."""
    from app.report_pdf.findings import findings
    from app.report_pptx import standard
    from app.report_pptx.texts import Fmt
    m = slides.normal(_now_case())
    r = standard.make(m, [], tmp_path / "n.pptx", lang)
    assert check.run(tmp_path / "n.pptx", r, m) == []
    f, words = Fmt(lang, m["currency"]), "\n".join(_texts(Presentation(str(tmp_path / "n.pptx")))).replace("\xa0", " ")
    shown = {x["path"]: x["value"] for x in r["ledger"] if str(x.get("path", "")).startswith("now.")}
    assert {"now.eps.value", "now.market_cap.value"} <= set(shown)
    for path, v in shown.items():
        assert v == m["now"][path.split(".")[1]]["value"]
    assert f.per(m["now"]["eps"]["value"]).replace("\xa0", " ") in words
    old = f.per(m["v"]["net_income_parent"][str(m["base"])] / m["shares"])
    assert old == f.per(m["now"]["eps"]["value"]) or old not in words
    for x in findings(m):
        if x["key"] == "pe":
            assert x["value"] == m["now"]["pe"]["value"]


def test_growth_sentences_say_rose_or_fell():
    from app.report_pptx.texts import TEXT
    assert not any("änderte sich" in v["de"] or "changed by" in v["en"] for v in TEXT.values())
    for side in ("plus", "minus"):
        assert "fiel um {a}" in TEXT[f"f_growth_{side}_du"]["de"] and "stieg um {a}" in TEXT[f"f_growth_{side}_uu"]["de"]


@pytest.mark.parametrize("name,want", [("MICRON TECHNOLOGY INC", "Micron Technology"), ("ASML HOLDING NV", "ASML Holding"), ("APPLIED MATERIALS INC /DE", "Applied Materials"), ("LAM RESEARCH CORP", "Lam Research"),
                                       ("SAP SE", "SAP"), ("KLA CORP", "KLA"), ("NXP Semiconductors N.V.", "NXP Semiconductors"), ("NVIDIA CORP", "Nvidia"), ("Boston Scientific", "Boston Scientific"), ("BMW AG", "BMW"), ("ALASKA AIR GROUP, INC.", "Alaska Air Group"), ("DEERE & CO", "Deere"), ("ACUITY INC. (DE)", "Acuity"), ("DICK'S SPORTING GOODS, INC.", "Dick's Sporting Goods")])
def test_company_names_are_written_normally(name, want):
    assert slides.brief(name) == want


def test_only_concrete_sentences_are_quoted():
    from app.report_pptx import standard as s
    weak = ["The market for our products is intensely competitive and is characterized by rapid technological change and evolving industry standards.",
            "We sell our products internationally, and we also have operations and conduct business internationally.", "We are also exposed to risks resulting from fluctuations in interest rates."]
    good = ["For fiscal year 2026, sales to one direct customer represented 22% of total revenue.", "Services generate the majority of recurring revenues for our markets."]
    ok = lambda x: bool(not s.FILLER.search(x) and s.CONCRETE.search(x) and s.SUBJECT.search(x))  # noqa: E731
    assert not any(map(ok, weak)) and all(map(ok, good))


def test_two_sentences_about_one_topic_have_one_label(tmp_path, monkeypatch):
    from app.report_pptx import standard
    m = slides.normal(_ltm_model())
    key = next(iter(m["filings"]))
    qs = [("customers", {"refs": [{"s": "S1"}], "lang": "en"}, f"Sales to customer number {n} represented {n}0% of total revenue in the fiscal year, all of it in the largest segment of the group and paid on time.") for n in (1, 2)]
    monkeypatch.setattr(standard, "quotes", lambda d: qs)
    monkeypatch.setattr(standard, "content", lambda q: {**q["content"], "sources": [{"id": "S1", "key": key}]})
    standard.make(m, [], tmp_path / "l.pptx", "de")
    all_words = _texts(Presentation(str(tmp_path / "l.pptx")))
    assert sum("Was über die Kunden im Bericht steht" in x for x in all_words) == 1 and sum("represented" in x for x in all_words) == 2


def test_soft_and_grainy_pictures_come_last(tmp_path):
    import json

    from PIL import ImageDraw, ImageFilter

    from app.report_pdf import pictures as pool
    im = Image.new("RGB", (1240, 1754), "navy")
    dr = ImageDraw.Draw(im)
    for i in range(0, 1754, 40):
        dr.line((0, i, 1240, (i * 7) % 1754), fill=(250, i % 255, 120), width=6)
    im.save(tmp_path / "a.jpg")
    im.filter(ImageFilter.GaussianBlur(9)).save(tmp_path / "b.jpg")
    assert pool.sharpness(str(tmp_path / "a.jpg")) >= pool.SHARP > pool.sharpness(str(tmp_path / "b.jpg"))
    row = {"author": "x", "licence": "CC0", "licence_url": "", "page_url": "", "width": 1, "height": 1}
    (tmp_path / "motif-crystal.json").write_text(json.dumps([{**row, "title": "soft", "path": "b.jpg"}, {**row, "title": "sharp", "path": "a.jpg"}]))
    for slug in ("a", "b", "c", "d"):
        assert [p["title"] for p in pool.choose({"slug": slug, "oics_code": "HC"}, 2, tmp_path, art=False)] == ["sharp", "soft"]


@pytest.mark.parametrize("confirmed", [False, True])
def test_ai_summary_and_recommendation_are_in_the_deck_and_a_draft_is_named(confirmed, tmp_path):
    from app.report_pptx import standard
    m = slides.normal(_calm_case(0))
    said = ["Der Konzern wächst vor allem mit Beratung für Versicherer und Banken in Deutschland, Österreich und der Schweiz.",
            "Die Marge ist seit drei Jahren gesunken, weil Personalkosten schneller stiegen als die Tagessätze.",
            "Das Management nennt für das laufende Jahr ein Wachstum im mittleren einstelligen Bereich und eine leicht höhere Marge.",
            "Größtes Risiko ist die Abhängigkeit von wenigen großen Kunden aus der Versicherungsbranche.",
            "Neue Regeln zur Cybersicherheit im Finanzsektor schaffen zusätzliche Nachfrage nach Beratung."]
    m["qual"] = {**(m.get("qual") or {}), "ai": {"summary": {"sentences": [{"text": x, "ids": [f"e{i}"]} for i, x in enumerate(said)]}}}
    m["narrative"] = {"sections": {}, "citations": {}, "recommendation": {"rating": "Halten", "rationale": "Bewertung und Kurs liegen nahe beieinander.", "horizon_months": 12, "confirmed": confirmed}}
    p = tmp_path / "ai.pptx"
    r = standard.make(m, [], p, "de")
    assert check.run(p, r, m) == [] and r["slides"] <= 20
    joined = "\n".join(_texts(Presentation(str(p))))
    assert "Halten" in joined and said[1] in joined
    assert ("Noch nicht bestätigt" in joined) is (not confirmed) and ("KI-Entwurf" in joined) is (not confirmed)


def test_english_numbers_stay_english_when_the_worker_sets_the_language():
    """The worker builds both files inside language("en"); the deck turned German numbers into English ones itself and so turned the
    already English ones back ("EUR 1,5bn")."""
    from app.report_pdf.lang import language
    from app.report_pptx.texts import Fmt
    for ctx in ("de", "en"):
        with language(ctx):
            f = Fmt("en", "EUR")
            assert (f.money(1.5e9), f.pct(0.13), f.per(23.45)) == ("EUR 1.5bn", "13.0%", "EUR 23.45")
            g = Fmt("de", "EUR")
            assert (g.money(1.5e9), g.pct(0.13), g.per(23.45)) == ("1,5 Mrd. EUR", "13,0 %", "23,45 EUR")
