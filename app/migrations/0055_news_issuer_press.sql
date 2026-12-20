-- news_items.source_key 'issuer_press': releases read from an issuer's own press-release list page (app/news.py)
alter table news_items drop constraint if exists news_items_source_key_check;
alter table news_items add constraint news_items_source_key_check
    check (source_key = any (array['gdelt', 'issuer_rss', 'issuer_press']));
