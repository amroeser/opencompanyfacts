"""Customers and suppliers as disclosed in annual reports (10-K "major customers", IFRS 8.34, German Lagebericht).

    .venv/bin/python -m app.supply_chain [--limit N] [--company SLUG]

Rule-based extraction from the stored, page-marked report text (filing_chunks). A candidate sentence must name a
relation (customer, client, supplier, Kunde, Lieferant) and either a share ("accounted for 23% of net sales") or a
concentration phrase ("our largest customer", "sole supplier"). Negative statements ("no single customer accounted
for more than 10%") are skipped. The counterparty is the named organisation in the sentence; if the filing names
none ("one customer accounted for 23%"), the edge is stored without a name, so revenue concentration stays visible.

Counterparties are resolved to companies in this instance by normalised name (exact: confidence 0.9; a known short
brand such as "Walmart" or "Amazon": 0.85). Every edge keeps the sentence (max 400 characters), the filing and the
page or character offset, so it can be checked in the viewer. Nothing is inferred beyond what the sentence says.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass

METHOD = "rules-1.0"
MAX_SENTENCE = 400

# full-text pre-filter (Postgres to_tsquery) on the chunks, English and German configuration
TSQ_EN = ("largest <-> customer | largest <-> customers | major <-> customers | major <-> customer | significant <-> customers"
          " | single <-> customer | one <-> customer | sole <-> supplier | single <-> source | key <-> suppliers"
          " | largest <-> supplier | principal <-> customers | sales <-> to")
TSQ_DE = "grosst <-> kund | wichtigst <-> kund | hauptkund | hauptlieferant | groesst <-> kund | wichtigst <-> lieferant"

ORG_SUFFIX = (r"(?:Inc\.?|Incorporated|Corp\.?|Corporation|Co\.|Company|Ltd\.?|Limited|LLC|L\.P\.|LP|plc|PLC|AG|SE|"
              r"S\.A\.|SA|N\.V\.|NV|S\.p\.A\.|GmbH|KGaA|Group|Holdings)")
# a proper name: 1-5 capitalised tokens (allowing &, ', ., -), optional legal suffix
NAME = (r"(?P<name>(?<![\w’'])(?:[A-Z][A-Za-z0-9'’\-.]*)(?:\s+(?:[A-Z0-9][A-Za-z0-9'’\-.]*|&|of|for|de|the)){0,4}"
        rf"(?:,?\s+{ORG_SUFFIX})?)")
PCT = r"(?P<pct>\d{1,2}(?:[.,]\d+)?)\s?(?:%|percent|per cent|Prozent)"
BASIS_REVENUE = (r"(?:(?:fiscal |FY ?)?\d{4} |total |consolidated |net |gross |annual |[a-z/]+ ){0,4}?"
                 r"(?:revenues?|sales|turnover|Umsatz(?:erlöse)?|Konzernumsatz)")

STOP_NAMES = {
    "The Company", "Company", "Group", "The Group", "We", "Our", "Fiscal", "Note", "Notes", "Customers", "Customer",
    "Sales", "Revenue", "Revenues", "During", "In", "For", "As", "No", "One", "Two", "Three", "Four", "Five", "Ten",
    "The", "These", "This", "Our Company", "U.S.", "US", "United States", "Europe", "China", "Germany", "North America",
    "December", "January", "June", "September", "March", "Segment", "Government", "U.S. Government", "Total",
    "Approximately", "Collectively", "However", "Products", "Services", "Konzern", "Der Konzern", "Unternehmen",
    "Kunden", "Kunde", "Lieferant", "Lieferanten", "Wir", "Im Geschäftsjahr", "Geschäftsjahr", "IFRS", "GAAP",
}
# a name followed by one of these words is a group or a segment, not a counterparty ("EMS companies", "Arnold’s top ten")
GENERIC_NEXT = re.compile(r"^\s*(?:companies|customers?|clients?|segments?|business(?:es)?|products?|distributors?|retailers?|"
                          r"countries|top|largest|markets?|industry|industries|sector|channel|brands?|stores?|division|units?|members?|"
                          r"shareholders?|employees?|own|two|three|four|five|six|seven|eight|nine|ten|several)\b")
ADJECTIVE_NAMES = {"European", "American", "Asian", "African", "German", "Chinese", "Japanese", "Upstream", "Downstream",
                   "Federal", "National", "Global", "Regional", "Local", "Several", "Certain", "Various", "Other", "Major",
                   "Key", "Large", "Significant", "Primary", "Our", "Such", "Both", "Each", "All", "Many", "Some"}
GEOGRAPHY = {
    "Americas", "North America", "South America", "Latin America", "Europe", "EMEA", "APAC", "Asia", "Asia Pacific",
    "Asia-Pacific", "Africa", "Middle East", "International", "Rest of World", "Rest of the World", "Other", "Domestic",
    "Canada", "Mexico", "Brazil", "China", "Japan", "India", "Korea", "South Korea", "Taiwan", "Germany", "France",
    "United Kingdom", "UK", "Italy", "Spain", "Netherlands", "Switzerland", "Australia", "Russia", "Greater China",
    "Hong Kong", "Singapore", "Ireland", "Sweden", "Norway", "Denmark", "Finland", "Poland", "Austria", "Belgium",
    "Deutschland", "Europa", "Nordamerika", "Asien", "Inland", "Ausland", "Israel", "Argentina", "Chile", "Colombia",
    "Peru", "Turkey", "Saudi Arabia", "United Arab Emirates", "Egypt", "South Africa", "Nigeria", "Indonesia",
    "Thailand", "Vietnam", "Malaysia", "Philippines", "New Zealand", "Portugal", "Greece", "Czech Republic", "Hungary",
    "Romania", "Ukraine", "Lithuania", "Latvia", "Estonia", "Luxembourg", "Scandinavia", "Nordics", "Benelux",
}
STOP_NAMES |= GEOGRAPHY
# rules whose wording already names the relation ("sales to X", "we rely on X to manufacture"): no extra keyword needed
GATE_FREE = {"sales_to", "rely_on", "de_entfielen", "named_supplier_share"}
# federal agencies are customers too ("U.S. Government accounted for 40%"): keep them, they are named counterparties
AGENCIES = {"U.S. Government", "US Government", "U.S. federal government", "Department of Defense", "U.S. Department of Defense"}
NEGATIVE = re.compile(r"\b(no|none of (?:our|the)|not any|keine[rn]?|kein)\b[^.]{0,40}\b(single |individual |one |other )?"
                      r"(customer|client|supplier|kunde|lieferant)", re.I)
RELATION_WORDS = {
    "customer": re.compile(r"\b(customers?|clients?|Kunden?|Hauptkunden?|Abnehmer)\b", re.I),
    "supplier": re.compile(r"\b(suppliers?|vendors?|Lieferanten?|Hauptlieferanten?|single[- ]source|sole[- ]source)\b", re.I),
}

PATTERNS: list[tuple[str, str, re.Pattern]] = [
    # "Sales to Walmart Inc. accounted for 16% of net sales"
    ("sales_to", "customer", re.compile(rf"\b(?i:sales|revenues?|net sales) (?:to|from) {NAME},?\s+(?:\w+\s+){{0,6}}?"
                                        rf"(?:accounted for|represented|comprised|were|was|totaled)\s+(?:approximately |about |roughly |over |more than )?{PCT}(?=[\s,]+(?:\w+[\s,]+){{0,6}}?of\b)")),
    # "our largest customer, Walmart Inc., represented approximately 16%"
    ("largest_named", "customer", re.compile(rf"\b(?i:our|its|the Company’s|the Company's|the Group’s|the Group's) (?:largest|biggest|single largest|most significant|principal) customers?,?\s+{NAME}")),
    # "Walmart Inc. (our largest customer) accounted for 16%" / "Walmart accounted for approximately 16% of our net sales"
    ("named_share", "customer", re.compile(rf"(?<![A-Za-z0-9’'] ){NAME}(?:\s*\([^)]{{0,60}}\))?,?\s+(?:accounted for|represented|comprised|generated)\s+"
                                           rf"(?:approximately |about |roughly |over |more than )?{PCT} of (?:our |the Company’s |the Company's |the Group’s |the Group's |its )?{BASIS_REVENUE}")),
    # "Walmart is our largest customer"
    ("is_largest", "customer", re.compile(rf"{NAME}\s+(?:is|was|remains|remained)\s+(?:our|the Company’s|the Company's|the Group’s|the Group's|its)\s+"
                                          r"(?:largest|biggest|single largest|most significant|principal|primary) customer")),
    # "customers such as Walmart, Costco and Amazon accounted for 54%"
    ("customer_list", "customer", re.compile(r"\b(?:customers?|retailers?|clients?)\s*,?\s+(?:such as|including|namely)\s+(?P<list>[A-Z][^.;:]{2,160}?)\s*,?\s+"
                                             rf"(?:together |collectively |combined )?(?:accounted for|represented|comprised)\s+(?:approximately |about )?{PCT}")),
    ("list_are_customers", "customer", re.compile(r"(?:^|,\s+|\b(?i:including|such as)\s+)(?P<list>[A-Z][A-Za-z0-9'’&.\- ]{1,40}(?:,\s*[A-Z][A-Za-z0-9'’&.\- ]{1,40}){0,6},?\s+(?:and|und)\s+[A-Z][A-Za-z0-9'’&.\- ]{1,40}?)\s+(?:are|were)\s+(?:also\s+)?(?:our\s+|the Company’s\s+)?(?i:significant|major|key|largest|principal|important|top) customers")),
    ("together_with", "customer", re.compile(r"\btogether with\s+(?P<list>[A-Z][A-Za-z0-9'’&.\- ]{1,40}(?:,\s*[A-Z][A-Za-z0-9'’&.\- ]{1,40}){0,6},?\s+(?:and)\s+[A-Z][A-Za-z0-9'’&.\- ]{1,40}?),?\s+(?:accounted for|represented)")),
    # "we rely on TSMC as the sole supplier", "our sole supplier, Foxconn,"
    # "our sole supplier of panels, Foxconn," / "our largest suppliers of raw materials were Institute for ..."
    ("sole_supplier", "supplier", re.compile(rf"\b(?i:our|its|the Company’s|the Company's|the Group’s|the Group's)\s+(?i:sole|single|primary|principal|largest|key|main)\s+"
                                             rf"(?:source\s+)?(?:supplier|vendor|manufacturer)s?(?: of [a-z ,\-]{{2,50}}?)?(?:,|\s+(?:were|was|is|are))\s+{NAME}")),
    ("is_supplier", "supplier", re.compile(rf"{NAME},?\s+(?:is|was|remains)\s+(?:our|the Company’s|the Company's|its)\s+(?:sole|single|primary|principal|largest|main|key)\s+(?:source\s+)?supplier")),
    ("rely_on", "supplier", re.compile(rf"\b(?i:we) (?:rely|depend) (?:primarily |heavily |substantially |exclusively |solely )?(?:up)?on {NAME}\s+"
                                       r"(?:as|for|to (?:manufacture|supply|produce|provide))")),
    ("named_supplier_share", "supplier", re.compile(rf"(?<![A-Za-z0-9’'] ){NAME},?\s+(?:accounted for|represented)\s+(?:approximately |about )?{PCT} of (?:our |the Company’s |its )?"
                                                    r"(?:total )?(?:purchases|inventory purchases|cost of (?:sales|goods sold)|raw material purchases)")),
    # German: "größter Kunde war die Volkswagen AG mit 18 % des Umsatzes", "Auf Volkswagen entfielen 18 % der Umsatzerlöse"
    ("de_groesster_kunde", "customer", re.compile(rf"\b(?i:größte[rn]?|wichtigste[rn]?) (?:Einzel)?[Kk]unden?\s+(?:war|ist|waren|sind)?\s*(?:die |der |das )?{NAME}")),
    ("de_entfielen", "customer", re.compile(rf"\b[Aa]uf (?:den Kunden |die |den |das )?{NAME}\s+entf(?:iel|ielen|allen)\s+(?:rund |etwa |ca\. )?{PCT}")),
    ("de_hauptlieferant", "supplier", re.compile(rf"{NAME}\s+(?:ist|war|bleibt)\s+(?:unser |der )?(?:wichtigster |größter )?(?:Haupt)?[Ll]ieferant")),
    # unnamed concentration: "one customer accounted for 23% of revenue"
    ("unnamed_share", "customer", re.compile(rf"\b(?i:one|a single|our largest|the largest|a major|one major|one significant) (?:customer|client)\b[^.]{{0,60}}?"
                                             rf"(?:accounted for|represented|comprised|generated)\s+(?:approximately |about |roughly )?{PCT} of (?:our |the Company’s |the Company's |the Group’s |the Group's |its |total )?{BASIS_REVENUE}")),
    ("unnamed_supplier", "supplier", re.compile(rf"\b(?i:our|the) largest supplier\b[^.]{{0,40}}?(?:accounted for|represented)\s+(?:approximately |about )?{PCT} of")),
]


@dataclass
class Edge:
    relation: str
    name: str | None
    share: float | None
    share_basis: str | None
    year: int | None
    rule: str
    sentence: str
    offset: int  # sentence start within the text passed to extract()


def clean_name(raw: str | None) -> str | None:
    """Trim a captured name; None when it is not an organisation name (pure, tested)."""
    if not raw:
        return None
    n = re.sub(r"\s+", " ", raw).strip(" ,.;:’'\"()")
    n = re.sub(r"^(?:the|die|der|das)\s+", "", n, flags=re.I)
    # trailing filler words captured by the greedy name pattern
    n = re.sub(r"\s+(?:and|of|the|de)$", "", n)
    if n in AGENCIES:
        return n
    toks = n.split()
    if len(toks) >= 2 and toks[0] in {"Continental", "Western", "Eastern", "Northern", "Southern", "Central", "Greater",
                                       "Rest", "Mainland", "Sub-Saharan"} and toks[-1] in GEOGRAPHY | {"Europe", "Asia", "America"}:
        return None  # "Continental Europe" is a region
    if len(n) < 2 or n in STOP_NAMES or n.split()[0] in STOP_NAMES or n.split()[0] in ADJECTIVE_NAMES:
        return None
    if re.fullmatch(r"[A-Z]{2,4}", n) and n not in {"IBM", "TSMC", "AMD", "HP", "GE", "ODP", "BMW", "SAP", "ABB", "BASF"}:
        return None  # bare acronyms are mostly products or standards (LVT, EMS); keep well-known company tickers
    if re.fullmatch(r"[A-Z]{1,2}", n) or re.fullmatch(r"(?:FY|Q[1-4])?\s?\d{2,4}", n):
        return None
    return n


def split_list(raw: str) -> list[str]:
    parts = re.split(r",\s*|\s+and\s+|\s+und\s+|\s*&\s+(?=[A-Z])", raw)
    return [p for p in (clean_name(x) for x in parts) if p]


ABBREV = {"inc", "co", "corp", "ltd", "no", "nos", "st", "mr", "ms", "dr", "vs", "approx", "e.g", "i.e", "u.s", "u.k",
          "s.a", "n.v", "s.p.a", "l.p", "plc", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep", "sept", "oct",
          "nov", "dec", "ca", "bzw", "inkl", "ggü", "mio", "mrd", "rd", "etc", "fig", "ref"}
_BOUNDARY = re.compile(r"[.!?](?=\s+[\"“(]?[A-Z0-9ÄÖÜ•])|\n")


def sentences(text: str):
    """(start offset, sentence) pairs. Abbreviations ("Inc.", "U.S.", "Co.") do not end a sentence; table rows and
    very long lines are skipped (pure, tested)."""
    start = 0
    for m in _BOUNDARY.finditer(text):
        end = m.end()
        if m.group(0) == ".":
            word = re.search(r"([A-Za-z.]+)\.$", text[max(0, end - 12):end])
            w = word.group(1).lower() if word else ""
            if w in ABBREV or re.fullmatch(r"[a-z]", w):
                continue
        yield from _emit(text, start, end)
        start = end
    yield from _emit(text, start, len(text))


def _emit(text: str, a: int, b: int):
    s = text[a:b]
    stripped = s.strip()
    if stripped and "|" not in stripped and len(stripped) <= 900:
        yield a + (len(s) - len(s.lstrip())), stripped


def _share(m: re.Match) -> float | None:
    try:
        v = float(m.group("pct").replace(",", "."))
    except (IndexError, TypeError, AttributeError):
        return None
    return v / 100 if 0 < v <= 100 else None


def _year(sentence: str, default: int | None) -> int | None:
    years = [int(y) for y in re.findall(r"\b(20[0-4]\d)\b", sentence)]
    return years[0] if years else default


def extract(text: str, default_year: int | None = None) -> list[Edge]:
    """All customer/supplier edges in a text (pure, tested)."""
    out: list[Edge] = []
    seen: set[tuple] = set()
    for off, s in sentences(text):
        gated = bool(RELATION_WORDS["customer"].search(s) or RELATION_WORDS["supplier"].search(s))
        if NEGATIVE.search(s) and not re.search(r"\bother than\b|\bexcept\b", s, re.I):
            continue
        for rule, relation, rx in PATTERNS:
            if not gated and rule not in GATE_FREE:
                continue
            for m in rx.finditer(s):
                share = _share(m) if "pct" in rx.groupindex else None
                basis = None
                if share is not None:
                    tail = s[m.end("pct"):m.end("pct") + 80].lower() if m.group("pct") else ""
                    basis = ("receivables" if "receivable" in tail else
                             "purchases" if re.search(r"purchase|inventory|cost of|material", tail) else
                             "revenue" if re.search(r"revenue|sales|turnover|umsatz", tail) else
                             "purchases" if relation == "supplier" else "revenue")
                    if basis == "receivables":
                        continue  # receivables concentration is not a customer share of revenue
                if rule in ("customer_list", "list_are_customers", "together_with"):
                    names = split_list(m.group("list"))
                    for n in names:
                        key = (relation, n)
                        if key not in seen:
                            seen.add(key)
                            # a combined share belongs to the group, not to each name
                            out.append(Edge(relation, n, None, None, _year(s, default_year), rule, s[:MAX_SENTENCE], off))
                    continue
                name = clean_name(m.groupdict().get("name")) if "name" in rx.groupindex else None
                if "name" in rx.groupindex and not name:
                    continue
                if name and GENERIC_NEXT.match(s[m.end("name"):m.end("name") + 30]):
                    continue
                key = (relation, name, round(share or 0, 4))
                if key in seen:
                    continue
                seen.add(key)
                out.append(Edge(relation, name, share, basis, _year(s, default_year), rule, s[:MAX_SENTENCE], off))
    # an unnamed edge that duplicates a named one in the same sentence adds nothing; the same name found by two rules
    # in one sentence is one edge (keep the one with a share)
    named = {(e.offset, e.relation) for e in out if e.name}
    best: dict[tuple, Edge] = {}
    for e in out:
        if not e.name and (e.offset, e.relation) in named:
            continue
        k = (e.offset, e.relation, (e.name or "").lower().rstrip("."), None if e.name else e.share)
        if k not in best or (best[k].share is None and e.share is not None):
            best[k] = e
    return list(best.values())


def is_own_unit(name: str, filer: str) -> bool:
    """True when the counterparty name starts with the filer's distinctive first word ("Brink's Argentina" for BRINKS CO)."""
    a = re.sub(r"[^a-z0-9]", "", norm(name))  # "brink s argentina" -> "brinksargentina"
    b = re.sub(r"[^a-z0-9]", "", norm(filer).split(" ")[0]) if norm(filer) else ""
    return len(b) >= 4 and a.startswith(b)


