-- 0040: data-source credentials set on the settings page (Data sources & API keys).
-- Values are Fernet-encrypted with OPENCOMPANYFACTS_SECRET_KEY; they are never returned by the API, logged or exported.
create table if not exists source_keys (
  name          text primary key,
  value_enc     text not null,
  updated_at    timestamptz not null default now(),
  updated_by    text,
  last_test_at  timestamptz,
  last_test_ok  boolean
);
