-- macro: country + indicator dimensions, catalogs
alter table macro_series add column if not exists country text;          -- ISO 3166-1 alpha-2, or EA / EU / WLD
alter table macro_series add column if not exists indicator text;        -- code from macro_indicators
alter table macro_series add column if not exists is_derived boolean not null default false;
alter table macro_series add column if not exists projection_from date;  -- observations on/after this date are projections (IMF WEO)
alter table macro_series add column if not exists notes text;
create index if not exists macro_series_country on macro_series (country);
create index if not exists macro_series_indicator on macro_series (indicator);

create table if not exists macro_countries (
  code text primary key,
  name text not null,
  iso3 text,
  region text not null,
  groups text[] not null default '{}',
  sort int not null default 100
);

create table if not exists macro_indicators (
  code text primary key,
  label text not null,
  unit text not null,
  category text not null,
  description text not null default '',
  source_priority text[] not null default '{}',  -- headline series: first source with data wins
  sort int not null default 100
);
