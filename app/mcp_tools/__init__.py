"""Enterprise layer for the Open Company Facts MCP server.

- security.py  authentication (API key / bearer), per-identity rate limits and daily quotas, audit log
- common.py    shared envelope, cursor pagination, structured errors, keyed HTTP calls to the REST API
- data.py      the v1.1 data tools (screener, scores, market, ownership, regulation, KPIs, ESG, macro, calendar, OICS,
               fair value) registered via `register(mcp)`
"""
