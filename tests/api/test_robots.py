"""robots.txt per RFC 9309 (app/robots.py). Pure unit tests, no database.

    .venv/bin/python -m pytest tests/api/test_robots.py -q
"""
from app.robots import ALLOW_ALL, DISALLOW_ALL, can_fetch, text_for_status

UA = "opencompanyfacts/0.1 (open-source research project)"

# shape of www.hauptversammlung.de/robots.txt (2026-11-30): Allow / first, then narrower rules
TYPO3 = """User-agent: *
Allow: /
Disallow: /*?
Disallow: /fileadmin
Allow: /fileadmin/*.pdf
Allow: /fileadmin/*.css
"""


def test_longest_match_wins_not_first_match():
    assert can_fetch(TYPO3, UA, "https://h.example/fileadmin/public/user_upload/EON_GB25.pdf")
    assert not can_fetch(TYPO3, UA, "https://h.example/fileadmin/public/user_upload/list.xlsx")
    assert not can_fetch(TYPO3, UA, "https://h.example/page?x=1")
    assert can_fetch(TYPO3, UA, "https://h.example/about")


def test_disallow_all_except_named_bots():
    sap = "User-agent: *\nDisallow: /\n\nUser-agent: Googlebot\nUser-agent: Bingbot\nAllow: /\n"
    assert not can_fetch(sap, UA, "https://www.sap.example/investors/report.pdf")
    assert can_fetch(sap, "Googlebot/2.1", "https://www.sap.example/investors/report.pdf")


def test_own_group_beats_star_group():
    txt = "User-agent: *\nDisallow: /\n\nUser-agent: opencompanyfacts\nDisallow: /private\n"
    assert can_fetch(txt, UA, "https://x.example/reports/ar.pdf")
    assert not can_fetch(txt, UA, "https://x.example/private/a.pdf")


def test_dollar_anchor_and_tie_goes_to_allow():
    txt = "User-agent: *\nDisallow: /*.json$\nAllow: /a\nDisallow: /a\n"
    assert not can_fetch(txt, UA, "https://x.example/data.json")
    assert can_fetch(txt, UA, "https://x.example/data.json?v=2")
    assert can_fetch(txt, UA, "https://x.example/a")


def test_empty_disallow_allows_everything():
    assert can_fetch("User-agent: *\nDisallow:\n", UA, "https://x.example/anything.pdf")


def test_fetch_status_rules():
    assert text_for_status(404) == ALLOW_ALL
    assert text_for_status(403) == ALLOW_ALL          # "unavailable" (RFC 9309 2.3.1.3), e.g. S3 AccessDenied for a missing file
    assert text_for_status(429) == DISALLOW_ALL
    assert text_for_status(503) == DISALLOW_ALL       # "unreachable": complete disallow
    assert text_for_status(None) == DISALLOW_ALL
    assert not can_fetch(DISALLOW_ALL, UA, "https://x.example/a.pdf")
    assert can_fetch(ALLOW_ALL, UA, "https://x.example/a.pdf")
