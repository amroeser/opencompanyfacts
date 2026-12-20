# ADR-0014: One robots.txt gate, and Wikimedia through permitted pages

- Status: accepted
- Date: 2026-12-03

## Context
Wikimedia's [robot policy](https://wikitech.wikimedia.org/wiki/Robot_policy) says "Honor every directive in our robots.txt file." Every wiki's robots.txt disallows `/w/`, `/api/` and `/wiki/Special:` for all bots; query.wikidata.org disallows `/sparql`. The app used all of these. (The policy also describes the APIs. Where the two disagree we follow robots.txt.)

## Decision
- `app/robots_gate.py` checks every httpx request and redirect before it is sent. A disallowed address raises `RobotsDisallowed`. Exceptions for documented APIs are listed with reason, terms and date in `app/robots_exceptions.json`.
- `app/wikimedia.py` reads article, item and file pages (`/wiki/…`), one request per 5 seconds, cached on disk. No APIs, no query service, no `Special:` pages.
- `app/wikidata_dump.py` finds items by LEI and CIK in the official dump. It is started by hand because it streams about 44 GB.
- The User-Agent names the program and no person.

## Consequences
- Index lists come from the same articles as before.
- A company without a stored Wikidata item gets one only from an index article or from the dump, not daily by LEI.
- Filling websites, logos and people takes longer (720 pages an hour at most). Stored values stay and carry their date (`homepage_as_of`, `industry_as_of`, `indices.members_as_of`).
- The last name search on Wikidata for an unmatched index constituent is gone; the item of its article and GLEIF remain.
- filings.xbrl.org: its robots.txt disallows the documented API and the report files. The operator decided on 2026-12-03 to keep using the documented API (status "decided").
- Yahoo (yfinance) is listed as "decision_pending": its robots.txt disallows what the library reads. Nothing was changed; the gate does not cover that library.
- A new company gets its item through its Wikipedia article (`app/wikidata_link.py`), only when the LEI or a share ISIN proves it.
