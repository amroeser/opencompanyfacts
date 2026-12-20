-- 0012: more access methods for the regulation radar: HTML list pages, SPARQL, JSON APIs; 'pending' status allowed
alter table reg_sources drop constraint if exists reg_sources_access_method_check;
alter table reg_sources add constraint reg_sources_access_method_check
  check (access_method in ('rss', 'api', 'sitemap', 'html', 'sparql', 'hys', 'none'));
