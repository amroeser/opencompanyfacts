-- sources that robots.txt closes: the daily check (source_checks) and requests the gate stopped (robots_blocks)
create table if not exists source_checks (
  host text not null, path text not null, job text not null, gives text not null, alternative text,
  replaced boolean not null default false, state text not null check (state in ('allowed', 'exception', 'disallowed', 'unreachable')),
  state_since timestamptz not null default now(), checked_at timestamptz not null default now(),
  primary key (host, path));
create table if not exists robots_blocks (
  host text not null, path text not null, job text not null, day date not null,
  runs integer not null default 1, first_at timestamptz not null default now(), last_at timestamptz not null default now(),
  primary key (host, path, job, day));
