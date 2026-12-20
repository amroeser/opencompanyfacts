-- News headlines dated more than two days ahead (a feed's time zone or parser error, a pre-dated press release) are
-- stored with the time they were fetched; the date the source gave is kept here (app/news.py FUTURE_MAX). The news job
-- corrects rows written before this rule the same way. A nullable column without a default: no table rewrite.
alter table news_items add column if not exists published_at_source timestamptz;
