"""Parse the issuer's extension taxonomy (xsd, presentation, calculation, definition, label linkbases)."""
import re
from dataclasses import dataclass, field

from lxml import etree

XLINK = "http://www.w3.org/1999/xlink"
LINK = "http://www.xbrl.org/2003/linkbase"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"
WIDER_NARROWER = "http://www.esma.europa.eu/xbrl/esef/arcrole/wider-narrower"
TOTAL_ROLES = ("totalLabel", "periodEndLabel", "periodStartLabel")


@dataclass
class Taxonomy:
    roles: dict[str, str] = field(default_factory=dict)                      # roleURI -> definition
    labels: dict[str, dict[str, str]] = field(default_factory=dict)          # qname -> {role: text}
    presentation: dict[str, list[tuple[str, str, float, str | None]]] = field(default_factory=dict)  # role -> [(parent, child, order, preferredLabel)]
    calculation: dict[str, list[tuple[str, str, float]]] = field(default_factory=dict)              # role -> [(parent, child, weight)]
    anchors: list[tuple[str, str]] = field(default_factory=list)            # (narrower ext, wider ifrs)
    abstract: set[str] = field(default_factory=set)


def qname_from_href(href: str) -> str:
    """'https://xbrl.ifrs.org/.../full_ifrs.xsd#ifrs-full_Revenue' -> 'ifrs-full:Revenue'."""
    frag = href.split("#", 1)[-1]
    if "_" not in frag:
        return frag
    prefix, local = frag.split("_", 1)
    return f"{prefix}:{local}"


def _parse(data: bytes):
    return etree.fromstring(data, parser=etree.XMLParser(recover=True, huge_tree=True, resolve_entities=False, no_network=True))


def _arcs(root, link_tag: str, arc_tag: str):
    for link in root.iter(f"{{{LINK}}}{link_tag}"):
        role = link.get(f"{{{XLINK}}}role")
        locs = {}
        for loc in link.iter(f"{{{LINK}}}loc"):
            locs[loc.get(f"{{{XLINK}}}label")] = qname_from_href(loc.get(f"{{{XLINK}}}href", ""))
        for arc in link.iter(f"{{{LINK}}}{arc_tag}"):
            yield role, locs, arc


def parse_members(members: dict[str, bytes]) -> Taxonomy:
    tx = Taxonomy()
    lab_files = []
    for name, data in members.items():
        low = name.lower()
        try:
            root = _parse(data)
        except etree.XMLSyntaxError:
            continue
        if root is None:
            continue
        if low.endswith(".xsd"):
            for rt in root.iter(f"{{{LINK}}}roleType"):
                d = rt.find(f"{{{LINK}}}definition")
                tx.roles[rt.get("roleURI")] = (d.text or "").strip() if d is not None else rt.get("roleURI")
            tns_prefix = None
            for el in root.iter("{http://www.w3.org/2001/XMLSchema}element"):
                if el.get("abstract") == "true" and el.get("id"):
                    tx.abstract.add(qname_from_href("#" + el.get("id")))
                if tns_prefix is None and el.get("id") and "_" in el.get("id"):
                    tns_prefix = el.get("id").split("_", 1)[0]
        elif "_pre" in low or root.find(f".//{{{LINK}}}presentationLink") is not None:
            for role, locs, arc in _arcs(root, "presentationLink", "presentationArc"):
                tx.presentation.setdefault(role, []).append(
                    (locs.get(arc.get(f"{{{XLINK}}}from")), locs.get(arc.get(f"{{{XLINK}}}to")),
                     float(arc.get("order") or 0), arc.get("preferredLabel")))
        elif "_cal" in low or root.find(f".//{{{LINK}}}calculationLink") is not None:
            for role, locs, arc in _arcs(root, "calculationLink", "calculationArc"):
                tx.calculation.setdefault(role, []).append(
                    (locs.get(arc.get(f"{{{XLINK}}}from")), locs.get(arc.get(f"{{{XLINK}}}to")), float(arc.get("weight") or 1)))
        elif "_def" in low or root.find(f".//{{{LINK}}}definitionLink") is not None:
            for _role, locs, arc in _arcs(root, "definitionLink", "definitionArc"):
                if arc.get(f"{{{XLINK}}}arcrole") == WIDER_NARROWER:
                    wider, narrower = locs.get(arc.get(f"{{{XLINK}}}from")), locs.get(arc.get(f"{{{XLINK}}}to"))
                    if wider and narrower:
                        tx.anchors.append((narrower, wider))
        if "_lab" in low or root.find(f".//{{{LINK}}}labelLink") is not None:
            lab_files.append((name, root))
    # labels: prefer English files
    lab_files.sort(key=lambda x: (0 if re.search(r"[-_]en\b|[-_]en[-_.]", x[0].lower()) else 1))
    for _, root in lab_files:
        for link in root.iter(f"{{{LINK}}}labelLink"):
            locs, res = {}, {}
            for loc in link.iter(f"{{{LINK}}}loc"):
                locs[loc.get(f"{{{XLINK}}}label")] = qname_from_href(loc.get(f"{{{XLINK}}}href", ""))
            for lab in link.iter(f"{{{LINK}}}label"):
                lang = (lab.get(XML_LANG) or "").lower()
                res.setdefault(lab.get(f"{{{XLINK}}}label"), []).append(
                    (lang, (lab.get(f"{{{XLINK}}}role") or "").rsplit("/", 1)[-1], (lab.text or "").strip()))
            for arc in link.iter(f"{{{LINK}}}labelArc"):
                q = locs.get(arc.get(f"{{{XLINK}}}from"))
                for lang, role, text in res.get(arc.get(f"{{{XLINK}}}to"), []):
                    if not q or not text:
                        continue
                    slot = tx.labels.setdefault(q, {})
                    key = role if lang.startswith("en") else f"{role}@{lang}"
                    slot.setdefault(key, text)
    return tx


