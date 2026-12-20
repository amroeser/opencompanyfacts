-- A trust without SEC series (SPY, QQQ, DIA: one portfolio per registrant) is one fund across its filings: keyed by its CIK,
-- as app.funds.lookthrough.series_key writes it from now on. The name 'N/A' some trusts file becomes the registrant's name.
update funds set series_id = 'CIK' || ltrim(filer_cik, '0') where series_id is null and filer_cik is not null;
update funds set name = registrant where upper(trim(name)) in ('N/A', 'NA', 'NONE', 'NULL', 'NAN', '-', '0', '') and registrant is not null;
with l as (select distinct on (coalesce(series_id, accession)) id from funds
           order by coalesce(series_id, accession), report_date desc nulls last, filing_date desc nulls last, accession desc)
update funds f set is_latest = (f.id in (select id from l)) where f.is_latest is distinct from (f.id in (select id from l));
