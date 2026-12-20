"""Archive mode (app.regulation --archive) and the Federal Register source. Inline sample payloads, no network.

    .venv/bin/python -m pytest tests/api/test_regulation_archive.py -q
"""
import urllib.parse
from datetime import UTC, datetime

import httpx
import pytest

from app.regulation import adapters
from app.regulation.sources import BY_KEY, SOURCES

SINCE = datetime(2025, 1, 1, tzinfo=UTC)


class _R:
    def __init__(self, text="", data=None, status=200):
        self.text, self.content, self._data, self.status_code = text, text.encode(), data, status

    def json(self):
        return self._data


def _page(rows: str, cls: str = "pr-list-page-row") -> str:
    return f"<table><tbody>{rows}</tbody></table>".replace("ROW", f'<tr class="{cls}">')


SEC_ROW = """ROW<td class="views-field views-field-field-publish-date is-active"><time datetime="{iso}T10:00:00Z" class="datetime">x</time></td>
<td class="views-field views-field-field-display-title"><a href="/newsroom/press-releases/{no}" hreflang="en">{title}</a></td>
<td headers="view-field-release-number-table-column" class="views-field views-field-field-release-number">{no}            </td></tr>"""


def test_paged_archive_reads_until_a_page_brings_nothing_in_the_window(monkeypatch):
    pages = {
        0: _page(SEC_ROW.format(iso="2026-11-03", no="2026-120", title="SEC adopts amendments to Form 10-K")
                 + SEC_ROW.format(iso="2025-06-02", no="2025-80", title="SEC charges issuer")),
        1: _page(SEC_ROW.format(iso="2025-01-17", no="2025-18", title="SEC Charges GrubMarket")
                 + SEC_ROW.format(iso="2024-12-20", no="2024-206", title="Older release")),
        2: _page(SEC_ROW.format(iso="2024-11-01", no="2024-180", title="Even older")),
        3: _page(SEC_ROW.format(iso="2024-10-01", no="2024-150", title="Never read")),
    }
    asked = []

    def fake_get(url, **kw):
        n = int(urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["page"][0])
        asked.append((n, kw.get("ua")))
        return _R(pages[n])

    monkeypatch.setattr(adapters, "get", fake_get)
    monkeypatch.setattr(adapters, "sec_user_agent", lambda: "test-agent")
    steps = list(adapters.archive(BY_KEY["sec_press"], SINCE))
    assert [len(items) for _, items in steps] == [2, 1, 0]       # page 2 is all older than `since`: stop there
    assert [n for n, _ in asked] == [0, 1, 2] and all(ua == "test-agent" for _, ua in asked)  # SEC fair-access UA
    first = steps[0][1][0]
    assert first["url"] == "https://www.sec.gov/newsroom/press-releases/2026-120"
    assert first["doc_ref"] == "2026-120" and first["published_at"].date().isoformat() == "2026-11-03"


def test_paged_archive_stops_when_the_site_ignores_the_page_number(monkeypatch):
    same = _page(SEC_ROW.format(iso="2026-11-03", no="2026-120", title="Same page every time"))
    monkeypatch.setattr(adapters, "get", lambda url, **kw: _R(same))
    monkeypatch.setattr(adapters, "sec_user_agent", lambda: "x")
    steps = list(adapters.archive(BY_KEY["sec_press"], SINCE))
    assert [len(items) for _, items in steps] == [1, 0]


def test_paged_feed_archive_ends_at_404(monkeypatch):
    rss = """<?xml version="1.0"?><rss version="2.0"><channel><title>FSB</title><language>en-US</language>
<item><title>FSB report on {t}</title><link>https://www.fsb.org/2025/0{m}/{t}/</link><guid>https://www.fsb.org/?p={m}</guid>
<pubDate>Mon, 0{m} Sep 2025 10:00:00 +0000</pubDate><description>Short text.</description></item></channel></rss>"""

    def fake_get(url, **kw):
        n = int(url.rsplit("=", 1)[1])
        if n > 2:
            req = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req))
        return _R(rss.format(t=f"topic-{n}", m=n))

    monkeypatch.setattr(adapters, "get", fake_get)
    steps = list(adapters.archive(BY_KEY["fsb"], SINCE))
    assert [url.rsplit("=", 1)[1] for url, _ in steps] == ["1", "2"]
    assert steps[1][1][0]["url"] == "https://www.fsb.org/2025/02/topic-2/"


