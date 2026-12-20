# Build the paper with tectonic (https://tectonic-typesetting.github.io); pdflatex/latexmk are not needed.
#   make          -> build/main.pdf and opencompanyfacts.pdf (the committed copy)
#   make arxiv    -> dist/opencompanyfacts-arxiv.tar.gz (sources + .bbl, as arXiv expects)
#   make figures  -> regenerate the evaluation plots and UI screenshots (web on :3000, API on :8765)
#   make measure  -> re-run all measurements against a local instance (API on :8765, database running)
TECTONIC ?= tectonic
PY ?= ../.venv/bin/python

.PHONY: all arxiv figures measure clean
all: build/main.pdf

build/main.pdf: main.tex references.bib figures/*.tex figures/*.pdf figures/shots/*.png
	mkdir -p build
	$(TECTONIC) --keep-intermediates --outdir build main.tex
	cp build/main.pdf opencompanyfacts.pdf

arxiv: build/main.pdf
	rm -rf dist/src && mkdir -p dist/src/figures/shots
	cp main.tex dist/src/ && cp build/main.bbl dist/src/ && cp figures/*.tex figures/*.pdf dist/src/figures/
	cp figures/shots/*.png dist/src/figures/shots/
	cd dist/src && tar -czf ../opencompanyfacts-arxiv.tar.gz main.tex main.bbl figures
	rm -rf dist/src
	@echo "wrote dist/opencompanyfacts-arxiv.tar.gz"

figures:
	cd .. && $(PY) paper/tools/make_figures.py
	cd .. && node paper/tools/make_figure_shots.mjs

measure:
	cd .. && PYTHONPATH=. nice -n 10 $(PY) paper/tools/measure.py > paper/data/measurements.json
	cd .. && PYTHONPATH=. nice -n 10 $(PY) paper/tools/claim_check_eval.py > paper/data/claim_check_v2.json
	cd .. && PYTHONPATH=. nice -n 10 $(PY) paper/tools/retrieval_eval.py > paper/data/retrieval.json
	cd .. && PYTHONPATH=. nice -n 10 $(PY) paper/tools/resources.py > paper/data/resources.json
	cd .. && CSP="$$($(PY) -c 'from app.sandbox import csp; print(csp())')" node paper/tools/sandbox_check.mjs > paper/data/sandbox_check.json

clean:
	rm -rf build dist
