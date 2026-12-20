# Open Company Facts API + worker image (FastAPI, ingest jobs). Build from the repository root:
#   docker build -f docker/api.Dockerfile -t opencompanyfacts-api .
FROM python:3.13.18-slim-trixie AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH

# security updates of the base image's Debian packages (the scan fails on fixed HIGH/CRITICAL advisories)
RUN apt-get update && apt-get -y upgrade && rm -rf /var/lib/apt/lists/*

# uv from PyPI (pinned); avoids a registry login for ghcr.io. Removed again after the install below.
RUN pip install --no-cache-dir uv==0.13.7

# dependencies first (cached layer)
COPY requirements.txt /tmp/requirements.txt
# uv and the system pip are removed afterwards: the app runs from /opt/venv, and pip's vendored copies of
# msgpack, urllib3 and setuptools would otherwise ship unpatched
# llama-cpp-python: prebuilt CPU wheels from the project's own index (PyPI has only the source, which needs a compiler)
RUN uv venv /opt/venv && uv pip install --python /opt/venv/bin/python -r /tmp/requirements.txt \
        --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --index-strategy first-index \
    && /usr/local/bin/pip uninstall -y uv && /usr/local/bin/python -m pip uninstall -y pip

# non-root user; data/ holds originals, Markdown and exports (mounted as a volume in compose)
RUN groupadd --system --gid 10001 app && useradd --system --uid 10001 --gid app --home /srv/app app \
    && mkdir -p /srv/app/data && chown -R app:app /srv/app
WORKDIR /srv/app

COPY --chown=app:app app/ app/
COPY --chown=app:app db/schema.sql db/schema.sql
# method notes, served as /v1/methods/{name}.md and in /llms-full.txt (app/routers/agent_discovery.py)
COPY --chown=app:app docs/methods docs/methods

# Claude Code CLI for the "Claude Code (subscription)" AI provider (app/ai/claude_code.py): Anthropic's official native
# installer, pinned version, installed for the user app into /srv/app/.local/bin (no npm). curl is needed only for the
# download and removed again. The CLI never updates itself inside the image: a new version comes with a new build.
ARG CLAUDE_CODE_VERSION=2.1.336
ENV DISABLE_AUTOUPDATER=1 \
    PATH=/srv/app/.local/bin:$PATH
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && su app -s /bin/bash -c "curl -fsSL https://claude.ai/install.sh | bash -s ${CLAUDE_CODE_VERSION}" \
    && rm -rf /srv/app/.claude/downloads \
    && apt-get purge -y curl && apt-get autoremove -y && rm -rf /var/lib/apt/lists/* \
    && /srv/app/.local/bin/claude --version | grep -q "^${CLAUDE_CODE_VERSION} "

# glibc creates up to 8 malloc arenas per core for the API's thread pool; 2 keep the RSS down at no measurable cost
ENV MALLOC_ARENA_MAX=2

USER app
EXPOSE 8765

# bash /dev/tcp instead of a Python interpreter per probe (~0.3 CPU-s each), /readyz (select 1) instead of /v1/stats
# (five counts over the filings table): the old probe cost ~0.5 CPU-s every 15 s
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=5 \
  CMD ["bash", "-c", "exec 3<>/dev/tcp/127.0.0.1/8765 && printf 'GET /readyz HTTP/1.0\\r\\nHost: localhost\\r\\n\\r\\n' >&3 && read -r -t 4 status <&3 && [[ $status == *' 200 '* ]]"]

# default: the API. The worker uses the same image with `python -m app.worker`.
# One process: the API idles at ~0.5 % CPU and its routes are sync (thread pool), so a second process only doubled the
# memory (each held its own imports and, after a semantic search, its own ~0.4 GB embedding model). UVICORN_WORKERS raises it.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port 8765 --proxy-headers --workers ${UVICORN_WORKERS:-1}"]