ECB_YEAR = """<dt isoDate="{d}"><div class="date">x</div></dt><dd><div class="category">PRESS RELEASE</div>
<div class="title"><a href="/press/pr/date/{y}/html/ssm.pr{s}~abc.en.html" >{t}</a></div></dd>"""


def test_year_archive_reads_one_list_per_year(monkeypatch):
    asked = []

    def fake_get(url, **kw):
        asked.append(url)
        y = url.split("/date/")[1][:4]
        return _R(ECB_YEAR.format(d=f"{y}-03-02", y=y, s=f"{y[2:]}0302", t=f"Supervisory priorities {y}"))

    monkeypatch.setattr(adapters, "get", fake_get)
    steps = list(adapters.archive(BY_KEY["ecb_ssm"], SINCE, now=datetime(2026, 12, 7, tzinfo=UTC)))
    assert [u.split("/date/")[1][:4] for u in asked] == ["2025", "2026"]
    it = steps[0][1][0]
    assert it["url"] == "https://www.bankingsupervision.europa.eu/press/pr/date/2025/html/ssm.pr250302~abc.en.html"
    assert it["title"] == "Supervisory priorities 2025" and it["published_at"].date().isoformat() == "2025-03-02"


def test_date_option_and_month_names_in_capitals(monkeypatch):
    """EBA press list: the date sits in a calendar badge in capitals; the teaser names another date that must not win."""
    page = """<article class="teaser-columns" data-element="teaser-columns">
  <div class="link-icon link-icon--flex link-icon--calendar">
    14 APRIL 2026
  </div>
  <h3 class="h5 teaser-columns__title" data-field="title"><a href="/publications-and-media/press-releases/call-join" rel="bookmark">
<span>The Joint Bank Reporting Committee launches call </span></a></h3>
  <div class="teaser-columns__text" data-field="text"><p>The deadline for applications is 28 April 2026.</p></div>
</article>"""
    monkeypatch.setattr(adapters, "get", lambda url, **kw: _R(page))
    (_, items), *_ = adapters.archive(BY_KEY["eba"], SINCE)
    assert items[0]["published_at"].date().isoformat() == "2026-04-14"
    assert items[0]["title"] == "The Joint Bank Reporting Committee launches call"
    assert items[0]["url"] == "https://www.eba.europa.eu/publications-and-media/press-releases/call-join"


def test_sources_without_archive_say_why():
    with pytest.raises(adapters.NoArchive, match="SPARQL"):
        next(adapters.archive(BY_KEY["eurlex_oj"], SINCE))
    for s in SOURCES:
        if s.enabled:
            spec = s.options.get("archive")
            assert spec, f"{s.key}: archive spec or a note why there is none"
            assert {"url", "call", "months", "note"} & set(spec), s.key
            if "url" in spec:
                assert ("{n}" in spec["url"]) != ("{year}" in spec["url"]), s.key


# ───────────────────────── Federal Register ─────────────────────────
FR_PAGE_1 = {"count": 3, "next_page_url": "https://www.federalregister.gov/api/v1/documents?page=2&per_page=1000",
             "results": [
                 {"title": "Executive Compensation Disclosure", "type": "Proposed Rule", "document_number": "2026-23001",
                  "abstract": "The Securities and Exchange Commission is proposing amendments to Item 402 of <i>Regulation S-K</i>.",
                  "html_url": "https://www.federalregister.gov/documents/2026/11/13/2026-23001/executive-compensation-disclosure",
                  "publication_date": "2026-11-13", "agencies": [{"slug": "securities-and-exchange-commission"}]},
                 {"title": "Self-Regulatory Organizations; Cboe BZX Exchange, Inc.; Notice of Filing of a Proposed Rule Change To Amend the Fee Schedule",
                  "type": "Notice", "document_number": "2026-23002", "abstract": None,
                  "html_url": "https://www.federalregister.gov/documents/2026/11/13/2026-23002/sro", "publication_date": "2026-11-13"}]}
