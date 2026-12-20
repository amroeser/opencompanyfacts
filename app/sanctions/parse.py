"""Parsers of the official list files into one record shape (pure; tested with small sample files).

A record: {"source_id", "entity_type" (entity | individual | vessel | aircraft | unknown), "name", "aliases",
"countries" (ISO alpha-2), "programs", "identifiers" ([{"scheme", "value", "country", "label"}]), "listed_on" (date),
"remarks", "source_url"}. Identifier schemes come from normalize.scheme_of; LEIs written in remarks are added.

XML is read with xml.etree.ElementTree.iterparse (no external entities, expat's expansion limits) and each finished record
is cleared, so memory stays small for the 20-30 MB files.
"""
from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import date

from app.sanctions.normalize import Countries, find_leis, is_latin, scheme_of

NOTE_MAX = 600


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(el) -> str:
    return re.sub(r"\s+", " ", (el.text or "") if el is not None else "").strip()


def _children(el, name: str):
    return [c for c in el.iter() if _local(c.tag) == name]


def _first(el, name: str) -> str:
    for c in el.iter():
        if _local(c.tag) == name:
            return _text(c)
    return ""


def _uniq(values) -> list[str]:
    out, seen = [], set()
    for v in values:
        v = re.sub(r"\s+", " ", v or "").strip()
        if v and v.casefold() not in seen:
            seen.add(v.casefold())
            out.append(v)
    return out


def _date(value: str | None) -> date | None:
    v = (value or "").strip()
    for rx, order in ((r"(\d{4})-(\d{2})-(\d{2})", "ymd"), (r"(\d{2})/(\d{2})/(\d{4})", "dmy")):
        m = re.match(rx, v)
        if m:
            try:
                y, mo, d = (int(m[1]), int(m[2]), int(m[3])) if order == "ymd" else (int(m[3]), int(m[2]), int(m[1]))
                return date(y, mo, d)
            except ValueError:
                return None
    return None


def _ident(label: str, value: str, country: str | None) -> dict | None:
    scheme = scheme_of(label)
    value = (value or "").strip()
    if not scheme or not value:
        return None
    return {"scheme": scheme, "value": value[:120], "country": country, "label": (label or "").strip()[:80]}


def _with_leis(idents: list[dict], *texts: str) -> list[dict]:
    have = {i["value"].upper() for i in idents if i["scheme"] == "lei"}
    for t in texts:
        for lei in find_leis(t):
            if lei not in have:
                have.add(lei)
                idents.append({"scheme": "lei", "value": lei, "country": None, "label": "LEI in remarks"})
    return idents


def _record(source_id, entity_type, name, aliases, countries, programs, identifiers, listed_on, remarks, url) -> dict | None:
    names = _uniq([name, *aliases])
    if not source_id or not names:
        return None
    primary = next((n for n in names if is_latin(n)), names[0])
    return {"source_id": str(source_id)[:80], "entity_type": entity_type, "name": primary[:500],
            "aliases": [n[:500] for n in names if n != primary][:60], "countries": sorted(set(countries)),
            "programs": _uniq(programs)[:30], "identifiers": identifiers[:60], "listed_on": listed_on,
            "remarks": (remarks or "")[:NOTE_MAX] or None, "source_url": url}


# ───────────────────────── OFAC (SDN.XML, CONSOLIDATED.XML) ─────────────────────────

OFAC_TYPES = {"entity": "entity", "individual": "individual", "vessel": "vessel", "aircraft": "aircraft"}


def parse_ofac(data: bytes, countries: Countries) -> Iterator[dict]:
    """US Treasury OFAC list in the classic XML format (sdnList/sdnEntry); both the SDN and the non-SDN consolidated file."""
    for _ev, el in ET.iterparse(io.BytesIO(data)):
        if _local(el.tag) != "sdnEntry":
            continue
        uid = _first(el, "uid")
        etype = OFAC_TYPES.get(_first(el, "sdnType").lower(), "unknown")
        top = {_local(c.tag): _text(c) for c in el}
        name = " ".join(x for x in (top.get("firstName"), top.get("lastName")) if x)
        aliases = []
        for aka in _children(el, "aka"):
            parts = {_local(c.tag): _text(c) for c in aka}
            aliases.append(" ".join(x for x in (parts.get("firstName"), parts.get("lastName")) if x))
        cc = [_text(c) for c in el.iter() if _local(c.tag) == "country"]
        idents = []
        for i in _children(el, "id"):
            parts = {_local(c.tag): _text(c) for c in i}
            x = _ident(parts.get("idType", ""), parts.get("idNumber", ""), countries.code(parts.get("idCountry")))
            if x:
                idents.append(x)
        programs = [_text(p) for p in _children(el, "program")]
        remarks = top.get("remarks", "")
        rec = _record(uid, etype, name, aliases, countries.codes_of(cc), programs, _with_leis(idents, remarks), None, remarks,
                      f"https://sanctionssearch.ofac.treas.gov/Details.aspx?id={uid}" if uid.isdigit() else None)
        el.clear()
        if rec:
            yield rec


