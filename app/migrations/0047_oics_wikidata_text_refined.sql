-- OICS: broad Wikidata industries refined by the company's own report text (app/oics/wikidata_refine.csv)
alter table companies drop constraint if exists companies_oics_method_check;
alter table companies add constraint companies_oics_method_check
  check (oics_method is null or oics_method in ('sic_crosswalk', 'sic_text_refined', 'wikidata_crosswalk', 'wikidata_text_refined',
                                                'keyword', 'manual'));
