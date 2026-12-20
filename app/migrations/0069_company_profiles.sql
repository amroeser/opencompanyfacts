-- What a company does, as one vector from the business passages of its own reports (app.valuation.profiles). Peers by text
-- similarity next to the industry class. The vector is centred per report language: German reports would otherwise sit
-- closer to each other than to an English report about the same business.
create table if not exists company_profiles (
  company_id  uuid primary key references companies(id) on delete cascade,
  embedding   vector(384) not null,
  language    text not null check (language in ('de', 'other')),
  chunks      integer not null,
  model       text not null,
  updated_at  timestamptz not null default now()
);
