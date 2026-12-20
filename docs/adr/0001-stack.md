# ADR-0001: Python backend, TanStack Start frontend, one Postgres

- Status: accepted
- Date: 2026-11-07

## Context
The platform ingests and analyses filings (PDF, iXBRL, XBRL facts) and serves a web app, a REST API and an MCP server. Contributors are mostly students and researchers who work in Python.

## Decision
- Backend in Python 3.13 (FastAPI, psycopg, uv-managed venv). Ingest, XBRL, PDF and RAG tooling exist only in Python.
- Frontend: TanStack Start (React 19, Vite, SSR) with TanStack Router/Query/Table and shadcn/ui on Tailwind v4; design tokens in W3C DTCG format with OKLCH.
- One database: Postgres 16 with pgvector and pg_trgm. One API process, one worker process, one web process. No microservices.

## Consequences
- Simple self-hosting (`docker compose up`); Python contributors can work on everything except the UI.
- Two languages (Python, TypeScript); the API contract is the OpenAPI schema.

## Alternatives considered
Next.js (heavier, Vercel-oriented), Jinja + HTMX (first prototype; dropped for interactive financial UIs), microservices with Elasticsearch/Redis (operational burden for universities).
