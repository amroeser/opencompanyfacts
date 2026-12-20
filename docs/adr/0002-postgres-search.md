# ADR-0002: Postgres-only search (full-text + pgvector, hybrid)

- Status: accepted
- Date: 2026-11-07

## Context
Students search passages across tens of thousands of reports in several languages and need page-level citations.

## Decision
Chunks live in `filing_chunks` with `tsvector` (English and simple configs) and pgvector embeddings from a local multilingual model (paraphrase-multilingual-MiniLM-L12-v2 via fastembed, 384 dimensions). `/v1/search` fuses full-text and vector candidates with reciprocal rank fusion. A BM25 extension is deferred until the licence question (ADR on licence, A1/A11) is settled.

## Consequences
No extra search service; good enough to ~10 M chunks; embeddings run on CPU without API costs. Ranking quality below a dedicated BM25 engine until the extension lands.

## Alternatives considered
Elasticsearch/OpenSearch (another service), hosted embedding APIs (cost, data leaves the institution), ParadeDB pg_search (AGPL).
