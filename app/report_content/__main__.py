"""python -m app.report_content SLUG [--out FILE]   the content object as JSON; reads only, no AI"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load(conn, key: str, options: dict | None = None) -> dict:
    from app.qualitative.attach import attach
    from app.report_content import build
    from app.report_pdf import data
    o = options or {}
    m = attach(conn, data.build(conn, key, overrides=o.get("overrides"), probabilities=o.get("probabilities"), planning_rows=o.get("planning")), o)
    return m["content"] if m.get("content") else build(m)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m app.report_content")
    p.add_argument("company")
    p.add_argument("--out", type=Path)
    a = p.parse_args(argv)
    from app.db import connect
    with connect() as conn:
        text = json.dumps(load(conn, a.company), ensure_ascii=False, indent=1, default=str)
    if a.out:
        a.out.write_text(text, "utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
