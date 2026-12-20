-- reference seed for the slice (own taxonomy, not the original's)
insert into countries (alpha_2, alpha_3, numeric_code, name) values
 ('DE','DEU','276','Germany'),('FR','FRA','250','France'),('NL','NLD','528','Netherlands'),('US','USA','840','United States'),
 ('IT','ITA','380','Italy'),('ES','ESP','724','Spain'),('AT','AUT','040','Austria'),('BE','BEL','056','Belgium'),('LU','LUX','442','Luxembourg'),('IE','IRL','372','Ireland'),
 ('DK','DNK','208','Denmark'),('FI','FIN','246','Finland'),('SE','SWE','752','Sweden'),('NO','NOR','578','Norway'),('PT','PRT','620','Portugal'),
 ('PL','POL','616','Poland'),('GR','GRC','300','Greece'),('GB','GBR','826','United Kingdom'),('CH','CHE','756','Switzerland');
insert into languages (code, name) values ('en','English'),('de','German'),('fr','French');
insert into sources (key, name, url, country_code, licence, rate_limit_per_sec) values
 ('xbrl_org_esef','filings.xbrl.org (ESEF)','https://filings.xbrl.org',null,'No restrictions on use (filings.xbrl.org terms, checked 2026-11-07)',2),
 ('gleif','GLEIF LEI records','https://www.gleif.org',null,'CC0 1.0',5),
 ('sec_edgar','SEC EDGAR','https://www.sec.gov/edgar','US','US public domain; SEC fair-access policy',10);
insert into filing_categories (key, name, sort_order) values
 ('financial_reporting','Financial reports',1),('meetings','General meetings',2),('equity','Equity and capital',3),
 ('ownership','Ownership and insiders',4),('esg','Sustainability',5),('other','Other',99);
insert into filing_types (code, name, description, category_id, is_periodic)
 select 'AR','Annual report','Audited annual financial report: financial statements, management report, auditor''s opinion.', id, true from filing_categories where key='financial_reporting';
insert into filing_types (code, name, description, category_id, is_periodic)
 select 'IR','Interim report','Half-year or quarterly financial report.', id, true from filing_categories where key='financial_reporting';
insert into filing_type_crosswalk (source_id, source_form, filing_type_id)
 select s.id, 'ESEF', t.id from sources s, filing_types t where s.key='xbrl_org_esef' and t.code='AR';
