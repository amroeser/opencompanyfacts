"""CLI: .venv/bin/python -m app.shorts [--source FCA,AMF] [--since YYYY-MM-DD]"""
import sys

from app.shorts import _date, run

src = sys.argv[sys.argv.index("--source") + 1].split(",") if "--source" in sys.argv else ["FCA", "AMF"]
since = _date(sys.argv[sys.argv.index("--since") + 1]) if "--since" in sys.argv else None
for k, v in run(src, since).items():
    print(f"  {k}: {v} positions stored")
