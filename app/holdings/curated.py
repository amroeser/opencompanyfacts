"""Curated list of well-known 13F filers ("superinvestors"), chosen by us for teaching.

CIKs are checked against the data set at load time: a CIK that does not appear in the quarter's
SUBMISSION table is skipped (and reported), names always come from the filings themselves.
"""

CURATED_CIKS = {
    "0001067983": "Berkshire Hathaway",
    "0001336528": "Pershing Square Capital Management",
    "0001649339": "Scion Asset Management",
    "0001350694": "Bridgewater Associates",
    "0001037389": "Renaissance Technologies",
    "0001697748": "ARK Investment Management",
    "0001061768": "Baupost Group",
    "0001656456": "Appaloosa",
    "0001040273": "Third Point",
    "0001167483": "Tiger Global Management",
    "0001079114": "Greenlight Capital",
    "0001709323": "Himalaya Capital Management",
    "0001536411": "Duquesne Family Office",
    "0001569205": "Fundsmith",
    "0001096343": "Markel Group",
    "0001423053": "Citadel Advisors",
    "0001364742": "BlackRock",
    "0000102909": "Vanguard Group",
}
