-- 0003: as-reported statements (presentation linkbase), wider statement types, extra extraction methods.
-- Owner: (ESEF financials). Idempotent: safe to run twice.

-- statement types: income statement, balance sheet, cash flow, comprehensive income, changes in equity, supplementary (notes)
alter table line_item_definitions drop constraint if exists line_item_definitions_statement_check;
alter table line_item_definitions add constraint line_item_definitions_statement_check
  check (statement in ('IS','BS','CF','CI','EQ','SUP'));

alter table line_item_definitions add column if not exists concept text;          -- 'ifrs-full:Revenue' for 1:1 items
alter table line_item_definitions add column if not exists unit_kind text not null default 'monetary'
  check (unit_kind in ('monetary','per_share','shares','pure','other'));
alter table line_item_definitions add column if not exists is_derived boolean not null default false;
alter table line_item_definitions add column if not exists is_core boolean not null default false;

-- xbrl = direct fact, xbrl_anchor = extension anchored to a wider IFRS concept (ESEF wider-narrower),
-- xbrl_calc = summed from calculation children, derived = formula over other line items, pdf_table = parsed from PDF tables
alter table financial_values drop constraint if exists financial_values_method_check;
alter table financial_values add constraint financial_values_method_check
  check (method in ('xbrl','xbrl_anchor','xbrl_calc','pdf_table','derived','manual'));
alter table financial_values add column if not exists confidence real;
alter table financial_values add column if not exists period_start date;

create index if not exists financial_values_company_period on financial_values (company_id, fiscal_period, fiscal_year) where known_to is null;
create index if not exists xbrl_facts_concept_period on xbrl_facts (concept, period_end);

-- one row per primary-statement role in a filing's presentation linkbase
create table if not exists statement_roles (
  id uuid primary key default gen_random_uuid(),
  filing_id uuid not null references filings(id) on delete cascade,
  role_uri text not null,
  statement text not null check (statement in ('IS','BS','CF','CI','EQ','OTHER')),
  title text not null,                       -- role definition as written by the issuer
  sort_order int not null default 0,
  created_at timestamptz not null default now(),
  unique (filing_id, role_uri)
);
create index if not exists statement_roles_filing on statement_roles (filing_id);

-- the issuer's own lines, labels and order
create table if not exists statement_lines (
  id uuid primary key default gen_random_uuid(),
  role_id uuid not null references statement_roles(id) on delete cascade,
  line_order int not null,
  taxonomy text not null,                    -- 'ifrs-full' or the issuer's extension prefix
  concept text not null,                     -- local name
  label text not null,
  depth smallint not null default 0,
  is_abstract boolean not null default false,
  is_total boolean not null default false,
  negated boolean not null default false,
  line_item_code text references line_item_definitions(code) on delete set null,
  unique (role_id, line_order)
);
create index if not exists statement_lines_role on statement_lines (role_id, line_order);
create index if not exists statement_lines_concept on statement_lines (taxonomy, concept);

-- extension concepts and their ESEF anchors (wider IFRS concept), per filing
create table if not exists concept_anchors (
  filing_id uuid not null references filings(id) on delete cascade,
  taxonomy text not null,
  concept text not null,
  wider_taxonomy text not null,
  wider_concept text not null,
  primary key (filing_id, taxonomy, concept, wider_taxonomy, wider_concept)
);
