-- Fingerprint per filing and PDF extractor (app.financials_pdf.state): unchanged reports are not read again.
-- A new, empty table: no lock on existing tables beyond the foreign key's brief one on filings.
create table if not exists pdf_extract_state (
  filing_id uuid not null references filings(id) on delete cascade,
  extractor text not null,                 -- 'statements' (app.financials_pdf.run), 'segments' (app.financials_pdf.segments)
  fingerprint text not null,               -- sha256 of document, page map, parser code, mapping version, ...
  keys text[] not null default '{}',       -- 'line_item|fiscal_year' printed by the last reading (statements)
  read_at timestamptz not null default now(),
  primary key (filing_id, extractor)
);
