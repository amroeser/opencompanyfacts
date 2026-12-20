-- 0041: company guidance (outlook statements) read from forecast reports and earnings releases.
-- One row per guided metric in a sentence. The sentence (<= 300 characters) is kept as the citation; the filing and
-- character offset link to the passage in the viewer. published_at is when the statement became public (point in time).
create table if not exists guidance_statements (
  id uuid primary key default gen_random_uuid(),
  company_id uuid not null references companies(id) on delete cascade,
  filing_id uuid not null references filings(id) on delete cascade,
  source_kind text not null check (source_kind in ('annual_report', 'earnings_release')),
  published_at timestamptz,
  source_url text,                                   -- earnings releases: the SEC exhibit the sentence comes from
  char_offset integer,                               -- annual reports: offset in the stored report text (viewer link)
  page integer,
  fiscal_year integer,
  fiscal_period text not null default 'FY',          -- FY, Q1..Q4, mid_term, unstated (period not named in the sentence)
  scope text not null default 'group',               -- 'group' or the segment named in the sentence
  metric text not null,
  line_item_code text,                               -- reported line item used to check the statement, if any
  kind text not null check (kind in ('point', 'range', 'direction')),
  low numeric,
  high numeric,
  unit text,                                         -- '%', 'pp', 'currency', 'per_share'
  currency text,
  scale text,
  direction text check (direction in ('up', 'down', 'stable')),
  strength text,
  basis text,                                        -- reported, organic, comparable, constant_currency
  sentence text not null check (length(sentence) <= 300),
  confidence numeric not null,
  metrics_in_sentence integer not null default 1,      -- several measures in one sentence make a check less certain
  method text not null default 'rules',
  extractor_version text not null,
  created_at timestamptz not null default now()
);
create unique index if not exists guidance_statements_uniq
  on guidance_statements (filing_id, md5(sentence), metric, scope);
create index if not exists guidance_statements_company on guidance_statements (company_id, fiscal_year);
create index if not exists guidance_statements_metric on guidance_statements (metric, fiscal_year);
