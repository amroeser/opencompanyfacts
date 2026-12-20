# ADR-0012: Research data governance — versioned datasets, citations, backups

- Status: accepted
- Date: 2026-11-07

## Context
Results from opencompanyfacts data must be reproducible and citable.

## Decision
- Dataset releases: each export snapshot gets a release manifest (`tools/dataset_release.py`) with a release id, schema hash, mapping versions, source list, row counts and sha256 per file; `.zenodo.json` holds metadata for DOI minting of releases.
- Software citation via `CITATION.cff`; data citations via `sources.csv` in every export.
- Backups: `tools/backup.sh` (pg_dump custom format + data/objects manifest), `tools/restore.sh` with verification.
- Supply chain: pinned dependencies, Renovate for updates, pip-audit/npm audit/Trivy/CodeQL in CI, CycloneDX SBOMs (`tools/sbom.sh`).

## Consequences
Releases can be referenced in papers; restoring an instance is documented and tested.
