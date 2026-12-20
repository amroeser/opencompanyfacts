# ADR-0009: MCP server as a read-only, citing interface for AI assistants

- Status: accepted
- Date: 2026-11-07

## Context
Students use AI assistants (Claude, ChatGPT, local models). Answers must be traceable to filings.

## Decision
A FastMCP 2 server, mounted at `/mcp` (streamable HTTP) and runnable over stdio, exposes read-only tools (company search, identifiers, filings, passage search, filing text, financials, XBRL facts, comparisons, cash-flow analysis, DCF). Every result carries citations (filing id, viewer URL, page or character offset). Filing text is wrapped as untrusted document content to reduce prompt-injection risk. Long-running or network calls inside the API process are async to avoid self-call deadlocks.

## Consequences
Bring-your-own-model; no LLM costs for the host. Authentication, rate limits and tool versioning are added in build plan v4 (enterprise MCP).
