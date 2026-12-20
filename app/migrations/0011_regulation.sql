-- 0011: regulation radar. Metadata of regulatory publications from primary sources only;
-- no full texts. Topic taxonomy and applicability rules are our own.

create table if not exists reg_sources (
  key text primary key,
  name text not null,
  authority text not null,
  jurisdiction text not null check (jurisdiction in ('INT', 'EU', 'DE', 'US')),
  access_method text not null check (access_method in ('rss', 'api', 'sitemap', 'none')),
  url text,
  enabled boolean not null default true,
  status text not null default 'new',   -- ok | robots_blocked | bot_protection | no_feed | error | new
  status_detail text,
  terms_note text,
  last_fetched_at timestamptz,
  items_last_run int,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists reg_topics (
  key text primary key,
  name text not null,
  description text not null,
  sort_order int not null default 100
);

create table if not exists reg_items (
  id uuid primary key default gen_random_uuid(),
  source_key text not null references reg_sources(key) on delete cascade,
  external_id text not null,            -- feed guid, CELEX number, DIP id, or URL
  url text not null,
  title text not null,
  published_at timestamptz not null,
  language varchar(3),
  teaser text check (teaser is null or length(teaser) <= 300),   -- only the short text the source itself provides
  doc_ref text,                         -- CELEX / ESMA reference / Drucksache number when the source gives one
  doc_type text,                        -- press release, consultation, rule, legislative procedure, ...
  jurisdiction text not null check (jurisdiction in ('INT', 'EU', 'DE', 'US')),
  fetched_at timestamptz not null default now(),
  unique (source_key, external_id)
);
create index if not exists reg_items_published on reg_items (published_at desc);
create index if not exists reg_items_source on reg_items (source_key, published_at desc);
create index if not exists reg_items_jurisdiction on reg_items (jurisdiction, published_at desc);
create index if not exists reg_items_title_trgm on reg_items using gin (title gin_trgm_ops);

create table if not exists reg_item_topics (
  item_id uuid not null references reg_items(id) on delete cascade,
  topic_key text not null references reg_topics(key) on delete cascade,
  score real not null,
  matched text[] not null default '{}',  -- which keyword rules fired (auditable)
  rules_version text not null,
  primary key (item_id, topic_key)
);
create index if not exists reg_item_topics_topic on reg_item_topics (topic_key);

-- reserved for optional LLM summaries later (no API key in this environment): cached per item + prompt version
create table if not exists reg_llm_cache (
  item_id uuid not null references reg_items(id) on delete cascade,
  model text not null,
  prompt_version text not null,
  summary text,
  impact text check (impact is null or impact in ('high', 'medium', 'low')),
  created_at timestamptz not null default now(),
  primary key (item_id, model, prompt_version)
);
