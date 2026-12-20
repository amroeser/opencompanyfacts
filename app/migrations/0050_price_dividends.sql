-- Cash dividends per share by ex-date from the opt-in price provider (app.prices, yfinance only).
-- Display-only like price_bars: excluded from the open exports (app/exports.py EXCLUDED_TABLES).
create table if not exists price_dividends (
    company_id uuid not null references companies(id) on delete cascade,
    symbol text not null,
    ex_date date not null,
    amount numeric(20,8) not null,
    currency char(3),
    provider text not null,
    fetched_at timestamptz not null default now(),
    primary key (company_id, ex_date, provider)
);