# ───────────────────────── US Consolidated Screening List (CSV) ─────────────────────────

def csl_list_code(source: str) -> str:
    """'Entity List (EL) - Bureau of Industry and Security' -> 'EL'."""
    m = re.search(r"\(([A-Za-z-]{2,12})\)", source or "")
    return m[1].upper() if m else (source or "CSL")[:20]


def parse_csl(data: bytes, countries: Countries, today: date | None = None) -> Iterator[dict]:
    """International Trade Administration CSL. Rows of the Treasury lists are left out (OFAC is read from Treasury
    itself); rows whose end date has passed (expired denial orders) are left out."""
    today = today or date.today()
    text = data.decode("utf-8-sig", errors="replace")
    for row in csv.DictReader(io.StringIO(text)):
        source = row.get("source") or ""
        if "treasury" in source.lower():
            continue
        end = _date(row.get("end_date"))
        if end and end < today:
            continue
        code = csl_list_code(source)
        cc = [a.rsplit(",", 1)[-1].strip() for a in (row.get("addresses") or "").split(";") if a.strip()]
        cc += [c.strip() for c in (row.get("nationalities") or "").split(";") + (row.get("citizenships") or "").split(";")]
        idents = []
        for part in (row.get("ids") or "").split(";"):
            bits = [b.strip() for b in part.split(",")]
            if len(bits) >= 2:
                x = _ident(bits[0], bits[1], countries.code(bits[2]) if len(bits) > 2 else None)
                if x:
                    idents.append(x)
        etype = {"entity": "entity", "individual": "individual", "vessel": "vessel"}.get((row.get("type") or "").lower(), "unknown")
        remarks = " ".join(x for x in (row.get("remarks"), row.get("federal_register_notice"), row.get("license_policy")) if x)
        programs = [code] + [p for p in (row.get("programs") or "").split(";")]
        url = row.get("source_list_url") if (row.get("source_list_url") or "").startswith("https://") else None
        rec = _record(row.get("_id") or row.get("entity_number"), etype, row.get("name"),
                      (row.get("alt_names") or "").split(";"), countries.codes_of(cc), programs, _with_leis(idents, remarks),
                      _date(row.get("start_date")), remarks, url)
        if rec:
            rec["source_id"] = f"{code}:{rec['source_id']}"[:80]
            yield rec


# ───────────────────────── EU Financial Sanctions File (XML 1.1) ─────────────────────────

def parse_eu(data: bytes, countries: Countries) -> Iterator[dict]:
    for _ev, el in ET.iterparse(io.BytesIO(data)):
        if _local(el.tag) != "sanctionEntity":
            continue
        a = el.attrib
        st = next((c for c in el if _local(c.tag) == "subjectType"), None)
        code = (st.get("code") if st is not None else "") or ""
        etype = {"person": "individual", "enterprise": "entity"}.get(code, "unknown")
        aliases = [(n.get("wholeName") or "", n.get("nameLanguage") or "", n.get("strong") == "true")
                   for n in el if _local(n.tag) == "nameAlias"]
        names = sorted(aliases, key=lambda x: (not x[2], x[1] not in ("", "EN")))
        cc = [c.get("countryIso2Code") for c in el if _local(c.tag) in ("address", "citizenship")]
        cc = [c for c in cc if c and c not in ("00", "XX")]
        idents = []
        for i in el:
            if _local(i.tag) != "identification":
                continue
            ctry = i.get("countryIso2Code") if i.get("countryIso2Code") not in (None, "", "00", "XX") else None
            label = {"regnumber": "registration number", "taxid": "tax id", "fiscalcode": "fiscal code", "euvat": "vat",
                     "swiftbic": "swift", "imo": "imo", "passport": "passport", "id": "id"}.get(i.get("identificationTypeCode") or "",
                                                                                         i.get("identificationTypeDescription") or "")
            x = _ident(label, i.get("number") or "", ctry)
            if x:
                idents.append(x)
        programs = [r.get("programme") for r in el if _local(r.tag) == "regulation" and r.get("programme")]
        remark = next((_text(r) for r in el if _local(r.tag) == "remark"), "")
        dates = sorted(r.get("publicationDate") for r in el if _local(r.tag) == "regulation" and r.get("publicationDate"))
        listed = _date(a.get("designationDate")) or (_date(dates[0]) if dates else None)
        ident_ref = a.get("euReferenceNumber") or ""
        rec = _record(a.get("logicalId"), etype, names[0][0] if names else "", [n[0] for n in names[1:]], cc,
                      [f"EU-{p}" for p in programs], _with_leis(idents, remark), listed,
                      " ".join(x for x in (ident_ref, remark) if x), None)
        el.clear()
        if rec:
            yield rec


