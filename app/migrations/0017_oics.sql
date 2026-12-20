-- OICS (Open Industry Classification Standard, CC BY 4.0; credit in NOTICE) taxonomy + our own company classification
create table if not exists oics_nodes (
  code        text primary key,              -- full path code, e.g. TC.SC.SEM.SME
  level       text not null check (level in ('sector', 'group', 'industry', 'class')),
  class_id    text,                          -- permanent 3-letter id for classes (e.g. SME)
  name        text not null,
  parent_code text references oics_nodes(code) on delete cascade,
  definition  text,
  aliases     text[] not null default '{}',
  sort_order  int not null default 0,
  version     text not null
);
create index if not exists oics_nodes_parent on oics_nodes (parent_code);

alter table companies add column if not exists oics_code text references oics_nodes(code) on delete set null;
alter table companies add column if not exists oics_confidence real check (oics_confidence is null or oics_confidence between 0 and 1);
alter table companies add column if not exists oics_method text check (oics_method is null or oics_method in ('sic_crosswalk', 'wikidata_crosswalk', 'keyword', 'manual'));
alter table companies add column if not exists oics_basis text;
alter table companies add column if not exists oics_version text;
alter table companies add column if not exists oics_classified_at timestamptz;
create index if not exists companies_oics on companies (oics_code);