# ───────────────────────── resolution ─────────────────────────

BRANDS = {  # short names used in filings -> normalised legal name as stored by SEC/ESEF
    "walmart": "walmart", "wal mart": "walmart", "amazon": "amazon com", "apple": "apple", "costco": "costco wholesale",
    "home depot": "home depot", "lowe s": "lowe s", "lowes": "lowe s", "target": "target", "kroger": "kroger",
    "mckesson": "mckesson", "cardinal health": "cardinal health", "cencora": "cencora", "amerisourcebergen": "cencora",
    "tsmc": "taiwan semiconductor manufacturing", "foxconn": "hon hai precision industry", "microsoft": "microsoft",
    "alphabet": "alphabet", "google": "alphabet", "meta": "meta platforms", "nvidia": "nvidia", "intel": "intel",
    "samsung": "samsung electronics", "volkswagen": "volkswagen", "vw": "volkswagen", "bmw": "bayerische motoren werke",
    "daimler": "mercedes benz", "mercedes benz": "mercedes benz", "stellantis": "stellantis", "boeing": "boeing",
    "airbus": "airbus", "general motors": "general motors", "gm": "general motors", "ford": "ford motor",
    "cvs": "cvs health", "walgreens": "walgreens boots alliance", "tesla": "tesla", "dell": "dell technologies",
    "hp": "hp", "cummins": "cummins", "caterpillar": "caterpillar", "deere": "deere", "john deere": "deere",
}


