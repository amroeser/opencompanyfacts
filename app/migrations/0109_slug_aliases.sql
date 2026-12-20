-- Company slugs (app/slug_alias.py): new slugs write the name in ASCII ('deutsche-boerse-ag' instead of
-- 'deutsche-b-rse-ag'). A company renamed by the transliteration rule keeps its old slug here; /v1/companies/<old>/...
-- answers 301 to the current slug and lookups by the old slug still find the company. New table only.
create table if not exists slug_aliases (
  slug        text primary key,
  company_id  uuid not null references companies(id) on delete cascade,
  reason      text not null default 'transliteration',
  created_at  timestamptz not null default now()
);
create index if not exists slug_aliases_company on slug_aliases (company_id);
