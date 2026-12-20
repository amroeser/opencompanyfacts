"""OICS routes: taxonomy tree with company counts, node detail with companies, a company's classification.

Taxonomy: OICS v0.4.0, CC BY 4.0; credit in app.oics.ATTRIBUTION and NOTICE.
Company assignments are Open Company Facts' own (see app/oics/__main__.py and ).
"""
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import connect
from app.i18n import tl
from app.oics import ATTRIBUTION, SOURCE_URL, _META


def _attribution() -> str:
    """The CC BY 4.0 credit in the request's language (title and publisher as published)."""
    return tl(ATTRIBUTION, f'"Open Industry Classification Standard (OICS) v0.4.0" von {_META.get("publisher", "dem OICS-Herausgeber")}, '
                           f"{SOURCE_URL}, lizenziert unter CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/).")

router = APIRouter(tags=["oics"])


class OicsNode(BaseModel):
    code: str
    level: str
    class_id: str | None = None
    name: str
    definition: str | None = None
    aliases: list[str] = []
    companies: int = 0                 # companies classified at this node or below
    children: list["OicsNode"] = []


class OicsTree(BaseModel):
    version: str
    attribution: str
    licence_url: str = "https://creativecommons.org/licenses/by/4.0/"
    classified_companies: int
    sectors: list[OicsNode]


class OicsCompany(BaseModel):
    id: str
    slug: str
    name: str
    country_code: str | None
    oics_code: str
    oics_name: str
    confidence: float | None
    method: str | None


class OicsNodeDetail(BaseModel):
    node: OicsNode
    path: list[OicsNode]
    total: int
    companies: list[OicsCompany]
    attribution: str


class CompanyOics(BaseModel):
    code: str
    name: str
    level: str
    definition: str | None
    path: list[OicsNode]
    confidence: float | None
    method: str | None
    basis: str | None
    version: str | None
    attribution: str


def _counts(conn) -> dict[str, int]:
    """Companies per node incl. descendants (codes are path prefixes)."""
    rows = conn.execute(
        """select n.code, count(c.id)::int as n from oics_nodes n
           left join companies c on c.merged_into_id is null and (c.oics_code = n.code or c.oics_code like n.code || '.%%')
           group by n.code""").fetchall()
    return {r["code"]: r["n"] for r in rows}


def _node(r, counts) -> OicsNode:
    return OicsNode(code=r["code"], level=r["level"], class_id=r["class_id"], name=r["name"], definition=r["definition"],
                    aliases=list(r["aliases"] or []), companies=counts.get(r["code"], 0))


@router.get("/v1/oics", response_model=OicsTree)
def oics_tree(q: str | None = Query(None, max_length=100, description="filter nodes by name, alias or code")):
    with connect() as conn:
        rows = conn.execute("select * from oics_nodes order by sort_order").fetchall()
        if not rows:
            raise HTTPException(404, tl("OICS taxonomy not loaded (run python -m app.oics)",
                                        "OICS-Taxonomie nicht geladen (python -m app.oics ausführen)"))
        counts = _counts(conn)
        classified = conn.execute("select count(*)::int as n from companies where merged_into_id is null and oics_code is not null").fetchone()["n"]
    by_code = {r["code"]: _node(r, counts) for r in rows}
    keep: set[str] | None = None
    if q:
        ql = q.lower()
        hits = {r["code"] for r in rows if ql in r["name"].lower() or ql in r["code"].lower() or any(ql in a.lower() for a in (r["aliases"] or []))}
        keep = set()
        for code in hits:  # keep matches and their ancestors
            parts = code.split(".")
            keep.update(".".join(parts[:i]) for i in range(1, len(parts) + 1))
    roots = []
    for r in rows:
        if keep is not None and r["code"] not in keep:
            continue
        n = by_code[r["code"]]
        if r["parent_code"] and r["parent_code"] in by_code:
            by_code[r["parent_code"]].children.append(n)
        else:
            roots.append(n)
    return OicsTree(version=rows[0]["version"], attribution=_attribution(), classified_companies=classified, sectors=roots)


@router.get("/v1/oics/{code}", response_model=OicsNodeDetail)
def oics_node(code: str, limit: int = Query(50, le=200), offset: int = Query(0, ge=0)):
    with connect() as conn:
        r = conn.execute("select * from oics_nodes where code = %s", (code.upper(),)).fetchone()
        if not r:
            raise HTTPException(404, tl("Unknown OICS code", "Unbekannter OICS-Code"))
        counts = _counts(conn)
        kids = conn.execute("select * from oics_nodes where parent_code = %s order by sort_order", (r["code"],)).fetchall()
        parts = r["code"].split(".")
        anc = conn.execute("select * from oics_nodes where code = any(%s) order by length(code)",
                           ([".".join(parts[:i]) for i in range(1, len(parts))],)).fetchall()
        where = "c.merged_into_id is null and (c.oics_code = %(c)s or c.oics_code like %(c)s || '.%%')"
        total = conn.execute(f"select count(*)::int as n from companies c where {where}", {"c": r["code"]}).fetchone()["n"]
        comps = conn.execute(
            f"""select c.id::text, c.slug, c.name, c.country_code, c.oics_code, n.name as oics_name,
                       c.oics_confidence as confidence, c.oics_method as method
                from companies c join oics_nodes n on n.code = c.oics_code
                where {where} order by c.oics_confidence desc nulls last, c.name limit %(l)s offset %(o)s""",
            {"c": r["code"], "l": limit, "o": offset}).fetchall()
    node = _node(r, counts)
    node.children = [_node(k, counts) for k in kids]
    return OicsNodeDetail(node=node, path=[_node(a, counts) for a in anc], total=total,
                          companies=[OicsCompany(**c) for c in comps], attribution=_attribution())


@router.get("/v1/companies/{key}/oics", response_model=CompanyOics)
def company_oics(key: str):
    with connect() as conn:
        c = conn.execute(
            """select c.oics_code, c.oics_confidence, c.oics_method, c.oics_basis, c.oics_version
               from companies c where c.slug = %s or c.id::text = %s""", (key, key)).fetchone()
        if not c:
            raise HTTPException(404, tl("Company not found", "Unternehmen nicht gefunden"))
        if not c["oics_code"]:
            raise HTTPException(404, tl("Company not classified in OICS yet", "Unternehmen noch nicht in OICS eingeordnet"))
        parts = c["oics_code"].split(".")
        path = conn.execute("select * from oics_nodes where code = any(%s) order by length(code)",
                            ([".".join(parts[:i]) for i in range(1, len(parts) + 1)],)).fetchall()
    leaf = path[-1]
    return CompanyOics(code=leaf["code"], name=leaf["name"], level=leaf["level"], definition=leaf["definition"],
                       path=[_node(p, {}) for p in path], confidence=c["oics_confidence"], method=c["oics_method"],
                       basis=c["oics_basis"], version=c["oics_version"], attribution=_attribution())
