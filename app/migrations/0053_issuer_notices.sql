-- EU issuer notices: managers' transactions (MAR Art. 19) next to SEC Forms 3/4/5, and major holdings
-- (voting-rights notifications, TD Art. 12 / WpHG §§ 33 ff. / Dutch Wft 5.3). Loader: python -m app.issuer_notices.

-- insider_transactions held SEC rows only (issuer CIK and accession required). EU rows have neither.
alter table insider_transactions alter column issuer_cik drop not null;
alter table insider_transactions alter column accession drop not null;
alter table insider_transactions add column if not exists regulator text not null default 'SEC';      -- SEC | MAR
alter table insider_transactions add column if not exists source text not null default 'sec_form345'; -- sec_form345 | issuer_ir | afm_mar19
alter table insider_transactions add column if not exists source_url text;    -- the notice (issuer page or PDF, AFM register entry)
alter table insider_transactions add column if not exists isin text;
alter table insider_transactions add column if not exists currency text;
alter table insider_transactions add column if not exists volume numeric(24,4); -- transaction amount in currency (MAR "aggregated volume")
alter table insider_transactions add column if not exists venue text;
alter table insider_transactions add column if not exists nature text;        -- nature of the transaction as published (MAR 4 b)
create index if not exists insider_tx_regulator on insider_transactions (regulator, company_id);

create table if not exists major_holdings (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  holder_name text not null,
  holder_seat text,
  threshold_date date,                         -- date the threshold was reached, exceeded or fallen below
  published_on date,
  voting_rights_pct numeric(9,5),              -- voting rights attached to shares (WpHG § 33/34; Wft: real)
  instruments_pct numeric(9,5),                -- through instruments (WpHG § 38; Wft: potential)
  total_pct numeric(9,5),
  capital_pct numeric(9,5),                    -- capital interest (AFM register only)
  previous_voting_rights_pct numeric(9,5),
  previous_total_pct numeric(9,5),
  threshold_crossed numeric(5,2),              -- derived from previous and new share; null when it cannot be told
  direction text check (direction in ('up', 'down')),
  total_voting_rights bigint,
  is_correction boolean not null default false,
  regulator text not null,                     -- WpHG (DE) | Wft (NL)
  source text not null,                        -- issuer_ir | afm
  source_url text,
  notice_key text not null unique,             -- content key: the same notice on an English and a German page is one row
  retrieved_at timestamptz not null default now()
);
create index if not exists major_holdings_company on major_holdings (company_id, threshold_date desc);

-- crawl state for issuer websites: where each issuer publishes its notices, and which notices were read
create table if not exists issuer_notice_sites (
  company_id uuid primary key references companies(id) on delete cascade,
  status text not null,                        -- found | partial | none | robots_blocked | unreachable | no_homepage
  detail text,
  discovered_at timestamptz not null default now()
);
create table if not exists issuer_notice_pages (
  company_id uuid not null references companies(id) on delete cascade,
  kind text not null check (kind in ('dd', 'vr')),  -- dd = managers' transactions, vr = voting-rights notifications
  url text not null,
  found_via text,                              -- home | ir | ir2 | sitemap
  last_checked_at timestamptz,
  last_status text,
  primary key (company_id, kind, url)
);
create table if not exists issuer_notice_docs (
  company_id uuid not null references companies(id) on delete cascade,
  url text not null,
  status text not null,                        -- parsed | no_notice | other_issuer | failed | robots
  records int not null default 0,
  fetched_at timestamptz not null default now(),
  primary key (company_id, url)
);
