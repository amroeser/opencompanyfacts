"""Words for the codes in N-PORT (EC, USGSE, FWD, KR ...), read from the SEC: the stylesheets of the Form N-PORT XML technical
specification turn every code into the text the SEC shows on its own pages. Nothing is translated or kept by hand here.

    python -m app.funds.labels         # refresh fund_code_labels

labels(conn) -> {category: {code: label}}; label(d, category, code) falls back to the code itself."""
from __future__ import annotations

import io
import re
import sys
import zipfile

from app.i18n import tl

SPEC_PAGE = "https://www.sec.gov/info/edgar/specifications/form-n-port-xml-tech-specs.htm"
ASSET, ISSUER, DERIV, COUNTRY = "ASSET_CATEGORY_TYPE", "ISSUER_CATEGORY_TYPE", "DERIV_INST_CATEGORY_TYPE", "COUNTRY"
_WHEN = re.compile(r"""<xsl:when\s+test="\$(?:abbr|stateCode)\s*=\s*'([^']+)'">\s*(.*?)\s*</xsl:when>""", re.S)
_CATEGORY = re.compile(r"""<xsl:when\s+test="\$category\s*=\s*'([A-Z_]+)'">(.*?)</xsl:choose>""", re.S)
_SMALL = {"of", "the", "and", "or", "da", "de", "du", "des", "la", "le", "for"}


def parse_codes(xsl: str) -> dict[str, dict[str, str]]:
    """Abbr_Codes.xsl: {category: {code: label}}. Pure."""
    out: dict[str, dict[str, str]] = {}
    for cat, body in _CATEGORY.findall(xsl):
        d = {code: re.sub(r"\s+", " ", text).strip() for code, text in _WHEN.findall(body)}
        if d:
            out[cat] = d
    return out


_TYPE = re.compile(r"""<xs:simpleType\s+name="([A-Z_]+)">(.*?)</xs:simpleType>""", re.S)
_ENUM = re.compile(r"""<xs:enumeration\s+value="([^"]+)"\s*/>\s*<!--\s*(.*?)\s*-->""")


def parse_schema(xsd: str) -> dict[str, dict[str, str]]:
    """The schema's enumerations with the comment beside each value: {type: {code: label}}. Fills what the stylesheet lacks. Pure."""
    out: dict[str, dict[str, str]] = {}
    for name, body in _TYPE.findall(xsd):
        d = {code: re.sub(r"\s+", " ", text).strip() for code, text in _ENUM.findall(body) if text.strip()}
        if d:
            out[name] = d
    return out


def title(s: str) -> str:
    """UNITED STATES OF AMERICA -> United States of America; KOREA (THE REPUBLIC OF) -> Korea (the Republic of). Pure."""
    words = re.split(r"(\s+|[(),])", s.lower())
    out, first = [], True
    for w in words:
        if w.strip() and w not in "(),":
            out.append(w if (w in _SMALL and not first) else w[:1].upper() + w[1:])
            first = False
        else:
            out.append(w)
    return re.sub(r"\b(U\.s\.|Usa)\b", lambda m: m.group(1).upper(), "".join(out))


def parse_countries(xsl: str) -> dict[str, str]:
    """iso_State_Codes.xsl: {ISO country code: name}; the US states and Canadian provinces (with a hyphen) are left out. Pure."""
    return {code: title(re.sub(r"\s+", " ", text).strip()) for code, text in _WHEN.findall(xsl) if "-" not in code}


def short(label: str) -> str:
    """Without the examples in brackets: 'Short-term investment vehicle (e.g., money market fund, ...)' -> 'Short-term investment vehicle'. Pure."""
    return re.sub(r"\s*\((?:e\.g\.|i\.e\.)[^)]*\)", "", label).strip()


