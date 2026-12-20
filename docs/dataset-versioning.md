# Dataset versioning and citation

1. `python -m app.exports` writes a snapshot to `data/exports/<date>/` (Parquet per table, `opencompanyfacts.duckdb`, `manifest.json` with rows and sha256, `sources.csv`, `LICENSE.txt`). Restricted data is excluded (ADR-0007).
2. `python tools/dataset_release.py` verifies every checksum and writes `release.json` with a **release id** (`opencompanyfacts-data-<date>-<hash>`), the schema hash, applied migrations, financial mapping versions and source licences. It also sets `.zenodo.json` → `version`.
3. To mint a DOI, deposit the snapshot folder on Zenodo with `.zenodo.json` as metadata (or connect the repository's releases to Zenodo).
4. In papers, cite the software (`CITATION.cff`), the dataset release id/DOI, and the original sources from `sources.csv`.

Reproducing numbers: standardised values are point-in-time (`known_from`/`known_to`) and carry their mapping version (ADR-0011); a release pins both, so the same query on the same release returns the same values.
