-- OICS: companies without SIC code or usable Wikidata industry classified by their own report text
-- (app/oics/text_rules.csv, method 'report_text'). companies is small (~6,500 rows): the check is validated in milliseconds.
alter table companies drop constraint if exists companies_oics_method_check;
alter table companies add constraint companies_oics_method_check
  check (oics_method is null or oics_method in ('sic_crosswalk', 'sic_text_refined', 'wikidata_crosswalk', 'wikidata_text_refined',
                                                'keyword', 'report_text', 'manual'));
