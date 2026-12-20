#!/usr/bin/env bash
# CycloneDX SBOMs for the Python backend and the web app -> sbom/
#   tools/sbom.sh
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p sbom
uvx --from cyclonedx-bom==5.1.1 cyclonedx-py requirements requirements.txt -o sbom/backend.cdx.json --of JSON
# --ignore-npm-errors: `npm ls` reports unstorage's *optional* peer lru-cache@^11 as invalid because babel's
# lru-cache@5 is hoisted next to it. Nothing is missing at runtime; every installed package is still listed.
(cd web && npx -y @cyclonedx/cyclonedx-npm@2.1.0 --ignore-npm-errors --output-file ../sbom/web.cdx.json --omit dev)
echo "SBOMs written to sbom/"
