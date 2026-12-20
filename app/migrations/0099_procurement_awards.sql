-- Public procurement per company (app/procurement): awarded US federal contracts (USAspending, US public domain) and EU
-- contract award notices (TED, Publications Office of the EU, reuse with acknowledgement). Every award keeps its supplier
-- as the source names it; a supplier is linked to a company only by an unambiguous key (LEI, the one parent the source
-- names, a unique normalised name in the same country, a GLEIF parent). Ambiguous suppliers are not linked: they wait in
-- the review list (match_status = 'ambiguous', candidates). Applied with lock_timeout and retries by app.worker migrate
-- (new tables only, no lock on an existing table).
create table if not exists procurement_suppliers (
  id              bigserial primary key,
  source          text not null check (source in ('usaspending', 'ted')),
  supplier_key    text not null,                 -- usaspending: recipient UEI (else the recipient hash); ted: country|normalised name
  name            text not null,                 -- as the source writes it
  name_norm       text not null,                 -- app.procurement.match.norm_name
  country_code    char(2),
  uei             text,                          -- SAM Unique Entity ID (US)
  parent_uei      text,
  parent_name     text,
  parents         jsonb,                         -- every parent the source names [{name, uei}]; more than one: the parent is not used
  identifiers     text[],                        -- registration numbers the notice gives (TED: national ids, sometimes an LEI)
  lei             char(20),                      -- the supplier's own LEI (from the notice or GLEIF), when known
  parent_lei      char(20),                      -- its ultimate parent in GLEIF
  company_id      uuid references companies(id) on delete set null,
  match_status    text not null default 'pending' check (match_status in ('pending', 'matched', 'ambiguous', 'unmatched')),
  match_method    text,                          -- lei, parent_name, name_country, gleif_parent
  match_basis     text,                          -- the name or key the decision rests on
  match_reason    text,                          -- ambiguous: several_companies, other_country, name_prefix, several_parents
  candidates      jsonb,                         -- ambiguous: [{id, slug, name, country_code}]
  details_at      timestamptz,                   -- usaspending: recipient profile read (parents, location)
  gleif_checked_at timestamptz,
  matched_at      timestamptz,
  updated_at      timestamptz not null default now(),
  unique (source, supplier_key)
);
create index if not exists procurement_suppliers_company on procurement_suppliers (company_id) where company_id is not null;
create index if not exists procurement_suppliers_review on procurement_suppliers (source, match_reason) where match_status = 'ambiguous';
create index if not exists procurement_suppliers_todo on procurement_suppliers (source) where match_status = 'pending';

create table if not exists procurement_awards (
  id              bigserial primary key,
  source          text not null check (source in ('usaspending', 'ted')),
  award_key       text not null,                 -- usaspending: generated award id; ted: publication number#winner
  supplier_id     bigint not null references procurement_suppliers(id) on delete cascade,
  award_ref       text,                          -- PIID or TED publication number, as shown by the source
  title           text,
  buyer_name      text,                          -- contracting authority (EU) / awarding sub-agency (US)
  buyer_country   char(2),
  agency          text,                          -- top-level awarding agency (US) / contracting authority (EU)
  category_scheme text check (category_scheme in ('naics', 'psc', 'cpv')),
  category_code   text,
  category_label  text,
  award_date      date not null,                 -- date signed (US) / award decision or conclusion date (EU), else publication
  end_date        date,
  amount          numeric(20, 2),                -- null: not published, or several winners share the value
  currency        char(3),
  amount_basis    text not null check (amount_basis in ('obligated', 'notice_total', 'none')),
  notice_amount   numeric(20, 2),                -- the whole notice's value when several winners share it (not attributed)
  winners         smallint not null default 1,
  source_url      text,
  source_modified timestamptz,
  fetched_at      timestamptz not null default now(),
  unique (source, award_key)
);
create index if not exists procurement_awards_supplier on procurement_awards (supplier_id, award_date);
create index if not exists procurement_awards_date on procurement_awards (award_date desc);

-- what each source has loaded: the covered range grows forward (incremental) and backward (backfill) on every run
create table if not exists procurement_state (
  source          text primary key,
  covered_from    date,
  covered_to      date,
  last_run_at     timestamptz,
  last_error      text,
  stats           jsonb not null default '{}'::jsonb,
  updated_at      timestamptz not null default now()
);
-- the two sources in sources.csv of the open export (licence of every row's source)
insert into sources (key, name, url, country_code, licence, rate_limit_per_sec) values
  ('usaspending', 'USAspending.gov (U.S. Department of the Treasury)', 'https://www.usaspending.gov', 'US',
   'US government work, public domain; USAspending API without key, one request per second', 1),
  ('ted', 'TED - Tenders Electronic Daily (Publications Office of the EU)', 'https://ted.europa.eu', null,
   'Reuse authorised provided the source is acknowledged (Commission Decision 2011/833/EU); TED API v3 anonymous search', 1)
on conflict (key) do nothing;
