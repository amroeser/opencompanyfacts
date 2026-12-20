# Contributing

Thank you for helping. Open Company Facts is a teaching and research project; contributions from students and researchers are welcome.

## Before you start

- Read `README.md` (run instructions), `docs/ARCHITECTURE.md` (design) and `docs/adr/` (decisions and their reasons).
- Data sources must allow the use you add: check terms of use and robots.txt, never bypass bot protection or CAPTCHAs, store only what the terms permit, and record the licence in the `sources` table (see ADR-0004/0005/0007). A new host also goes into `app/source_targets.json` (what the job reads) and `app/source_terms.json` (licence and conditions); `make docs-gen` regenerates [docs/sources.md](docs/sources.md) and the counts in the docs, and CI fails on a host that is not listed. A change to an extractor is measured with `make gold` (docs/methods/gold-sets.md).
- Copy is our own: never paste code, text or assets from other products (clean room, ADR-0008).

## Development

```bash
make setup        # Python venv + web dependencies
make up           # Postgres (Docker)
make api          # API on :8765
make web          # web on :3000
make test         # pytest + Playwright
make lint         # ruff + tsc
```

## Pull requests

- One topic per pull request; describe what and why, link the issue.
- Tests: add or update pytest (API) and Playwright (web) tests; accessibility checks (axe, WCAG 2.2 AA) must stay green.
- Migrations: add a new numbered file in `app/migrations/`, make it idempotent where possible, never edit an applied migration.
- Financial mappings: change `MAPPING_VERSION` when mappings change, so values stay reproducible (point-in-time, ADR-0011).
- Dependencies: pin exact versions; the security workflow must pass.
- Licence: contributions are accepted under the [Contributor Licence Agreement](CLA.md), so the project can stay AGPL-3.0 and still offer commercial licences ([COMMERCIAL.md](COMMERCIAL.md)). Write "I agree to CLA.md" in the pull request and sign your commits off (`git commit -s`, Developer Certificate of Origin).

## Reporting data errors

Use the "Report missing filing" button or open an issue with the company, filing, page and the value you expected. Never correct values silently: fixes go through mapping/extraction changes with a new version.
