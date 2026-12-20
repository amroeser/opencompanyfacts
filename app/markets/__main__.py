"""Command line for app.markets (see the module docstring of app.markets for the commands)."""
from __future__ import annotations

import json
import sys

from app.core.source_keys import get_key
from app.db import connect


def _opt(args: list[str], name: str, cast=int, default=None):
    if name in args:
        return cast(args[args.index(name) + 1])
    for a in args:
        if a.startswith(name + "="):
            return cast(a.split("=", 1)[1])
    return default


def status() -> dict:
    from app.markets import coverage
    keys = {k: bool(get_key(k)) for k in ("EDINET_API_KEY", "OPENDART_API_KEY", "COMPANIES_HOUSE_API_KEY")}
    with connect() as conn:
        cov = [{**r, "latest": r["latest"].isoformat() if r["latest"] else None} for r in coverage(conn)]
    return {"keys_set": keys, "coverage": cov}


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "status"
    codes = _opt(args, "--codes", lambda s: [c.strip() for c in s.split(",") if c.strip()])
    limit = _opt(args, "--limit")
    if cmd == "status":
        out = status()
    elif cmd == "edinet":
        from app.markets import edinet
        out = edinet.run(limit=limit, days=_opt(args, "--days", default=400), codes=codes)
    elif cmd == "opendart":
        from app.markets import opendart
        out = opendart.run(limit=limit, years=_opt(args, "--years", default=3), codes=codes)
    elif cmd == "uk":
        from app.markets import uk
        sub = args[1] if len(args) > 1 else "gaps"
        out = (uk.link(limit=limit) if sub == "link" else uk.accounts(limit=limit, include_covered="--all" in args)
               if sub == "accounts" else uk.gaps())
    elif cmd == "all":  # worker job: every market whose key is set; the UK company numbers need no key
        from app.markets import edinet, opendart, uk
        out = {"uk_link": uk.link(limit=limit or 300), "edinet": edinet.run(limit=limit, days=30),
               "opendart": opendart.run(limit=limit, years=1), "uk_accounts": uk.accounts(limit=limit or 50)}
    else:
        print(__doc__)
        print("commands: status | edinet | opendart | uk [link|gaps|accounts] | all")
        sys.exit(2)
    print(json.dumps(out, indent=2, default=str, ensure_ascii=False))


if __name__ == "__main__":
    main()
