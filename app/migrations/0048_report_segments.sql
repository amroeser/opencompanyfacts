-- Revenue breakdowns (segments, regions, product lines) read from the text of PDF annual reports
-- (app/financials_pdf/segments.py); /v1/companies/{key}/segments shows them when a company has no dimensional XBRL.
create table if not exists report_segments (
  company_id   uuid not null references companies(id) on delete cascade,
  filing_id    uuid not null references filings(id) on delete cascade,
  fiscal_year  smallint not null,
  axis         text not null,          -- 'report:' + caption slug
  axis_label   text not null,          -- printed caption ("Revenue by region")
  axis_kind    text not null check (axis_kind in ('segment', 'geographic')),
  member       text not null,
  sort_order   smallint not null default 0,
  metric       text not null default 'revenue',
  value        numeric not null,
  currency     char(3),
  check_method text not null check (check_method in ('group_revenue', 'total_row')),
  source_page  integer,
  source_char  integer,
  evidence     text,
  computed_at  timestamptz not null default now(),
  primary key (filing_id, axis, member, metric)
);
create index if not exists report_segments_company on report_segments (company_id, fiscal_year);
