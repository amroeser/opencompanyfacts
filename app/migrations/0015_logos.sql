-- websites + logos with provenance (Wikidata / Wikimedia Commons)
alter table companies add column if not exists homepage_source text;
alter table companies add column if not exists logo_path text;          -- relative to data/objects, e.g. logos/<id>.png
alter table companies add column if not exists logo_licence text;       -- e.g. "Public domain", "CC BY-SA 4.0"
alter table companies add column if not exists logo_attribution text;   -- artist/credit to display when required
alter table companies add column if not exists logo_source_url text;    -- Commons file page
alter table companies add column if not exists logo_checked_at timestamptz;
alter table companies add column if not exists wikidata_id text;
