# ADR-0015: New SEC filings without /cgi-bin

- Status: accepted
- Date: 2026-12-03

## Context
`app/edgar_live` read the "latest filings" Atom feed (`/cgi-bin/browse-edgar?action=getcurrent`). The robots.txt of www.sec.gov says `Disallow: /cgi-bin` for all programs. data.sec.gov has no robots.txt (HTTP 404).

## Decision
- Read the XBRL feed `/Archives/edgar/xbrlrss.all.xml` every 10 minutes (the SEC: "updated every ten minutes Monday through Friday, 6am – 10pm EST"), only when it changed.
- Read the daily index once a day after it appears. It holds all forms.
- Read `data.sec.gov/submissions` for 20 foreign issuers per round, because most 6-K have no XBRL.
- All SEC requests of all jobs share one pace of at most 5 per second (`app/sec_throttle.py`). The SEC allows 10 per user.
- `app/blocked_sources.py` checks every source once a day. The result is under Data > Data status.

## Consequences
- 10-K, 10-Q, 8-K, 20-F, 40-F: at most about 20 minutes late in the normal case. 6-K: up to about four hours. 13D/13G and proxy statements without XBRL: the next morning (European time).
- More than 200 XBRL filings within 10 minutes: the rest arrives with the daily index.

## Open option (decision of the operator)
The SEC names the Atom feed itself: "Our Latest Filings search and associated RSS are the best resources for getting as close to real time availability as possible." ([Webmaster FAQ](https://www.sec.gov/about/webmaster-frequently-asked-questions), section Developers). The [RSS page](https://www.sec.gov/about/rss-feeds) and [Developer Resources](https://www.sec.gov/about/developer-resources) link to such an address with `output=atom`. The same site's robots.txt closes `/cgi-bin`. An entry in `app/robots_exceptions.json` limited to `/cgi-bin/browse-edgar` would bring back 5 minutes for all forms. No exception was added.