# ───────────────────────── UK Sanctions List (FCDO XML) ─────────────────────────

UK_GB = re.compile(r"\b(?:UK|United Kingdom|England|Scotland|Wales|Companies House)\b", re.I)


def uk_registration(text: str) -> list[dict]:
    """Business registration numbers in the UK list's free text; a number written next to a UK mention is a Companies
    House number (country GB), the others keep no country."""
    out = []
    t = text or ""
    if UK_GB.search(t):
        for m in re.findall(r"\b([A-Z]{2}\d{6}|\d{6,8})\b", t):
            out.append({"scheme": "regnum", "value": m, "country": "GB", "label": "business registration number"})
    elif t.strip():
        out.append({"scheme": "regnum", "value": t.strip()[:120], "country": None, "label": "business registration number"})
    return out


def parse_uk(data: bytes, countries: Countries) -> Iterator[dict]:
    for _ev, el in ET.iterparse(io.BytesIO(data)):
        if _local(el.tag) != "Designation":
            continue
        top = {_local(c.tag): _text(c) for c in el}
        names = []
        for n in _children(el, "Name"):
            parts = {_local(c.tag): _text(c) for c in n}
            full = " ".join(parts.get(f"Name{i}", "") for i in range(1, 7) if parts.get(f"Name{i}"))
            names.append((full, (parts.get("NameType") or "").lower().startswith("primary name") and "variation" not in (parts.get("NameType") or "").lower()))
        names.sort(key=lambda x: not x[1])
        non_latin = [_text(c) for c in _children(el, "NameNonLatinScript")]
        cc = [_text(c) for c in el.iter() if _local(c.tag) in ("AddressCountry", "Nationality")]
        idents = []
        for b in _children(el, "BusinessRegistrationNumber"):
            idents += uk_registration(_text(b))
        for b in _children(el, "IMONumber"):
            x = _ident("imo", _text(b), None)
            if x:
                idents.append(x)
        etype = {"individual": "individual", "entity": "entity", "ship": "vessel"}.get((top.get("IndividualEntityShip") or "").lower(), "unknown")
        regime = top.get("RegimeName") or ""
        other = top.get("OtherInformation") or ""
        rec = _record(top.get("UniqueID"), etype, names[0][0] if names else "", [n[0] for n in names[1:]] + non_latin,
                      countries.codes_of(cc), [regime] if regime else [], _with_leis(idents, other),
                      _date(top.get("DateDesignated")), other, None)
        el.clear()
        if rec:
            yield rec


# ───────────────────────── UN Security Council Consolidated List ─────────────────────────

def parse_un(data: bytes, countries: Countries) -> Iterator[dict]:
    for _ev, el in ET.iterparse(io.BytesIO(data)):
        kind = _local(el.tag)
        if kind not in ("INDIVIDUAL", "ENTITY"):
            continue
        top = {_local(c.tag): _text(c) for c in el}
        name = " ".join(top.get(k, "") for k in ("FIRST_NAME", "SECOND_NAME", "THIRD_NAME", "FOURTH_NAME") if top.get(k))
        aliases = [_text(a) for a in _children(el, "ALIAS_NAME")]
        if top.get("NAME_ORIGINAL_SCRIPT"):
            aliases.append(top["NAME_ORIGINAL_SCRIPT"])
        cc = [_text(c) for c in el.iter() if _local(c.tag) in ("COUNTRY", "ISSUING_COUNTRY")]
        cc += [_text(v) for n in _children(el, "NATIONALITY") for v in n if _local(v.tag) == "VALUE"]
        idents = []
        for d in _children(el, "INDIVIDUAL_DOCUMENT"):
            parts = {_local(c.tag): _text(c) for c in d}
            x = _ident(parts.get("TYPE_OF_DOCUMENT", ""), parts.get("NUMBER", ""), countries.code(parts.get("ISSUING_COUNTRY")))
            if x:
                idents.append(x)
        comments = top.get("COMMENTS1") or ""
        rec = _record(top.get("REFERENCE_NUMBER") or top.get("DATAID"), "individual" if kind == "INDIVIDUAL" else "entity",
                      name, aliases, countries.codes_of(cc), [f"UN-{top['UN_LIST_TYPE']}"] if top.get("UN_LIST_TYPE") else [],
                      _with_leis(idents, comments), _date(top.get("LISTED_ON")), comments, None)
        el.clear()
        if rec:
            yield rec


PARSERS = {"ofac": parse_ofac, "csl": parse_csl, "eu": parse_eu, "uk": parse_uk, "un": parse_un}