def norm(name: str) -> str:
    from app.banks import norm_name
    return norm_name(name)


class Resolver:
    """Name -> (company id, confidence). Loads all company names once."""

    def __init__(self, conn) -> None:
        self.by_norm: dict[str, list[tuple[str, bool]]] = {}
        for r in conn.execute(
                """select c.id::text, c.name, (c.listing_status = 'listed') as listed from companies c
                   where c.merged_into_id is null""").fetchall():
            self.by_norm.setdefault(norm(r["name"]), []).append((r["id"], bool(r["listed"])))

    def resolve(self, name: str | None) -> tuple[str | None, float | None]:
        if not name:
            return None, None
        n = norm(name)
        hits = self.by_norm.get(n)
        conf = 0.9
        if not hits and n in BRANDS:
            hits, conf = self.by_norm.get(BRANDS[n]), 0.85
        if not hits:
            return None, None
        listed = [h for h in hits if h[1]]
        pick = listed if len(listed) == 1 else hits
        return (pick[0][0], conf) if len(pick) == 1 else (None, None)


# ───────────────────────── runner ─────────────────────────

def run(limit: int | None = None, company: str | None = None) -> dict:
    from app.db import connect
    stats = {"chunks": 0, "edges": 0, "named": 0, "resolved": 0, "filings": 0}
    with connect() as conn:
        res = Resolver(conn)
        where, params = "", []
        if company:
            where = "and f.company_id = (select id from companies where slug = %s)"
            params.append(company)
        q = f"""select ch.filing_id, ch.company_id, ch.char_start, ch.page_from, ch.content, f.fiscal_year
                from filing_chunks ch join filings f on f.id = ch.filing_id
                join filing_types t on t.id = f.filing_type_id
                where t.code = 'AR' and f.withdrawn_at is null {where}
                  and (ch.tsv @@ to_tsquery('english', %s) or ch.tsv @@ to_tsquery('german', %s)
                       or ch.tsv @@ to_tsquery('simple', %s))
                order by ch.filing_id, ch.ordinal {'limit %s' if limit else ''}"""
        params += [TSQ_EN, TSQ_DE, "hauptkunde | hauptkunden | hauptlieferant"]
        if limit:
            params.append(limit)
        rows = conn.execute(q, params).fetchall()
        filer_names = {r["id"]: r["name"] for r in conn.execute(
            "select id::text, name from companies where id = any(%s)", (list({r["company_id"] for r in rows}),)).fetchall()}
        filings = {r["filing_id"] for r in rows}
        stats["filings"] = len(filings)
        if filings:
            conn.execute("delete from supply_chain_edges where filing_id = any(%s) and method like 'rules-%%'", (list(filings),))
        batch = []
        for r in rows:
            stats["chunks"] += 1
            for e in extract(r["content"], r["fiscal_year"]):
                cid, conf = res.resolve(e.name)
                if cid and cid == str(r["company_id"]):
                    continue  # a company naming itself (e.g. "the Company's largest customer") is not an edge
                if e.name and is_own_unit(e.name, filer_names.get(str(r["company_id"]), "")):
                    continue  # "Brink's Argentina": the filer's own subsidiary or segment
                stats["edges"] += 1
                stats["named"] += bool(e.name)
                stats["resolved"] += bool(cid)
                batch.append((r["company_id"], e.relation, e.name, cid, conf, e.share, e.share_basis, e.year, r["filing_id"],
                              (r["char_start"] or 0) + e.offset, r["page_from"], e.sentence, f"{METHOD}:{e.rule}"))
        with conn.cursor() as cur:
            cur.executemany(
                """insert into supply_chain_edges (company_id, relation, counterparty_name, counterparty_company_id,
                                                   match_confidence, share, share_basis, fiscal_year, filing_id, char_start,
                                                   page, sentence, method)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   on conflict (filing_id, char_start, relation, counterparty_name) do nothing""", batch)
        conn.commit()
    print(f"supply chain: {stats}")
    return stats


def main(argv: list[str]) -> int:
    limit = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
    company = argv[argv.index("--company") + 1] if "--company" in argv else None
    run(limit, company)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
