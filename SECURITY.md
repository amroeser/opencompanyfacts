# Security policy

## Supported versions

Only the latest release on the default branch receives security fixes while the project is a research prototype.

## Reporting a vulnerability

Please do **not** open a public issue for security problems. While the repository is private, contact the maintainer directly on GitHub ([@amroeser](https://github.com/amroeser)). Once it is public, use GitHub's private vulnerability reporting (repository → Security → Report a vulnerability). Include:

- affected component (API, worker, web, MCP server, Docker images), version or commit
- steps to reproduce, impact, and any proof of concept
- whether the issue is already public

We acknowledge reports within 5 working days, agree on a disclosure date (default 90 days) and credit reporters unless they prefer otherwise.

## Scope and known design decisions

- Filing originals are untrusted HTML/XHTML/PDF. They are never rendered on the application origin (ADR-0005); report any path that executes or renders them inline.
- API keys are stored hashed; secrets must never appear in logs or exports. `.env` is excluded from Docker images (`.dockerignore`) and from git (`.gitignore`).
- Third-party data with restrictive terms (prices, news headlines, factors) is excluded from exports (`app/exports.py`, ADR-0007); a leak of such data into exports counts as a security/compliance issue.
- Automated retrieval respects robots.txt and never bypasses bot protection or CAPTCHAs (ADR-0004, ADR-0005). Report any adapter that does.

## Hardening checklist for operators

- Set real contact addresses in `SEC_USER_AGENT` / `WIKIMEDIA_USER_AGENT` before running ingest.
- Change `POSTGRES_PASSWORD`; never expose Postgres publicly (compose binds to 127.0.0.1).
- Put the API and web behind TLS (reverse proxy), set CORS origins explicitly for production.
- Run `tools/backup.sh` on a schedule and test `tools/restore.sh`.
- Keep the security workflow (`.github/workflows/security.yml`) green: pip-audit, npm audit, Trivy, CodeQL.
