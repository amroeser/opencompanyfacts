-- OICS: classifications refined by the company's own filing text (app/oics/sic_refine.csv, BUG-027)
alter table companies drop constraint if exists companies_oics_method_check;
alter table companies add constraint companies_oics_method_check
  check (oics_method is null or oics_method in ('sic_crosswalk', 'sic_text_refined', 'wikidata_crosswalk', 'keyword', 'manual'));
