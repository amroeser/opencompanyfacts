-- Publications kept but not listed: newsletters that only repeat other publications ('digest'), and the German twin of a
-- publication the same source also published in English at the same minute ('translation'). Set by app.regulation.hide.
alter table reg_items add column if not exists hidden_reason text;
create index if not exists reg_items_listed on reg_items (published_at desc) where hidden_reason is null;
