-- SEC acceptanceDateTime is UTC (its 'Z' is right); app.ingest_edgar read it as US Eastern time and stored every SEC
-- filing 4-5 hours too late. Shift the stored times back. Rows taken from filingDate (Eastern midnight) stay and get
-- precision 'day'.
update filings f set released_at_precision = 'day'
  from sec_filing_meta m
 where m.filing_id = f.id and (f.released_at at time zone 'America/New_York')::time = '00:00';
update filings f set released_at = (f.released_at at time zone 'America/New_York') at time zone 'UTC'
  from sec_filing_meta m
 where m.filing_id = f.id and f.released_at_precision = 'minute';
