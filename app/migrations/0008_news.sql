-- 0008: financial news per company (metadata only: headline, time, source, link; never article bodies)
create table if not exists news_items (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  source_key text not null check (source_key in ('gdelt', 'issuer_rss')),
  source_name text not null,              -- outlet or issuer name as given by the feed
  title text not null,
  url text not null unique,
  title_norm text not null,               -- lowercased, punctuation stripped: dedupe across URLs
  published_at timestamptz not null,
  language varchar(16),
  description text check (description is null or length(description) <= 300),
  match_confidence real not null check (match_confidence between 0 and 1),
  fetched_at timestamptz not null default now()
);
create index if not exists news_items_company_time on news_items (company_id, published_at desc);
create index if not exists news_items_time on news_items (published_at desc);
create unique index if not exists news_items_company_title on news_items (company_id, title_norm);
create index if not exists news_items_title_trgm on news_items using gin (title gin_trgm_ops);
