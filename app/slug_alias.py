"""Company slugs: how they are made, and old addresses that keep working.

Slugs of new companies are the name written in ASCII (app.core.translit: 'Deutsche Börse AG' -> 'deutsche-boerse-ag',
'Łódź' -> 'lodz'); before, every letter outside a-z became a hyphen ('deutsche-b-rse-ag').

Old addresses keep working in two ways:
- slug_aliases: a slug a company had before (the rename rule below writes it). /v1/companies/<old>/... answers 301
  with the same path under the current slug (query string kept); _company_id accepts it as well.
- names: a slug that names no company is matched against the company names written as slugs ('Allianz SE' ->
  'allianz-se'); when exactly one company fits, the request goes on with its current slug (path rewrite).

Rename rule (python -m app.slug_alias reslug, daily in the worker): a company whose slug is exactly the old spelling of
its name gets the ASCII spelling when no other company or alias holds it; the old slug becomes an alias.
"""
from __future__ import annotations

import re
import sys
import time

from app.core.translit import ascii_fold
from app.db import connect

_PATH = re.compile(r"^/v1/companies/([a-z0-9][a-z0-9-]*)(/.*)?$")
_UUID = re.compile(r"^[0-9a-f]{8}-")
_cache: dict[str, tuple[float, str | None]] = {}
_alias_cache: dict[str, tuple[float, str | None]] = {}
TTL = 600
MAX_LEN = 80


def slugify(s: str | None) -> str:
    """'Allianz SE' -> 'allianz-se': the old spelling (letters outside a-z become hyphens). Pure."""
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")


legacy_slug = slugify


def company_slug(name: str | None) -> str:
    """The slug of a new company: its name in ASCII ('Deutsche Börse AG' -> 'deutsche-boerse-ag'), at most 80
    characters. Pure."""
    return re.sub(r"[^a-z0-9]+", "-", ascii_fold(name or "").lower()).strip("-")[:MAX_LEN].strip("-")


def alias_target(key: str) -> str | None:
    """The current slug of a company that had this slug before (slug_aliases), else None."""
    hit = _alias_cache.get(key)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    with connect() as conn:
        r = conn.execute("""select c.slug from slug_aliases a join companies c on c.id = a.company_id
                            where a.slug = %s and c.slug <> a.slug""", (key,)).fetchone() if _has_aliases(conn) else None
    out = r["slug"] if r else None
    _alias_cache[key] = (time.monotonic(), out)
    return out


_aliases_table: bool | None = None


def _has_aliases(conn) -> bool:
    global _aliases_table
    if _aliases_table is None:
        _aliases_table = bool(conn.execute("select to_regclass('slug_aliases') is not null as x").fetchone()["x"])
    return _aliases_table


def current(key: str) -> str | None:
    """The current slug for an old one, or None when the key is a slug already or fits no single company."""
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < TTL:
        return hit[1]
    with connect() as conn:
        if conn.execute("select 1 from companies where slug = %s", (key,)).fetchone():
            out = None
        else:
            rows = conn.execute(
                """select distinct slug from companies where merged_into_id is null and (
                     trim(both '-' from regexp_replace(lower(legal_name), '[^a-z0-9]+', '-', 'g')) = %(k)s
                     or trim(both '-' from regexp_replace(lower(name), '[^a-z0-9]+', '-', 'g')) = %(k)s) limit 2""",
                {"k": key}).fetchall()
            out = rows[0]["slug"] if len(rows) == 1 else None
    _cache[key] = (time.monotonic(), out)
    return out


def reslug(conn, limit: int = 5000, dry_run: bool = False, company_ids: list[str] | None = None) -> dict:
    """The rename rule: companies whose slug is the old spelling of their name and whose name has letters the old
    spelling lost get the ASCII slug; the old one is kept in slug_aliases (301). Skipped when the new slug is taken.
    Commits."""
    rows = conn.execute(
        r"""select id::text, slug, name from companies
            where merged_into_id is null and name ~ '[^\x01-\x7f]'
              and slug = trim(both '-' from regexp_replace(lower(name), '[^a-z0-9]+', '-', 'g'))
              and (%s::uuid[] is null or id = any(%s::uuid[]))
            order by name limit %s""", (company_ids, company_ids, limit)).fetchall()
    stats = {"candidates": len(rows), "renamed": 0, "taken": 0, "same": 0}
    for r in rows:
        new = company_slug(r["name"])
        if not new or new == r["slug"]:
            stats["same"] += 1
            continue
        taken = conn.execute("""select 1 from companies where slug = %s union all
                                select 1 from slug_aliases where slug = %s""", (new, new)).fetchone()
        if taken:
            stats["taken"] += 1
            continue
        if not dry_run:
            conn.execute("""insert into slug_aliases (slug, company_id, reason) values (%s, %s, 'transliteration')
                            on conflict (slug) do update set company_id = excluded.company_id""", (r["slug"], r["id"]))
            conn.execute("update companies set slug = %s where id = %s", (new, r["id"]))
            conn.commit()
        stats["renamed"] += 1
    return stats


class Middleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            m = _PATH.match(scope.get("path", ""))
            if m and m.group(1) not in ("autocomplete",) and not _UUID.match(m.group(1)):
                import anyio
                moved = await anyio.to_thread.run_sync(alias_target, m.group(1))
                if moved:   # a slug the company had before: a permanent redirect to the same resource
                    from urllib.parse import quote
                    qs = scope.get("query_string", b"").decode("latin-1")
                    loc = quote(f"/v1/companies/{moved}{m.group(2) or ''}", safe="/:@!$&'()*+,;=-._~%") + (f"?{qs}" if qs else "")
                    await send({"type": "http.response.start", "status": 301,
                                "headers": [(b"location", loc.encode("ascii", "replace")), (b"content-length", b"0"),
                                            (b"cache-control", b"public, max-age=86400")]})
                    await send({"type": "http.response.body", "body": b""})
                    return
                new = await anyio.to_thread.run_sync(current, m.group(1))
                if new:
                    scope = {**scope, "path": f"/v1/companies/{new}{m.group(2) or ''}", "raw_path": None}
                    scope.pop("raw_path")
        await self.app(scope, receive, send)


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "reslug":
        print("usage: python -m app.slug_alias reslug [--dry-run]", file=sys.stderr)
        return 2
    with connect() as conn:
        print(reslug(conn, dry_run="--dry-run" in argv))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