FR_PAGE_2 = {"count": 3, "results": [
    {"title": "Public Company Accounting Oversight Board; Order Approving Amendments to PCAOB Auditing Standards", "type": "Notice",
     "document_number": "2026-23100", "abstract": None, "html_url": "https://www.federalregister.gov/documents/2026/11/20/2026-23100/pcaob",
     "publication_date": "2026-11-20"},
    {"title": "No date", "type": "Rule", "document_number": "2026-1", "html_url": "https://x", "publication_date": None}]}


def test_federal_register_parses_and_follows_next_page(monkeypatch):
    asked = []

    def fake_get(url, **kw):
        asked.append(url)
        return _R(data=FR_PAGE_1 if len(asked) == 1 else FR_PAGE_2)

    monkeypatch.setattr(adapters, "get", fake_get)
    items = adapters.federal_register(BY_KEY["federal_register"], datetime(2026, 11, 1, tzinfo=UTC), until=datetime(2026, 11, 30, tzinfo=UTC))
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(asked[0]).query)
    assert q["conditions[publication_date][gte]"] == ["2026-11-01"] and q["conditions[publication_date][lte]"] == ["2026-11-30"]
    assert "securities-and-exchange-commission" in q["conditions[agencies][]"] and set(q["conditions[type][]"]) == {"RULE", "PRORULE", "NOTICE"}
    assert asked[1] == FR_PAGE_1["next_page_url"]
    assert [i["external_id"] for i in items] == ["fr-2026-23001", "fr-2026-23002", "fr-2026-23100"]  # undated one dropped
    p = items[0]
    assert p["doc_type"] == "proposed rule" and p["doc_ref"] == "FR Doc. 2026-23001" and not p["topic_required"]
    assert "Regulation S-K" in p["teaser"] and "<i>" not in p["teaser"]
    assert items[1]["topic_required"] and items[2]["doc_type"] == "notice"


def test_federal_register_regular_run_reads_only_recent_days(monkeypatch):
    asked = []
    monkeypatch.setattr(adapters, "get", lambda url, **kw: asked.append(url) or _R(data={"results": []}))
    adapters.federal_register(BY_KEY["federal_register"], datetime(2020, 1, 1, tzinfo=UTC))
    gte = urllib.parse.parse_qs(urllib.parse.urlsplit(asked[0]).query)["conditions[publication_date][gte]"][0]
    assert (datetime.now(UTC).date() - datetime.fromisoformat(gte).date()).days == BY_KEY["federal_register"].options["recent_days"]
    assert "lte" not in asked[0]


def test_federal_register_archive_goes_month_by_month(monkeypatch):
    windows = []
    monkeypatch.setattr(adapters, "get", lambda url, **kw: windows.append(
        {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items() if "date" in k}) or _R(data={"results": []}))
    list(adapters.archive(BY_KEY["federal_register"], datetime(2025, 1, 15, tzinfo=UTC), now=datetime(2025, 3, 10, tzinfo=UTC)))
    assert [(w["conditions[publication_date][gte]"], w["conditions[publication_date][lte]"]) for w in windows] == [
        ("2025-01-15", "2025-01-31"), ("2025-02-01", "2025-02-28"), ("2025-03-01", "2025-03-31")]


def test_federal_register_is_registered_like_the_others():
    s = BY_KEY["federal_register"]
    assert s.enabled and s.jurisdiction == "US" and s.access_method == "api" and adapters.adapter(s) is adapters.federal_register
    assert adapters.adapter(BY_KEY["dip"]) is adapters.dip  # the other API source keeps its adapter


def test_clean_drops_zero_width_characters():
    assert adapters.clean("​Latest EBA MREL dashboard") == "Latest EBA MREL dashboard"
