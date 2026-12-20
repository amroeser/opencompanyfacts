-- 0051: where each issuer publishes its own analyst consensus, as found by app.consensus.discover (runs unattended).
-- app/consensus_sources.json stays the seed list baked into the image; rows here override it per issuer.

create table if not exists consensus_sources (
  source_key text primary key,             -- LEI, else ISIN, else name
  company_id uuid references companies(id) on delete set null,
  name text not null,
  lei text,
  isin text,
  index_code text,
  page_url text,                           -- IR page that carries or links the consensus
  file_url text,                           -- consensus file found on it (the ingest re-reads page_url for the newest)
  format text,                             -- pdf, xlsx, xls, csv, html
  layout jsonb,                            -- parser layout that read the file (app.consensus.parse)
  status text not null check (status in ('found', 'not_found', 'robots_blocked', 'no_static_data',
                                         'unsupported_layout', 'access_denied', 'no_start')),
  notes text,
  checked_at timestamptz not null default now(),
  last_ingest_status text,                 -- result of the last app.consensus run: stored, unchanged, no values parsed, ...
  last_ingest_at timestamptz
);
create index if not exists consensus_sources_status on consensus_sources (status, checked_at);