def refresh() -> dict:
    from app.db import connect
    from app.ingest_edgar import sec_get
    page = sec_get(SPEC_PAGE).text
    links = sorted(set(re.findall(r'href="([^"]*form-n-port-xml-tech-specs[^"]*\.zip)"', page)))
    if not links:
        raise RuntimeError("no technical specification linked on the SEC page")
    url = links[-1] if links[-1].startswith("http") else "https://www.sec.gov" + links[-1]
    outer = zipfile.ZipFile(io.BytesIO(sec_get(url).content))
    inner_name = next(n for n in outer.namelist() if "Stylesheet" in n and n.endswith(".zip"))
    inner = zipfile.ZipFile(io.BytesIO(outer.read(inner_name)))
    codes = parse_codes(inner.read("Abbr_Codes.xsl").decode("utf-8", "replace"))
    schema_zip = next((n for n in outer.namelist() if "schema" in n.lower() and n.endswith(".zip")), None)
    if schema_zip:
        sz = zipfile.ZipFile(io.BytesIO(outer.read(schema_zip)))
        for n in sz.namelist():
            if n.endswith(".xsd"):
                for cat, d in parse_schema(sz.read(n).decode("utf-8", "replace")).items():
                    codes[cat] = {**d, **codes.get(cat, {})}         # the stylesheet's words win, the schema fills gaps
    codes[COUNTRY] = parse_countries(inner.read("iso_State_Codes.xsl").decode("utf-8", "replace"))
    rows = [(cat, code, short(lab)) for cat, d in codes.items() for code, lab in d.items()]
    with connect() as conn, conn.cursor() as cur:
        cur.executemany("""insert into fund_code_labels (category, code, label) values (%s, %s, %s)
                           on conflict (category, code) do update set label = excluded.label""", rows)
        conn.commit()
    return {"spec": url.rsplit("/", 1)[-1], "labels": len(rows), "categories": {k: len(v) for k, v in codes.items()}}


def readable(d: dict[str, str]) -> dict[str, str]:
    """The SEC's words as a reader expects them. Where several labels of a list share a prefix before a hyphen, that prefix is
    the group ('Equity-common', 'Equity-preferred' -> 'Equity: common'); a lone hyphenated word ('Short-term') stays. First
    letter in capitals. Pure."""
    def head(lab: str) -> str | None:
        m = re.match(r"^([^\s-]+)-(\S.*)$", lab)
        return m.group(1) if m else None
    shared = {h for h in (head(v) for v in d.values()) if h and sum(1 for v in d.values() if head(v) == h) >= 2}
    out = {}
    for k, v in d.items():
        h = head(v)
        if h in shared:
            v = f"{h}: {v[len(h) + 1:]}"
        out[k] = v[:1].upper() + v[1:]
    return out


def labels(conn) -> dict[str, dict[str, str]]:
    """{category: {code: words}}; countries by the common name the rest of the app uses ('United Kingdom', not the ISO
    'United Kingdom of Great Britain and Northern Ireland'), the SEC's ISO name where the app has none."""
    out: dict[str, dict[str, str]] = {}
    for r in conn.execute("select category, code, label from fund_code_labels").fetchall():
        out.setdefault(r["category"], {})[r["code"]] = r["label"]
    out = {cat: (d if cat == COUNTRY else readable(d)) for cat, d in out.items()}
    for r in conn.execute("select alpha_2, name from countries where name is not null").fetchall():
        out.setdefault(COUNTRY, {})[r["alpha_2"]] = r["name"]
    return out


def label(d: dict, category: str, code: str | None, local: bool = False) -> str:
    """local: our own two words ('Other', 'Not stated') in the request's language (the SEC's words stay as the SEC writes them)."""
    if not code:
        return "?"
    if code in ("other", "OTHER"):
        return tl("Other", "Sonstige") if local else "Other"
    if code in ("?", "N/A", "XX"):
        return tl("Not stated", "Keine Angabe") if local else "Not stated"
    return (d.get(category) or {}).get(code) or code


if __name__ == "__main__":
    print(refresh())
    sys.exit(0)
