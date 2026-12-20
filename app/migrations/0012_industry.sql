-- industry label + provenance on companies (SEC SIC for US filers, Wikidata P452 for others)
alter table companies drop constraint if exists companies_industry_scheme_check;
alter table companies add constraint companies_industry_scheme_check
  check (industry_scheme in ('isic5', 'sic', 'nace2', 'wikidata'));
alter table companies add column if not exists industry_label text;
alter table companies add column if not exists industry_source text;
alter table companies add column if not exists industry_ref text;   -- e.g. Wikidata item id or SIC code
