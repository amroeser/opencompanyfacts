# Running your own Open Company Facts

Open Company Facts is self-hosted only. There is no central service. Whoever runs an instance is its operator and makes the requests to the data sources. This page lists what an operator has to set, what the instance stores and what it sends out.

## Wikidata items from the dump

New companies without an index article get their Wikidata item (and with it website, logo and industry) from the official dump. Run `nice python -m app.worker once wikidata_dump` a few times a year, at night: it streams about 44 GB and uses one core for about six hours. Nothing is stored on disk.

## Before the first start

1. Copy `.env.example` to `.env`. Never commit `.env`.
2. Set `SEC_USER_AGENT` to `"<project name> <your contact address>"`. The SEC fair-access policy asks every automated client for a contact. The same value is used when the viewer fetches an original document from the SEC or filings.xbrl.org.
3. Set `ADMIN_TOKEN` and `API_KEY_PEPPER` to long random values, for example `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
4. If you will save AI keys in the settings page, set `OPENCOMPANYFACTS_SECRET_KEY`. Saved keys are encrypted with it. Without it, the instance does not store keys.
5. If the web app runs on a host name other than `localhost`, set `CORS_ORIGINS`, `WEB_BASE_URL`, `VITE_API_URL` and `SANDBOX_ORIGIN`. The sandbox must be a different origin from the web app, either another host name or another port. It serves original filings under a strict content security policy.
6. Start the stack: `docker compose --profile app up -d`. Migrations run in the `migrate` service on every start.

## Data-source keys

Keys, contacts and opt-in switches for external sources (SEC contact, OpenFIGI, price provider, Reddit, licensed analyst data and others) are listed under *Settings › Data sources & API keys* (`/settings/data-sources`). The page needs the `ADMIN_TOKEN`.

- **Status:** each key shows whether it is saved on the page, comes from the environment, or is missing.
- **Saving:** a value saved on the page is encrypted with `OPENCOMPANYFACTS_SECRET_KEY` and wins over the environment variable of the same name. It is never shown again, written to logs or the audit trail, exported, or passed to AI tools.
- **Env-only mode:** without `OPENCOMPANYFACTS_SECRET_KEY` the page cannot store values; set the variables in `.env` instead.
- **Tests:** where a source offers a cheap check, *Test* verifies the key against it.
- **Adding a key:** append an entry to `app/source_keys.yaml` and read the value in code with `app.core.source_keys.get_key("NAME")`.
- **Markets outside the EU and US:** Japan (`EDINET_API_KEY`), Korea (`OPENDART_API_KEY`) and the UK (`COMPANIES_HOUSE_API_KEY`) each need a free personal key from the register. Without it the daily `markets` job skips that market. `python -m app.markets status` shows which keys are set and what each market holds.

## What the instance stores

| data | where | how long |
| --- | --- | --- |
| filings, texts, financial values, scores | Postgres, `data/objects/` | until you delete them |
| prices (opt-in) | `price_bars`, `market_metrics` | until you delete them; never in exports |
| API keys | `api_keys` (only a peppered hash, the key is shown once) | until revoked and deleted |
| API usage | `api_usage`: per key and day, route counts; no IP addresses | 400 days |
| admin audit | `api_audit_log`: key and webhook changes | 365 days |
| MCP audit | `mcp_audit`: tool, outcome, duration; client address for anonymous calls | 90 days |
| webhook delivery log | `webhook_attempts` | 90 days |
| AI settings | `ai_settings`, `ai_user_credentials` (encrypted) | until changed |
| data-source keys | `source_keys` (encrypted) | until changed or removed |
| risk profile (`/profile`) | the visitor's browser only | the browser's storage |

The nightly `retention` job (`app/retention.py`, 04:30) deletes old log rows. Change the periods with the `*_RETENTION_DAYS` variables.

## What the instance sends out

- **Ingest jobs** fetch only from the official sources listed in the README. They use the configured user agent, throttle their requests and respect `robots.txt`.
- **The web app** loads no third-party scripts, fonts, analytics or trackers. There is no telemetry.
- **Pages that build their lists with JavaScript (optional).** Some issuers fill their lists of voting-rights notifications, managers' transactions, press releases or analyst consensus by script. To read them, build the rendering image once (`docker build -f docker/jsrender.Dockerfile -t opencompanyfacts-jsrender:dev .` after the API image), set `JSRENDER=1` in `.env` (the worker's jobs then ask for renderings) and run `docker compose --profile jsrender run --rm jsrender` from the host's scheduler, e.g. nightly at 00:05. Each run renders the due pages in headless Chromium, stores the DOM in `rendered_pages` and exits; no browser runs in between. It honours `robots.txt` for every request the page makes, keeps at least 5 s between page and data requests per host, loads no images, styles, trackers or EQS widgets (EQS's terms forbid storing their content), and stops at any 401/403/429 or challenge page. Without the flag or the image nothing changes.
- **AI features are off by default.** When you configure a provider, the report pipeline sends the selected filing excerpts and figures to that provider. Local models (Ollama, LM Studio) keep everything on your machine.
- **Claude Code subscription** (`OPENCOMPANYFACTS_ALLOW_CLAUDE_CODE=1`) is for single-owner instances only. The token is passed only to the official `claude` CLI and never to the browser. Do not enable it on an instance that other people use.

## Licences you take on as operator

- **Prices** come from yfinance (personal and educational use under Yahoo's terms) or Twelve Data with your own key. Do not publish an instance that shows them to the public without checking the provider's terms.
- **Issuer-website documents** (German and EU annual reports) are kept for research. Their text is never part of the public bulk export. Bulk downloads that include it need `OPENCOMPANYFACTS_LOCAL_RESEARCH=1` and are labelled "local research use only".
- **OICS taxonomy:** CC BY 4.0. Keep the credit in `NOTICE` and in the API responses.
- **EDINET (Japan):** content under the Public Data License 1.0. Credit "Source: EDINET" wherever you show or export the figures, and say that they were standardised. Use the API only; EDINET forbids scraping its website.
- **OpenDART (Korea):** the key is personal, and the daily quota applies to it. Do not share the key between instances.

## Users and deletion

Open Company Facts has no sign-up and no passwords. Readers stay anonymous. API keys are issued by the operator, either with `POST /v1/admin/keys` and the `ADMIN_TOKEN` as a bearer token, or on the key management page (`/account/keys`). That page asks for the same `ADMIN_TOKEN`, keeps it only in the browser tab's session storage, and sends it only to the instance's own API. Key holders paste their key on `/account` to see their usage; they cannot issue keys themselves.

To revoke a key, call `DELETE /v1/admin/keys/{id}` or `POST /v1/admin/keys/{id}/revoke`. The key stops working, and its record stays for the audit trail.

To erase a key holder, call `DELETE /v1/admin/keys/{id}?purge=true`. This removes the key, its usage rows and its MCP audit rows. If it was the holder's last key, it also removes the holder with their e-mail address, saved searches, watchlist, stored AI credentials and missing-filing reports. The admin audit only records that an erasure happened, without any personal data. Erasure cannot be undone.

## Personal data in the filings

Some filing data names natural persons. Insider transactions (`insider_transactions.person_name`, `person_cik`) come from SEC Form 3/4/5. Institutional managers (`managers_13f.name`) come from Form 13F, and a few of them are individuals. Fund holdings (`funds`, `fund_holdings`) come from Form N-PORT. All of these are public, mandatory SEC filings. Annual-report text and tables (`filing_chunks`, `doc_tables`) also name board members, as published by the issuer.

Net short positions (`short_positions.holder_name`) come from the AMF and FCA registers (EU and UK Short Selling Regulation, Art. 6: positions of 0.5 % or more are published with the holder's name). Holders are almost always firms; where a natural person appears, the same rules apply. To remove one holder, record the request and delete the rows; the daily import (`python -m app.shorts`) skips every name in `short_position_erasures`:

```sql
insert into short_position_erasures (holder_name, note) values ('<name as published>', 'erasure request <date>');
delete from short_positions where holder_name = '<name as published>';
```

The people view (`company_people`, served by `/v1/companies/{key}/people`) collects officers and board members from three sources: SEC Forms 3/4/5 (reporting owners who are directors or officers), the annual report text (names next to a board role), and Wikidata (chief executive, chair and board members, CC0). Each row keeps its source, and the table is not part of the public bulk export. `filing_signals` keeps the audit firm named in each annual report and any going-concern sentence; it is not exported either.

An operator processes this data for research and teaching under legitimate interest (GDPR Art. 6(1)(f)). The operator is the controller and must honour objection and erasure requests (Art. 17, 21). The test fixture in `tests/fixtures/` holds no names of natural persons: insiders appear as "Insider 1", "Insider 2", … and individual 13F filers as "Manager <CIK>".

To act on a request about one person, find their rows first:

```sql
select distinct person_name, person_cik from insider_transactions where person_name ilike '%surname%';
select cik, name from managers_13f where name ilike '%surname%';
```

Then pseudonymise the insider rows in place. The insider import skips rows it already has (`on conflict (source_row) do nothing`), so this survives later imports:

```sql
update insider_transactions set person_name = 'Insider (erased)', person_cik = null where person_cik = '<cik>';
```

Deleting them instead (`delete from insider_transactions where person_cik = '<cik>'`) also works, but re-importing the same quarter adds them again. For an individual 13F filer, delete their holdings and the manager row: `delete from holdings_13f where manager_cik = '<cik>'; delete from managers_13f where cik = '<cik>';`. The 13F import rewrites holdings and manager names for each quarter it loads, so repeat this after re-importing a quarter that person filed. Names inside report text are the issuer's publication; remove the filing's text (`filing_chunks`, `doc_tables`, the files under `data/objects/`) only if a request covers it. For the people view, record the erasure and delete the rows:

```sql
select id, person_name, role, source_kind from company_people where person_name ilike '%surname%';
insert into people_erasures (person_key, company_id, note) values ('<person_key>', null, 'request of <date>');
delete from company_people where person_key = '<person_key>';
```

`people_erasures` stops the nightly `people` job from adding the person again from any source (set `company_id` to limit it to one company). Also pseudonymise the person's insider rows as above, because they are the SEC source of the people view. Record what you did. The public bulk export reads from these tables, so the next export reflects the change.

## Backups and updates

- **Backups:** `tools/backup.sh` writes a Postgres dump and a checksum manifest of `data/objects/`. Restore with `tools/restore.sh <backup_dir>`. Back up `data/objects/` itself with your file-level backup tool.
- **Updates:** pull the new release, then `docker compose --profile app up -d --build`. The `migrate` service applies new migrations once each.