-- A filing is the newest of its fund only once mark_latest has said so: loading an old quarter (history backfill) must not
-- put a second "newest" report beside the real one while the load runs.
alter table funds alter column is_latest set default false;
with l as (select distinct on (coalesce(series_id, accession)) id from funds
           order by coalesce(series_id, accession), report_date desc nulls last, filing_date desc nulls last, accession desc)
update funds f set is_latest = (f.id in (select id from l)) where f.is_latest is distinct from (f.id in (select id from l));
