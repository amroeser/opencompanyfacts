"""MCP tool canary from a checkout: calls every MCP tool with example arguments and checks its output schema.

    .venv/bin/python tools/mcp_canary.py                          # in process, REST calls go to OPENCOMPANYFACTS_API
    .venv/bin/python tools/mcp_canary.py --url http://localhost:8765/mcp
    .venv/bin/python tools/mcp_canary.py --tool get_financials --json

The logic lives in app/mcp_canary.py (the worker runs it daily as job mcp_canary, which the image can import);
this file only puts the repository on the path.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.mcp_canary import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
