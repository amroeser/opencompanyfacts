"""EU issuer notices: managers' transactions (MAR Art. 19) and major holdings (voting-rights notifications).

    .venv/bin/python -m app.issuer_notices [--source ir,afm] [--index DAX,MDAX,SDAX] [--company <slug>] [--max-minutes 45]

Default: members of every non-US index (indices.region <> 'US'; DAX, MDAX, SDAX, TecDAX, CAC 40, ...), with a time
budget that grows with the number of member websites never read (45-150 min).

Writes managers' transactions to insider_transactions (regulator = 'MAR', next to the SEC Form 3/4/5 rows) and
voting-rights notifications to major_holdings. Sources, their robots.txt and terms (checked 2026-12-01) are listed in
app.issuer_notices.ir (issuers' own IR websites, German and other EU issuers) and app.issuer_notices.afm (Dutch AFM
registers). Not usable: BaFin's databases (portal.mvp.bafin.de, robots.txt "Disallow: /"), Bundesanzeiger and
Unternehmensregister (docs/adr/0004), EQS feeds (terms unconfirmed), AMF/info-financiere.gouv.fr APIs (robots.txt).
Parsers: app.issuer_notices.parse (pure functions, tested in tests/api/test_issuer_notices.py).
"""
