-- Company leaders from the fact box of a Wikipedia article are a source of their own (app.wikidata_link)
alter table company_people drop constraint if exists company_people_source_kind_check;
alter table company_people add constraint company_people_source_kind_check
  check (source_kind in ('sec_form345', 'annual_report', 'wikidata', 'wikipedia'));
alter table companies add column if not exists wikipedia_de text;   -- proven article on de.wikipedia
-- Date of the Wikidata reading behind a stored website or industry. A value that cannot be refreshed any more keeps its date.
alter table companies add column if not exists homepage_as_of date;
alter table companies add column if not exists industry_as_of date;
-- the website was last written by the logo job, whose check date is stored; the industry job kept no date (stays empty = unknown)
update companies set homepage_as_of = logo_checked_at::date
 where homepage_source = 'Wikidata (CC0)' and homepage_as_of is null and logo_checked_at is not null;
