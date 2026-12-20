# Open Company Facts developer commands. `make help` lists them.
PY      ?= .venv/bin/python
UV      ?= uv
API_PORT ?= 8765

.DEFAULT_GOAL := help
.PHONY: help setup up up-all down db api sandbox web worker migrate ingest ir facts financials pdf embed exports jobs \
        test test-api test-api-stack test-web lint fmt tokens contrast reqs-sort images gold docs-gen \
        accuracy gate-freeze gate-audit

help: ## list commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

setup: ## create .venv and install backend + web dependencies
	$(UV) venv .venv
	$(UV) pip install --python $(PY) -r requirements-dev.txt
	cd web && npm ci

# ---- run ----
up: ## database only (dev: API and web run on the host)
	docker compose up -d db

up-all: ## everything in containers (db, migrate, api, worker, web)
	docker compose --profile app up -d --build

down: ## stop containers (data volume is kept)
	docker compose --profile app down

api: ## API on http://localhost:$(API_PORT) with reload
	$(PY) -m uvicorn app.main:app --port $(API_PORT) --reload --reload-dir app

sandbox: ## original filings on their own origin, http://localhost:8766 (see app/sandbox.py)
	$(PY) -m uvicorn app.sandbox:app --port 8766

web: ## web dev server on http://localhost:3000
	cd web && npm run dev

worker: ## scheduled jobs in the foreground
	$(PY) -m app.worker

migrate: ## apply app/migrations/*.sql not yet applied
	$(PY) -m app.worker migrate

# ---- data jobs (each idempotent; safe to re-run) ----
ingest: ## ESEF ingest (filings.xbrl.org) + everything after it
	$(PY) -m app.worker once esef
	$(MAKE) jobs

ir: ## German issuer-IR ingest
	$(PY) -m app.worker once ir

facts: ## XBRL facts -> standardised values (slice template)
	$(PY) -m app.worker once facts

financials: ## full statements from ESEF xBRL-JSON and package linkbases, plus PDF tables
	$(PY) -m app.worker once financials
	$(PY) -m app.worker once financials_pdf

pdf: ## PDF -> text with page markers
	$(PY) -m app.worker once pdf

embed: ## embeddings for hybrid search
	$(PY) -m app.worker once embed

exports: ## Parquet + DuckDB snapshot
	$(PY) -m app.worker once exports

jobs: financials facts pdf embed ## all post-ingest jobs (full statements first; legacy facts only fills gaps)

accuracy: ## track record: consensus, guidance and own signals against what happened (docs/methods/accuracy.md)
	$(PY) -m app.worker once accuracy

# ---- release gate (docs/methods/release-gate.md) ----
gate-freeze: ## snapshot of score distributions and cohort rankings (OUT=path, default data/release-gate/snapshot-<date>.json)
	$(PY) -m app.release_gate freeze $(if $(OUT),--out $(OUT),)

gate-audit: ## audit against BASELINE (default: newest snapshot) -> Markdown (OUT=path); STRICT=1 exits 3 on blocking findings
	$(PY) -m app.release_gate audit $(if $(BASELINE),--baseline $(BASELINE),) --out $(or $(OUT),data/release-gate/audit.md) $(if $(STRICT),--strict,)

# ---- quality ----
test: test-api test-web ## all tests

test-api: ## backend tests (needs the dev database)
	$(PY) -m pytest -q tests/api

# Against a running compose stack (make up-all), in a throwaway container on its network: the MCP tests call
# the API over HTTP, and inside a container localhost:8765 is not the API, so OPENCOMPANYFACTS_API points at the
# api service. Read-only use of the stack; nothing is restarted.
STACK_NETWORK ?= $(notdir $(CURDIR))_default
test-api-stack: ## backend tests in a container against the running stack (db + api :8765)
	docker run --rm -u 0 --network $(STACK_NETWORK) -v $(CURDIR):/w -w /w \
	  -e DATABASE_URL="postgresql://opencompanyfacts:$$(grep ^POSTGRES_PASSWORD .env | cut -d= -f2-)@db:5432/opencompanyfacts?gssencmode=disable" \
	  -e OPENCOMPANYFACTS_API=http://api:$(API_PORT) \
	  --entrypoint python opencompanyfacts-api:dev -m pytest -q -p no:cacheprovider -m "not live" tests/api

test-web: ## typecheck, build, Playwright + axe
	cd web && npx tsc --noEmit && npm run build && npx playwright test

lint: ## ruff (backend) + biome (web)
	$(PY) -m ruff check app tools tests
	cd web && npx biome lint src

fmt: ## format backend + web
	$(PY) -m ruff format app tools tests
	cd web && npx biome format --write src

tokens: ## regenerate design tokens (DTCG -> CSS) and check contrast
	python3 tools/tokens.py
	$(MAKE) contrast

contrast: ## WCAG contrast check of light + dark palettes
	python3 tools/contrast.py design/tokens.json
	python3 tools/contrast.py design/tokens.dark.json

gold: ## recall/precision of the extractors on tests/gold, checked against the frozen baseline
	$(PY) tools/gold_eval.py --check

docs-gen: ## regenerate docs/sources.md and the counts in README and docs (from the code)
	$(PY) tools/source_inventory.py
	$(PY) tools/inventory_facts.py

reqs-sort: ## sort requirements.txt (keeps the header comment)
	@{ head -1 requirements.txt; tail -n +2 requirements.txt | grep -v '^\s*$$' | sort -fu; } > requirements.txt.tmp && mv requirements.txt.tmp requirements.txt

images: ## build container images
	docker build -f docker/api.Dockerfile -t opencompanyfacts-api:dev .
	docker build -f docker/web.Dockerfile -t opencompanyfacts-web:dev .
