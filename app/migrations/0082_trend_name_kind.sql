-- the kind of a named trend topic (business, reporting, accounts), judged by the model from its passages: it sets the lens
alter table trend_names add column if not exists kind text;
