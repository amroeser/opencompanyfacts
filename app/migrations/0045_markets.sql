-- 0045: new markets through official APIs: Japan (EDINET), Korea (OpenDART), United Kingdom (Companies House).
-- Registry identifiers get their own schemes, so a company can be found again by the code its home register uses.
alter table company_identifiers drop constraint if exists company_identifiers_scheme_check;
alter table company_identifiers add constraint company_identifiers_scheme_check check (scheme = any (array[
  'isin', 'ticker', 'figi', 'composite_figi', 'former_name', 'local_id',
  'edinet_code',          -- Japan, EDINET submitter code (E + 5 digits)
  'jp_corporate_number',  -- Japan, 13-digit corporate number (National Tax Agency)
  'dart_corp_code',       -- Korea, OpenDART 8-digit corporation code
  'kr_corporate_number',  -- Korea, corporate registration number (jurir_no)
  'uk_company_number'     -- United Kingdom, Companies House company number
]));

insert into languages (code, name) values ('ja', 'Japanese'), ('ko', 'Korean') on conflict (code) do nothing;

insert into sources (key, name, url, country_code, licence, rate_limit_per_sec) values
  ('jp_edinet', 'EDINET (Financial Services Agency, Japan)', 'https://disclosure2.edinet-fsa.go.jp',
   'JP', 'Public Data License 1.0 (PDL1.0, compatible with CC BY 4.0): credit "Source: EDINET" and mark edits; EDINET API terms (scraping not allowed, API only)', 1),
  ('kr_opendart', 'OpenDART (Financial Supervisory Service, Korea)', 'https://opendart.fss.or.kr',
   'KR', 'OpenDART terms: free service with a daily request quota and a personal API key; filings are the companies'' disclosures', 2),
  ('uk_companies_house', 'Companies House (United Kingdom)', 'https://find-and-update.company-information.service.gov.uk',
   'GB', 'Open Government Licence v3.0 (Crown copyright, public register data); Companies House API with a personal key', 2)
on conflict (key) do nothing;
