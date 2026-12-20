-- Sanctions and export-control screening (app/sanctions): the official lists with their history, and the matches against
-- companies, subsidiaries, holders, supply-chain partners and people. Identifier matches are hits (red flag, webhook
-- sanctions.match); name matches are unchecked hints with a score. Never exported (app/exports.py: prefix sanctions_).
-- New tables only: no lock on existing tables (the worker applies migrations with lock_timeout 5 s and retries).
create table if not exists sanctions_lists (
  list_key    text primary key,                 -- app/sanctions/sources.py: ofac_sdn, ofac_cons, us_csl, eu_fsf, uk_fcdo, un_sc
  authority   text not null,
  name        text not null,
  kind        text not null default 'sanctions' check (kind in ('sanctions', 'export_control')),
  url         text not null,
  licence     text not null,
  terms_url   text,
  sha256      char(64),                         -- of the last file applied; an unchanged file is not parsed again
  entries     int not null default 0,           -- active entries
  status      text not null default 'new' check (status in ('new', 'ok', 'withheld', 'failed')),
  error       text,
  fetched_at  timestamptz,                      -- last file applied
  checked_at  timestamptz                       -- last attempt
);

create table if not exists sanctions_entries (
  id            bigserial primary key,
  list_key      text not null references sanctions_lists(list_key) on delete cascade,
  source_id     text not null,                  -- the list's own id (OFAC uid, EU logicalId, UK UniqueID, UN reference, CSL id)
  entity_type   text not null check (entity_type in ('entity', 'individual', 'vessel', 'aircraft', 'unknown')),
  name          text not null,
  aliases       text[] not null default '{}',
  name_keys     text[] not null default '{}',   -- normalised Latin names (app.sanctions.normalize.core)
  countries     text[] not null default '{}',   -- ISO alpha-2 of addresses, nationality, registration
  programs      text[] not null default '{}',
  identifiers   jsonb not null default '[]',    -- [{"scheme", "value", "country", "label"}]
  id_keys       text[] not null default '{}',   -- comparable keys: lei:…, isin:…, imo:…, swift:…, regnum:GB:…, taxid:RU:…
  listed_on     date,
  remarks       text,
  source_url    text,
  content_hash  char(64) not null,
  first_seen    date not null,
  last_seen     date not null,
  removed_on    date,                           -- null: on the list
  updated_at    timestamptz not null default now(),
  unique (list_key, source_id)
);
create index if not exists sanctions_entries_id_keys on sanctions_entries using gin (id_keys) where removed_on is null;
create index if not exists sanctions_entries_active on sanctions_entries (list_key) where removed_on is null;

create table if not exists sanctions_changes (
  id          bigserial primary key,
  list_key    text not null references sanctions_lists(list_key) on delete cascade,
  entry_id    bigint not null references sanctions_entries(id) on delete cascade,
  source_id   text not null,
  name        text not null,
  change      text not null check (change in ('added', 'removed', 'modified', 'relisted')),
  changed_on  date not null,                    -- day of the run that saw the change
  details     jsonb not null default '{}',
  detected_at timestamptz not null default now()
);
create index if not exists sanctions_changes_day on sanctions_changes (changed_on desc, id desc);
create index if not exists sanctions_changes_entry on sanctions_changes (entry_id);

create table if not exists sanctions_matches (
  id            bigserial primary key,
  company_id    uuid not null references companies(id) on delete cascade,
  subject_kind  text not null check (subject_kind in ('company', 'subsidiary', 'holder', 'supplier', 'customer', 'person')),
  subject_name  text not null,
  subject_ref   text not null,                  -- 'company', 'lei:…', 'cik:…', 'holder:…', 'company:<uuid>', 'name:…', 'person:<key>'
  entry_id      bigint not null references sanctions_entries(id) on delete cascade,
  match_kind    text not null check (match_kind in ('identifier', 'name')),
  identifier    text,                           -- the shared key of an identifier match
  score         real not null,                  -- 1 for identifier matches; name similarity after adjustments
  reasons       jsonb not null default '[]',
  status        text not null default 'open' check (status in ('open', 'closed')),
  first_seen    timestamptz not null default now(),
  last_seen     timestamptz not null default now(),
  closed_at     timestamptz,
  unique (company_id, subject_kind, subject_ref, entry_id)
);
create index if not exists sanctions_matches_company on sanctions_matches (company_id) where status = 'open';
create index if not exists sanctions_matches_hard on sanctions_matches (company_id) where status = 'open' and match_kind = 'identifier';
