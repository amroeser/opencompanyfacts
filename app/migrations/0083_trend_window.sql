-- trends over several years (app.trends.window): the same companies now (year) and a few years before (base_year)
create table if not exists trend_window (
    theme_id int not null references trend_themes(id) on delete cascade,
    scope text not null,
    year int not null,
    base_year int not null,
    panel int not null,                       -- companies in scope with a report in both years
    panel_before int not null,                -- of the panel: naming the topic in base_year
    panel_now int not null,                   -- ... and in year
    gained int not null,
    lost int not null,
    expected real,                            -- net change the panel's general drift gives
    p_value real,
    q_value real,
    co int[],                                 -- significant rising topics taken up by largely the same companies
    primary key (theme_id, scope, year)
);
create index if not exists trend_window_scope on trend_window (scope, year);
-- the radar segment of a named topic (technology, regulation, markets, environment, workforce, finance)
alter table trend_names add column if not exists category text;
