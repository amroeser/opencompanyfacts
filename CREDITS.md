# Credits

## Author

| | Role |
|---|---|
| **Alexander Maximilian Röser** ([amroeser](https://github.com/amroeser)) | design, code, data pipelines, documentation, maintenance |

Thanks to everyone who reports problems, tests releases or contributes data source adapters.

## Data sources

Open Company Facts ships no data. Each instance collects its own from the sources below. Every row keeps its source, and every export lists each source with its licence in `sources.csv`.

| Source | Licence or terms | Used for |
|---|---|---|
| [SEC EDGAR](https://www.sec.gov/edgar) | US public domain; [SEC fair-access policy](https://www.sec.gov/os/webmaster-faq#developers) | US filings, XBRL company facts, 13F, Form 4, N-PORT |
| [filings.xbrl.org](https://filings.xbrl.org) | free use: "no restrictions on the ways that the data can be used" (terms read on 2026-11-07) | ESEF reports and xBRL-JSON facts |
| [GLEIF](https://www.gleif.org) | CC0 1.0 | LEI records, ISIN-to-LEI files |
| [OpenFIGI](https://www.openfigi.com) | OpenFIGI terms of use | FIGI and ticker mapping |
| [EDINET](https://disclosure2.edinet-fsa.go.jp), Financial Services Agency (Japan) | [Public Data License 1.0](https://www.digital.go.jp/resources/open_data/public_data_license_v1.0) (compatible with CC BY 4.0); credit: "出典：EDINET" / "Source: EDINET", figures standardised by Open Company Facts | annual securities reports of Japanese issuers |
| [OpenDART](https://opendart.fss.or.kr), Financial Supervisory Service (Korea) | OpenDART terms of use (free service, personal key, daily quota) | annual business reports of Korean issuers |
| [Companies House](https://find-and-update.company-information.service.gov.uk) (UK) | Open Government Licence v3.0, Crown copyright | company numbers and accounts filings |
| [European Banking Authority](https://www.eba.europa.eu/risk-and-data-analysis/risk-analysis/eu-wide-transparency-exercise), EU-wide transparency exercise | "Reproduction of all EBA material on this site is authorised, provided the source is acknowledged" ([legal notice](https://www.eba.europa.eu/legal-notice), read on 2026-11-09); credit: "Source: EBA EU-wide transparency exercise" | capital, leverage, NPL ratio and size of EU banks |
| [FDIC BankFind Suite](https://api.fdic.gov/banks) | US public domain | call-report ratios of US insured banks |
| [Wikidata](https://www.wikidata.org) | CC0 1.0 | industry, homepage, company metadata |
| [Wikimedia Commons](https://commons.wikimedia.org) | per file (free licences) | company logos, with attribution |
| ECB, Eurostat, IMF, OECD, World Bank | open data, per series | macro series and reference rates |
| Deutsche Bundesbank | open data | yield curve for the IDW base rate |
| Issuer websites | copyright of the issuer; text and data mining for research (DE: § 60d UrhG) | annual and other reports; text is not redistributed |
| yfinance (Yahoo Finance) or Twelve Data | provider terms; opt-in | share prices; never exported |

**OICS taxonomy:** "Open Industry Classification Standard (OICS) v0.4.0" by FinancialFilings, https://financialfilings.com/oics/, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). It is included unchanged in `app/oics/oics-v0.4.0.json`. The company assignments in Open Company Facts are its own.

**Standards and studies:** The valuation methods follow the published IDW S 1, the DVFA guidelines on valuation in equity research and on financial research, and the KPMG cost of capital study 2024. Open Company Facts implements their methods in its own code and text. It does not include those documents.

**Open Design:** presentation theme B takes colour and font tokens and layout rules from [nexu-io/open-design](https://github.com/nexu-io/open-design) (Apache-2.0, commit de4359c); the list by file is in `NOTICE`.

## Backend (Python)

| Component | Version | Licence |
|---|---|---|
| [FastAPI](https://fastapi.tiangolo.com) | 0.142.4 | MIT |
| [Starlette](https://www.starlette.io) | 1.7.0 | BSD-3-Clause |
| [Uvicorn](https://www.uvicorn.org) | 0.54.0 | BSD-3-Clause |
| [FastMCP](https://gofastmcp.com) | 3.4.11 | Apache-2.0 |
| [psycopg](https://www.psycopg.org) | 3.2.3 | LGPL-3.0 |
| [httpx](https://www.python-httpx.org) | 0.28.1 | BSD-3-Clause |
| [DuckDB](https://duckdb.org) | 1.1.3 | MIT |
| [Apache Arrow (pyarrow)](https://arrow.apache.org) | 25.0.1 | Apache-2.0 |
| [python-pptx](https://github.com/scanny/python-pptx) | 1.0.2 | MIT (brings XlsxWriter, BSD-2-Clause, and Pillow, MIT-CMU) |
| [fastembed](https://github.com/qdrant/fastembed) | 0.9.1 | Apache-2.0 |
| [lxml](https://lxml.de) | 6.1.3 | BSD-3-Clause |
| [Beautiful Soup](https://www.crummy.com/software/BeautifulSoup/) | 4.12.3 | MIT |
| [markdownify](https://github.com/matthewwithanm/python-markdownify) | 0.14.1 | MIT |
| [pdfplumber](https://github.com/jsvine/pdfplumber) | 0.11.9 | MIT |
| [pdfminer.six](https://github.com/pdfminer/pdfminer.six) | 20251230 | MIT |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) | 4.30.0 | Apache-2.0 or BSD-3-Clause (PDFium: BSD-3-Clause) |
| [feedparser](https://github.com/kurtmckee/feedparser) | 6.0.11 | BSD-2-Clause |
| [openpyxl](https://openpyxl.readthedocs.io) | 3.1.5 | MIT |
| [arch](https://github.com/bashtage/arch) | 8.0.0 | NCSA |
| [statsmodels](https://www.statsmodels.org) | 0.15.0 | BSD-3-Clause |
| [prometheus-client](https://github.com/prometheus/client_python) | 0.21.1 | Apache-2.0 |
| [email-validator](https://github.com/JoshData/python-email-validator) | 2.3.0 | Unlicense |
| [cryptography](https://cryptography.io) | 50.0.2 | Apache-2.0 or BSD-3-Clause |
| [anthropic](https://github.com/anthropics/anthropic-sdk-python) | 2.6.0 | Apache-2.0 |
| [yfinance](https://github.com/ranaroussi/yfinance) | 1.8.0 | Apache-2.0 |
| [llama-cpp-python](https://github.com/abetlen/llama-cpp-python) | 0.3.38 | MIT |
| [scikit-learn](https://scikit-learn.org) | 1.9.1 | BSD-3-Clause |
| [HDBSCAN](https://github.com/scikit-learn-contrib/hdbscan) | 0.8.44 | BSD-3-Clause |
| [UMAP](https://github.com/lmcinnes/umap) | 0.6.0 | BSD-3-Clause |
| [PyNNDescent](https://github.com/lmcinnes/pynndescent) | 0.8.0 | BSD-2-Clause |
| [Numba](https://numba.pydata.org), [llvmlite](https://github.com/numba/llvmlite) | 0.68.1, 0.50.0 | BSD-2-Clause (llvmlite bundles LLVM: Apache-2.0 with LLVM exception) |
| [IBM Plex Sans and Plex Serif](https://github.com/IBM/plex), font files in app/report_pdf/fonts | bundled | SIL Open Font License 1.1 (app/report_pdf/fonts/OFL-LICENSE.txt) |

Embedding model: [paraphrase-multilingual-MiniLM-L12-v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2) (Apache-2.0), downloaded on first use.

## Web app (JavaScript)

| Component | Version | Licence |
|---|---|---|
| [React](https://react.dev) | 19.3.1 | MIT |
| [TanStack Start, Router, Query, Table](https://tanstack.com) | 1.169 / 1.170 / 5.107 / 9.3 | MIT |
| [Tailwind CSS](https://tailwindcss.com) | 4.3.5 | MIT |
| [Radix UI](https://www.radix-ui.com) | 1.8.1 | MIT |
| [Nitro](https://nitro.build) | 3.0 beta | MIT |
| [Lucide icons](https://lucide.dev) | 0.577.0 | ISC |
| [cmdk](https://cmdk.paco.me) | 1.1.1 | MIT |
| [react-markdown](https://github.com/remarkjs/react-markdown), [remark-gfm](https://github.com/remarkjs/remark-gfm) | 10.1.0, 4.0.1 | MIT |
| [sonner](https://sonner.emilkowal.ski) | 2.0.8 | MIT |
| [next-themes](https://github.com/pacocoursey/next-themes) | 0.4.6 | MIT |
| [class-variance-authority](https://cva.style) | 0.7.1 | Apache-2.0 |
| [clsx](https://github.com/lukeed/clsx), [tailwind-merge](https://github.com/dcastil/tailwind-merge), [tw-animate-css](https://github.com/Wombosvideo/tw-animate-css) | 2.1.1, 3.7.0, 1.4.0 | MIT |
| [write-excel-file](https://gitlab.com/catamphetamine/write-excel-file) | 4.1.1 | MIT |
| [IBM Plex Sans and Plex Mono](https://github.com/IBM/plex) via Fontsource | 5.3.0 | SIL Open Font License 1.1 |

Some UI primitives started from [shadcn/ui](https://ui.shadcn.com) (MIT) and were adapted.

## Tools for development and testing

These are not part of a running instance.

- [pytest](https://pytest.org) (MIT)
- [Ruff](https://docs.astral.sh/ruff/) (MIT)
- [Biome](https://biomejs.dev) (MIT or Apache-2.0)
- [Playwright](https://playwright.dev) (Apache-2.0) and [axe-core](https://github.com/dequelabs/axe-core) (MPL-2.0)
- [Locust](https://locust.io) (MIT)
- [Matplotlib](https://matplotlib.org) (PSF-based)
- [FFmpeg](https://ffmpeg.org) (LGPL/GPL), for the GIFs in `docs/media`
- [@hey-api/openapi-ts](https://heyapi.dev) and [openapi-python-client](https://github.com/openapi-generators/openapi-python-client) (MIT), for the clients in `sdk/`
- [pgvector/pgvector](https://github.com/pgvector/pgvector) Docker image (PostgreSQL licence)
- GitHub Actions

## SBOM

`tools/sbom.sh` writes CycloneDX software bills of materials for the backend and the web app to `sbom/`.
