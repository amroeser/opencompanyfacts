-- logos v2: status per company (so transient failures are retried), normalised files, versioning for caching
alter table companies add column if not exists logo_status text
  check (logo_status in ('ok', 'no_logo', 'non_free', 'failed', 'not_matched', 'invalid'));
alter table companies add column if not exists logo_error text;
alter table companies add column if not exists logo_sha256 char(64);
alter table companies add column if not exists logo_width int;
alter table companies add column if not exists logo_height int;
alter table companies add column if not exists logo_has_2x boolean not null default false;
update companies set logo_status = 'ok' where logo_path is not null and logo_status is null;
create index if not exists companies_logo_status on companies (logo_status) where logo_status is not null;
