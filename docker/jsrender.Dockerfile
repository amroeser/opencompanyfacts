# Optional JavaScript-rendering job (app/jsrender): the API image plus Playwright and Chromium's headless shell.
# Not part of the default stack: compose starts it only as a one-off job (profile "jsrender"); see app/jsrender/__init__.py.
#   docker build -f docker/jsrender.Dockerfile -t opencompanyfacts-jsrender:dev .      (after the API image is built)
ARG API_IMAGE=opencompanyfacts-api:dev
FROM ${API_IMAGE}

USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# pip only for this install (the API image ships without pip/uv); removed again afterwards. --only-shell: the headless
# shell (no full Chromium UI build), about half the disk and memory of the full browser
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1     && /usr/local/bin/python -m ensurepip \
    && /usr/local/bin/python -m pip install --no-cache-dir uv==0.13.7 \
    && /usr/local/bin/python -m uv pip install --python /opt/venv/bin/python playwright==1.65.3 \
    && /opt/venv/bin/playwright install --with-deps --only-shell chromium \
    && /usr/local/bin/python -m pip uninstall -y uv pip \
    && rm -rf /var/lib/apt/lists/* /root/.cache \
    && chmod -R a+rX /ms-playwright
COPY --chown=app:app app/ app/
USER app
# one run: render the pages that are due, store the results, exit (no server, nothing runs between jobs)
CMD ["python", "-m", "app.jsrender"]
