"""Optional: the ultimate parent of a US recipient from the SAM.gov Entity Management API (key SAM_GOV_API_KEY, off by default).

Asked only for recipients whose USAspending profile names several parents (match_reason several_parents), at most
PROCUREMENT_SAM_LIMIT a run (default 10: a personal SAM.gov key allows 10 requests a day). The answer replaces the
parent list with the one ultimate parent SAM.gov registers; the supplier is then matched again.
"""
from __future__ import annotations

import os
import time

SAM_API = "https://api.sam.gov/entity-information/v3/entities"


def api_key() -> str | None:
    from app.core.source_keys import get_key
    return get_key("SAM_GOV_API_KEY") or None


def parse_entity(payload: dict) -> dict | None:
    """{name, uei} of the registered ultimate parent (highest-level owner), or None."""
    ents = payload.get("entityData") or []
    if len(ents) != 1:
        return None
    core = ents[0].get("coreData") or {}
    h = core.get("entityHierarchyInformation") or {}
    for k in ("ultimateParentEntityInformation", "highestLevelOwnerInformation", "immediateParentEntityInformation"):
        p = h.get(k) or {}
        name = p.get("legalBusinessName") or p.get("name")
        if name:
            return {"name": name, "uei": p.get("ueiSAM") or p.get("uei")}
    return None


def resolve(conn, http, deadline: float, limit: int | None = None) -> int:
    key = api_key()
    if not key:
        return 0
    from psycopg.types.json import Jsonb
    limit = limit if limit is not None else int(os.environ.get("PROCUREMENT_SAM_LIMIT") or 10)
    rows = conn.execute(
        """select id, uei from procurement_suppliers where source = 'usaspending' and match_status = 'ambiguous'
             and match_reason = 'several_parents' and uei is not null order by updated_at limit %s""", (limit,)).fetchall()
    n = 0
    for r in rows:
        if time.monotonic() > deadline:
            break
        try:
            p = parse_entity(http.get(SAM_API, params={"api_key": key, "ueiSAM": r["uei"], "includeSections": "coreData"}).json())
        except Exception as e:  # noqa: BLE001 - the key's quota or one bad answer must not stop the run
            print(f"  sam.gov failed: {type(e).__name__}")   # never the URL: it carries the key
            break
        if p:
            conn.execute("""update procurement_suppliers set parents = %s, parent_name = %s, parent_uei = %s, match_status = 'pending',
                                   updated_at = now() where id = %s""", (Jsonb([p]), p["name"], p["uei"], r["id"]))
            n += 1
    conn.commit()
    return n
