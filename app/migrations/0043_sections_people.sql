-- 0043: filing sections (table of contents), people and governing bodies, red-flag signals.

-- Table of contents of a filing text, derived from the text itself (SEC items, headings, known report sections)
-- or from the section paths of the chunks (ESEF). Recomputed when the current text of the filing changes.
create table if not exists filing_sections (
  filing_id uuid not null references filings(id) on delete cascade,
  filing_text_id uuid,
  ordinal int not null,
  key text not null,                -- unique per filing, url-safe
  title text not null,
  level smallint not null default 1,
  std_key text,                     -- risk_factors, mdna, outlook, remuneration, auditor_report, segments, related_parties, ...
  char_start int not null,
  char_end int not null,
  page_from int,
  page_to int,
  method text not null check (method in ('section_path', 'sec_item', 'keyword')),
  computed_at timestamptz not null default now(),
  primary key (filing_id, key)
);
create index if not exists filing_sections_std on filing_sections (filing_id, std_key) where std_key is not null;

-- People named in public mandatory disclosures (SEC Forms 3/4/5, annual reports) and in Wikidata (CC0).
-- Personal data: see docs/self-hosting.md, "Personal data in the filings". Not part of the public bulk export.
create table if not exists company_people (
  id bigserial primary key,
  company_id uuid not null references companies(id) on delete cascade,
  person_key text not null,         -- normalised name used for de-duplication
  person_name text not null,        -- as published
  display_name text not null,
  role text not null,               -- e.g. "Chief Executive Officer", "Director", "Member of the Supervisory Board"
  body text not null check (body in ('management_board', 'supervisory_board', 'board_of_directors', 'executive', 'officer')),
  from_date date,
  to_date date,
  dates_note text,                  -- what the dates mean for this source
  source_kind text not null check (source_kind in ('sec_form345', 'annual_report', 'wikidata')),
  source_filing_id uuid references filings(id) on delete set null,
  source_page int,
  source_char int,
  source_ref text,                  -- accession, Wikidata QID of the person, ...
  confidence real not null default 1.0,
  first_seen timestamptz not null default now(),
  last_seen timestamptz not null default now(),
  unique (company_id, source_kind, person_key, role)
);
create index if not exists company_people_company on company_people (company_id);

-- erasure requests: people listed here are not added again by the nightly job (company_id null = every company)
create table if not exists people_erasures (
  person_key text not null,
  company_id uuid references companies(id) on delete cascade,
  note text,
  erased_at timestamptz not null default now()
);
create unique index if not exists people_erasures_key on people_erasures (person_key, coalesce(company_id, '00000000-0000-0000-0000-000000000000'::uuid));

-- Text signals per annual report, read once per filing text: auditor named in the report, going-concern doubt.
create table if not exists filing_signals (
  filing_id uuid primary key references filings(id) on delete cascade,
  filing_text_id uuid,
  auditor text,
  auditor_quote text,
  going_concern boolean not null default false,
  going_concern_quote text,
  going_concern_char int,
  computed_at timestamptz not null default now()
);

-- Red flags: signals for further reading, not accusations. One row per company, flag and fiscal year (0 = not year-bound).
create table if not exists red_flags (
  company_id uuid not null references companies(id) on delete cascade,
  flag text not null,
  fiscal_year int not null default 0,
  severity text not null check (severity in ('high', 'medium', 'low')),
  title text not null,
  explanation text not null,
  rule text not null,
  evidence jsonb not null default '{}',
  computed_at timestamptz not null default now(),
  primary key (company_id, flag, fiscal_year)
);
create index if not exists red_flags_flag on red_flags (flag, severity);