def label_for(tx: Taxonomy, q: str, preferred: str | None = None) -> str | None:
    slot = tx.labels.get(q, {})
    if preferred:
        r = preferred.rsplit("/", 1)[-1]
        if r in slot:
            return slot[r]
    for k in ("label", "terseLabel", "verboseLabel"):
        if k in slot:
            return slot[k]
    for k, v in slot.items():  # any language
        if k.startswith("label@"):
            return v
    return next(iter(slot.values()), None)


def humanize(q: str) -> str:
    local = q.split(":", 1)[-1]
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", local).split()
    s = " ".join(words).lower()
    return (s[:1].upper() + s[1:]).replace("profit loss", "profit (loss)")


NOTE_RE = re.compile(r"\b(disclosures?|notes?|parenthetical|explanatory|accounting polic\w*|segments?|anchoring|mandatory tags|"
                     r"anhang|annexe|noter|liitetiedot|calculation \d+)\b")
# multilingual role-title keywords (EN, DE, FR, ES, IT, NL, SV, DA, FI); order matters
TITLE_PATTERNS = [
    ("EQ", r"changes in equity|statement of equity|eigenkapitalveränderung|variation[s]? des capitaux propres|cambios en el patrimonio|variazioni del patrimonio|vermogensmutaties|mutaties in het eigen vermogen|förändringar i eget kapital|egenkapitalopgørelse|oman pääoman muutokset"),
    ("CF", r"cash ?flow|kapitalfluss|flux de trésorerie|tableau des flux|flujos de efectivo|rendiconto finanziario|kasstroom|kassaflöde|pengestrøm|rahoituslaskelma"),
    ("BS", r"financial position|balance sheet|bilanz|bilan|\bactifs?\b|\bpassifs?\b|situation financière|balance de situación|estado de situación|stato patrimoniale|situazione patrimoniale|balans|balansräkning|balance|tase"),
    ("CI", r"oci components|other comprehensive income|gesamtergebnisrechnung|résultat global|resultado global|conto economico[a-z ]*complessivo|totaalresultaat|totalresultat|totalindkomst|laaja tuloslaskelma"),
    ("IS", r"profit or loss|income statement|statement of income|statement of operations|statement of profit|earnings|gewinn- und verlust|compte de résultat|cuenta de (pérdidas|resultados)|conto economico|winst-en-verlies|resultatrekening|resultaträkning|resultatopgørelse|tuloslaskelma"),
    ("CI", r"comprehensive income"),
]


def classify_role(definition: str, concepts: set[str] | None = None) -> str:
    """Primary statement type of a presentation role: title keywords first, then the role's IFRS concepts."""
    d = definition.lower()
    if NOTE_RE.search(d):
        return "OTHER"
    for st, pat in TITLE_PATTERNS:
        if re.search(pat, d):
            # IFRS-style titles call the P&L part "statement of comprehensive income, profit or loss"; in translations
            # the "profit or loss" part is often lost (FI "laaja tuloslaskelma, tulos"). The content decides.
            if st == "CI" and concepts and classify_by_concepts(concepts) == "IS":
                return "IS"
            return st
    m = re.search(r"\[(\d)\d{5}\]", d)  # IFRS standard role codes: 2xxxxx BS, 3 IS, 4 CI, 5 CF, 6 EQ
    if m and m.group(1) in "23456":
        return {"2": "BS", "3": "IS", "4": "CI", "5": "CF", "6": "EQ"}[m.group(1)]
    return classify_by_concepts(concepts or set())


def classify_by_concepts(s: set[str]) -> str:
    """Language-independent fallback: characteristic IFRS concepts of each primary statement."""
    has = lambda *cs: any(f"ifrs-full:{c}" in s for c in cs)  # noqa: E731
    if has("StatementOfChangesInEquityLineItems", "ComponentsOfEquityAxis", "StatementOfChangesInEquityTable"):
        return "EQ"
    if has("CashFlowsFromUsedInOperatingActivities", "CashFlowsFromUsedInInvestingActivities"):
        return "CF"
    if has("EquityAndLiabilities", "Assets", "NoncurrentAssets", "CurrentAssets", "CurrentLiabilities", "NoncurrentLiabilities"):
        return "BS"  # also catches balance sheets split into an assets role and an equity-and-liabilities role
    if has("Revenue", "ProfitLossBeforeTax", "ProfitLossFromOperatingActivities", "RevenueFromContractsWithCustomers") and has("ProfitLoss"):
        return "IS"
    if has("OtherComprehensiveIncome", "ComprehensiveIncome"):
        return "CI"
    return "OTHER"


def tree(tx: Taxonomy, role: str) -> list[tuple[str, int, str | None]]:
    """Depth-first ordered lines (qname, depth, preferredLabel) of one presentation role."""
    arcs = tx.presentation.get(role, [])
    children: dict[str, list[tuple[float, str, str | None]]] = {}
    has_parent = set()
    for parent, child, order, pref in arcs:
        if parent and child:
            children.setdefault(parent, []).append((order, child, pref))
            has_parent.add(child)
    roots = [p for p in children if p not in has_parent]
    out, seen = [], set()

    def walk(node, depth, pref):
        if (node, depth) in seen or depth > 20:
            return
        seen.add((node, depth))
        out.append((node, depth, pref))
        for _, c, p in sorted(children.get(node, []), key=lambda x: x[0]):
            walk(c, depth + 1, p)

    for r in roots:
        walk(r, 0, None)
    return out
