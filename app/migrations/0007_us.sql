-- 0007: SEC EDGAR. Idempotent.

-- filing types for US forms (own codes; categories exist from seed / 0005)
insert into filing_types (code, name, description, category_id, is_periodic)
select 'CR', 'Current report', 'Ad-hoc report on a material event (US Form 8-K except results, Form 6-K).', id, false
from filing_categories where key = 'investor_communication'
on conflict (code) do nothing;

insert into filing_types (code, name, description, category_id, is_periodic)
select 'MAJ', 'Major holdings', 'Notification of a significant shareholding (US Schedule 13D / 13G).', id, false
from filing_categories where key = 'ownership'
on conflict (code) do nothing;

insert into filing_types (code, name, description, category_id, is_periodic)
select 'DIRS', 'Insider transactions', 'Transactions by directors and officers in the issuer''s securities (US Form 4).', id, false
from filing_categories where key = 'ownership'
on conflict (code) do nothing;

-- SEC-specific filing metadata (primary document, 8-K items); one row per EDGAR filing
create table if not exists sec_filing_meta (
  filing_id uuid primary key references filings(id) on delete cascade,
  cik varchar(10) not null,
  accession text not null unique,
  form text not null,
  primary_document text,
  primary_doc_url text,
  items text,
  report_date date,
  filing_date date
);
create index if not exists sec_filing_meta_cik on sec_filing_meta (cik);

-- company-level SEC data (industry code, fiscal year end, rank used for prioritisation)
create table if not exists sec_company_meta (
  company_id uuid primary key references companies(id) on delete cascade,
  cik varchar(10) not null unique,
  sic text,
  sic_description text,
  state_of_incorporation text,
  fiscal_year_end char(4),
  revenue_rank int,
  revenue_usd numeric(38, 2),
  submissions_fetched_at timestamptz,
  facts_fetched_at timestamptz
);

-- text queue for US primary documents (kept apart from app/queue.py's job kinds on purpose)
create table if not exists sec_text_queue (
  filing_id uuid primary key references filings(id) on delete cascade,
  priority int not null default 100,
  status text not null default 'queued' check (status in ('queued', 'done', 'failed', 'skipped')),
  attempts smallint not null default 0,
  last_error text,
  updated_at timestamptz not null default now()
);
create index if not exists sec_text_queue_status on sec_text_queue (status, priority desc);
