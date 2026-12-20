"""Fundamentals digest (app/digest, app/routers/digests.py): signed tokens, schedule, rendering and size limits,
channel checks and payloads (no real sending: httpx MockTransport and a fake SMTP server), what goes into a digest from
the source tables, dedupe across runs, the job, and the API (subscribe, double opt-in, preview, unsubscribe).
Writes its own rows into the dev/CI database and removes them afterwards."""
from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.digest import channels, content, render, run, schedule, tokens
from app.digest.content import Digest, Event
from app.main import app

client = TestClient(app)
U = UTC


@pytest.fixture(autouse=True)
def _digest_secret(monkeypatch):
    """The digest is off without a secret (no built-in fallback): every test here runs with one."""
    monkeypatch.setenv("DIGEST_SECRET", "test-digest-secret")
    monkeypatch.delenv("DIGEST_SECRET_PREVIOUS", raising=False)
SLACK = "https://hooks.slack.com/services/T000/B000/XXXXXXXX"
DISCORD = "https://discord.com/api/webhooks/123/abc"


# ───────────────────────── tokens ─────────────────────────

def test_link_token_roundtrip_purpose_tamper_expiry():
    sid = str(uuid.uuid4())
    t = tokens.sign("unsub", sid)
    assert tokens.verify(t, "unsub") == sid
    assert tokens.verify(t, "confirm") is None                       # a token is good for its purpose only
    assert tokens.verify(t + "x", "unsub") is None
    p, m = t.split(".")
    other = tokens.sign("unsub", str(uuid.uuid4())).split(".")[0]
    assert tokens.verify(f"{other}.{m}", "unsub") is None             # someone else's id with this MAC
    assert tokens.verify("garbage", "unsub") is None and tokens.verify("", "unsub") is None
    c = tokens.sign("confirm", sid, ttl_s=60, now=1_000_000)
    assert tokens.verify(c, "confirm", now=1_000_030) == sid
    assert tokens.verify(c, "confirm", now=1_000_061) is None         # expired
    assert tokens.verify(tokens.sign("unsub", sid, secret="a"), "unsub", secret="b") is None


def test_manage_token_is_stored_as_hmac():
    t = tokens.new_manage_token()
    assert t.startswith("dg_") and len(t) > 30
    assert tokens.manage_hash(t) == tokens.manage_hash(t) != tokens.manage_hash(t + "1")
    assert t not in tokens.manage_hash(t)


# ───────────────────────── schedule ─────────────────────────

def test_next_slot_daily_twice_weekly_and_dst():
    now = datetime(2026, 12, 14, 5, 0, tzinfo=U)  # Monday 06:00 Berlin
    assert schedule.next_slot(now, "daily", 7, tz="Europe/Berlin") == datetime(2026, 12, 14, 6, 0, tzinfo=U)
    assert schedule.next_slot(datetime(2026, 12, 14, 6, 0, tzinfo=U), "daily", 7, tz="Europe/Berlin") == datetime(2026, 12, 15, 6, 0, tzinfo=U)
    assert schedule.next_slot(datetime(2026, 12, 14, 7, 0, tzinfo=U), "twice_daily", 7, tz="Europe/Berlin") == datetime(2026, 12, 14, 18, 0, tzinfo=U)
    assert schedule.next_slot(now, "weekly", 7, weekday=4, tz="Europe/Berlin") == datetime(2026, 12, 18, 6, 0, tzinfo=U)  # Friday
    assert schedule.next_slot(datetime(2026, 7, 1, 4, 0, tzinfo=U), "daily", 7, tz="Europe/Berlin") == datetime(2026, 7, 1, 5, 0, tzinfo=U)  # CEST
    assert schedule.next_slot(now, "daily", 7, tz="No/Such_Zone") == datetime(2026, 12, 14, 7, 0, tzinfo=U)  # falls back to UTC


def test_window_and_cooldown():
    now = datetime(2026, 12, 14, 6, 0, tzinfo=U)
    assert schedule.window(now, "daily", None) == (now - timedelta(days=1), now)
    assert schedule.window(now, "daily", now - timedelta(hours=24)) == (now - timedelta(hours=27), now)   # 3 h overlap
    assert schedule.window(now, "daily", now - timedelta(days=9)) == (now - timedelta(days=2), now)   # never further back
    assert schedule.window(now, "weekly", now - timedelta(days=30))[0] == now - timedelta(days=8)
    assert schedule.in_cooldown(now, "daily", now - timedelta(hours=5))
    assert not schedule.in_cooldown(now, "daily", now - timedelta(hours=21))
    assert schedule.in_cooldown(now, "weekly", now - timedelta(days=5))
    assert not schedule.in_cooldown(now, "daily", None)


# ───────────────────────── rendering ─────────────────────────

def _digest(n: int = 3, lang: str = "en") -> Digest:
    until = datetime(2026, 12, 14, 6, 0, tzinfo=U)
    evs = []
    sections = list(content.SECTIONS)
    for i in range(n):
        evs.append(Event(sections[i % len(sections)], [f"k:{i}"], f"Headline {i} <script>&", [f"detail line {i} " + "x" * 200],
                         f"https://example.org/f/{i}?a=1&b=2", f"c{i % 7}", f"Company {i % 7} & Co", rank=float(i % 100)))
    return Digest(lang, until - timedelta(days=1), until, {f"c{i}": {"name": f"Company {i}", "slug": f"c{i}"} for i in range(7)}, evs)


LINKS = {"unsubscribe_url": "https://api.example/v1/digests/unsubscribe?token=abc.def", "manage_url": "https://web.example/settings/digest",
         "web_url": "https://web.example"}


def test_email_render_escapes_and_has_unsubscribe():
    r = render.render(_digest(), "email", **LINKS)
    assert "<script>" not in r.html and "&lt;script&gt;" in r.html
    assert "Company 1 &amp; Co" in r.html
    assert LINKS["unsubscribe_url"].replace("&", "&amp;") in r.html and LINKS["unsubscribe_url"] in r.text
    assert "No AI" in r.text
    assert r.subject.startswith("Open Company Facts digest: 3 new items for 3 companies")
    assert len(r.shown) == 3 and not r.dropped


def test_size_limit_drops_least_important_and_says_so():
    dg = _digest(400)
    r = render.render(dg, "email", max_bytes=20_000, **LINKS)
    assert len(r.html.encode()) <= 20_000 and len(r.text.encode()) <= 20_000
    assert r.dropped and len(r.shown) + len(r.dropped) == 400
    assert f"{len(r.dropped)} more items did not fit" in r.text
    worst_shown = min(render._priority(e) for e in r.shown)
    assert all(render._priority(e) <= worst_shown for e in r.dropped)
    assert LINKS["unsubscribe_url"] in r.text                         # the unsubscribe link survives the limit
    big = render.render(dg, "email", **LINKS)                         # default 90 KB (Gmail clips at 102 KB)
    assert len(big.html.encode()) <= 90_000


def test_chat_formats_split_and_escape():
    dg = _digest(120)
    d = render.render(dg, "discord", **LINKS)
    assert 1 <= len(d.messages) <= render.CHAT_MAX_MESSAGES and all(len(m) <= 2000 for m in d.messages)
    assert "](<https://example.org/f/" in "".join(d.messages)  # links without embeds
    assert "Unsubscribe" in d.messages[-1]
    t = render.render(dg, "telegram", **LINKS)
    assert all(len(m) <= 4096 for m in t.messages) and len(t.messages) <= render.CHAT_MAX_MESSAGES
    assert "&lt;script&gt;" in t.messages[0] and "<b>" in t.messages[0]
    s = render.render(dg, "slack", **LINKS)
    assert len(s.messages) == 1 and "&lt;script&gt;&amp;" in s.messages[0] and "<https://example.org/f/" in s.messages[0] and "?a=1&b=2|Headline" in s.messages[0]


def test_german_digest():
    r = render.render(_digest(2, "de"), "email", **LINKS)
    assert r.subject.startswith("Open Company Facts Digest: 2 Neuigkeiten")
    assert "Abmelden" in r.text and "ohne KI" in r.text
    assert content.amount(12_345_678_901, "de", "EUR") == "12,3 Mrd. EUR"
    assert content.amount(12_345_678_901, "en", "EUR") == "12.3 bn EUR"
    assert content.pct(-0.0734, "de") == "−7,3 %"


def test_pack_breaks_between_lines():
    msgs = render.pack(["a" * 10] * 10, 25)
    assert msgs == ["a" * 10 + "\n" + "a" * 10] * 5
    assert render.pack(["b" * 50], 20) == ["b" * 19 + "…"]


# ───────────────────────── channels ─────────────────────────

def test_check_target(monkeypatch):
    monkeypatch.delenv("DIGEST_SMTP_HOST", raising=False)
    monkeypatch.delenv("DIGEST_TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("DIGEST_ANY_WEBHOOK_HOST", raising=False)
    assert "not configured" in channels.check_target("email", "a@example.org")      # off by default
    assert "not configured" in channels.check_target("telegram", "12345")
    assert channels.check_target("slack", SLACK) is None
    assert channels.check_target("slack", "http://hooks.slack.com/services/x") is not None
    assert channels.check_target("slack", "https://evil.example/services/x") is not None
    assert channels.check_target("discord", DISCORD) is None
    assert channels.check_target("discord", "https://discord.com/other") is not None
    assert channels.check_target("discord", "https://u:p@discord.com/api/webhooks/1/a") is not None
    monkeypatch.setenv("DIGEST_TELEGRAM_BOT_TOKEN", "123:abc")
    assert channels.check_target("telegram", "-100123456") is None and channels.check_target("telegram", "@ocf_news") is None
    assert channels.check_target("telegram", "hello world") is not None
    monkeypatch.setenv("DIGEST_SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("DIGEST_SMTP_FROM", "digest@example.org")
    assert channels.check_target("email", "a@example.org") is None
    monkeypatch.setenv("DIGEST_ANY_WEBHOOK_HOST", "1")
    from app import net_guard
    monkeypatch.setattr(net_guard, "resolve", lambda host, port: ["93.184.216.34"])   # no DNS in tests
    assert channels.check_target("slack", "https://chat.example.org/hooks/abc") is None
    assert channels.mask("slack", SLACK).endswith("…") and "XXXXXXXX" not in channels.mask("slack", SLACK)
    assert channels.mask("email", "alice@example.org") == "al…@example.org"


def _mock(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_chat_payloads_and_permanent_errors(monkeypatch):
    monkeypatch.setattr(channels.time, "sleep", lambda s: None)
    seen = []

    def ok(req):
        seen.append((str(req.url), json.loads(req.content)))
        if "telegram" in str(req.url):
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200 if "slack" in str(req.url) else 204, text="ok" if "slack" in str(req.url) else "")

    channels.send_chat("slack", SLACK, ["one"], _mock(ok))
    channels.send_chat("discord", DISCORD, ["a", "b"], _mock(ok))
    monkeypatch.setenv("DIGEST_TELEGRAM_BOT_TOKEN", "123:abc")
    channels.send_chat("telegram", "42", ["<b>x</b>"], _mock(ok))
    assert seen[0] == (SLACK, {"text": "one", "unfurl_links": False, "unfurl_media": False})
    assert seen[1][1]["content"] == "a" and seen[1][1]["allowed_mentions"] == {"parse": []} and seen[1][1]["flags"] == 4
    assert seen[3][0] == "https://api.telegram.org/bot123:abc/sendMessage" and seen[3][1]["parse_mode"] == "HTML"
    with pytest.raises(channels.SendError) as e:
        channels.send_chat("discord", DISCORD, ["x"], _mock(lambda r: httpx.Response(404, text="Unknown Webhook")))
    assert e.value.permanent
    with pytest.raises(channels.SendError) as e:
        channels.send_chat("slack", SLACK, ["x"], _mock(lambda r: httpx.Response(500, text="oops")))
    assert not e.value.permanent
    with pytest.raises(channels.SendError) as e:
        channels.send_chat("slack", SLACK, ["x"], _mock(lambda r: httpx.Response(200, text="no_service")))
    assert e.value.permanent


class FakeSMTP:
    sent: list = []

    def __init__(self, cfg):
        self.cfg = cfg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def login(self, user, password):
        pass

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def test_email_message_headers(monkeypatch):
    monkeypatch.setenv("DIGEST_SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("DIGEST_SMTP_FROM", "digest@example.org")
    FakeSMTP.sent = []
    r = render.render(_digest(), "email", **LINKS)
    channels.deliver({"channel": "email", "target": "bob@example.org"}, r, unsubscribe_url=LINKS["unsubscribe_url"], smtp_factory=FakeSMTP)
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "bob@example.org" and "digest@example.org" in msg["From"]
    assert msg["List-Unsubscribe"] == f"<{LINKS['unsubscribe_url']}>" and msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    types = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in types and "text/html" in types


# ───────────────────────── content from the source tables ─────────────────────────

@pytest.fixture()
def world():
    """A company with one row in every source table the digest reads, inside the window of 'now'."""
    tag = uuid.uuid4().hex[:8]
    now = datetime.now(U).replace(microsecond=0)
    with connect() as conn:
        src = conn.execute("select id from sources order by key limit 1").fetchone()["id"]
        types = {r["code"]: r["id"] for r in conn.execute("select code, id from filing_types").fetchall()}
        cid = conn.execute("insert into companies (slug, name, country_code) values (%s, %s, 'US') returning id::text",
                           (f"digest-test-{tag}", f"Digest Test {tag} AG")).fetchone()["id"]

        def filing(title, code, released, created=None, form=None, status="completed"):
            return conn.execute(
                """insert into filings (company_id, source_id, source_filing_id, source_url, title, released_at, filing_type_id, source_form,
                                        status, created_at, fiscal_year, fiscal_period)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 2026, 'FY') returning id::text""",
                (cid, src, f"{tag}-{uuid.uuid4().hex[:6]}", f"https://example.org/{tag}", title, released, types.get(code), form, status,
                 created or now - timedelta(hours=2))).fetchone()["id"]

        f_ar = filing(f"Annual report {tag}", "AR", now - timedelta(hours=3))
        f_maj = filing(f"Voting rights {tag}", "MAJ", now - timedelta(hours=3))
        filing(f"Old report {tag}", "AR", now - timedelta(days=200))                          # backfill: old release, new row
        filing(f"Failed {tag}", "IR", now - timedelta(hours=3), status="failed")
        f_amend = filing(f"Amended 10-K {tag}", "AR", now - timedelta(hours=1), form="10-K/A")
        f_old = filing(f"Annual report 2024 {tag}", "AR", now - timedelta(days=300), created=now - timedelta(days=300))
        # restatement: revenue FY2025 first from the 2024 report... (earlier filing), now changed by the new annual report
        conn.execute("""insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                      source_filing_id, method, mapping_version, known_from, known_to)
                        values (%s, 'revenue', 2025, 'FY', '2025-12-31', 1000000000, 'USD', %s, 'xbrl', 't', %s, %s)""",
                     (cid, f_old, now - timedelta(days=300), now - timedelta(hours=2)))
        conn.execute("""insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                      source_filing_id, method, mapping_version, known_from)
                        values (%s, 'revenue', 2025, 'FY', '2025-12-31', 950000000, 'USD', %s, 'xbrl', 't', %s)""",
                     (cid, f_ar, now - timedelta(hours=2)))
        # same filing read again with another mapping: no restatement
        conn.execute("""insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                      source_filing_id, method, mapping_version, known_from, known_to)
                        values (%s, 'net_income', 2025, 'FY', '2025-12-31', 50, 'USD', %s, 'xbrl', 'a', %s, %s)""",
                     (cid, f_ar, now - timedelta(hours=3), now - timedelta(hours=2)))
        conn.execute("""insert into financial_values (company_id, line_item_code, fiscal_year, fiscal_period, period_end, value, currency,
                                                      source_filing_id, method, mapping_version, known_from)
                        values (%s, 'net_income', 2025, 'FY', '2025-12-31', 60, 'USD', %s, 'xbrl', 'b', %s)""",
                     (cid, f_ar, now - timedelta(hours=2)))
        for code, shares, person in (("P", 10000, "Jane Buyer"), ("A", 5000, "Award Person"), ("S", 2000, "John Seller")):
            conn.execute("""insert into insider_transactions (company_id, form, filed_on, person_name, relationship, transaction_date,
                                                              transaction_code, shares, price, currency, source_row)
                            values (%s, '4', %s, %s, 'CEO', %s, %s, %s, 12.5, 'USD', %s)""",
                         (cid, now.date(), person, now.date(), code, shares, f"{tag}-{code}"))
        conn.execute("""insert into major_holdings (company_id, holder_name, published_on, total_pct, previous_total_pct, threshold_crossed,
                                                    direction, regulator, source, notice_key)
                        values (%s, 'BlackRock, Inc.', %s, 5.1, 2.9, 5, 'up', 'BaFin', 'test', %s)""", (cid, now.date(), tag))
        conn.execute("""insert into guidance_statements (company_id, filing_id, source_kind, published_at, fiscal_year, metric, kind, low, high,
                                                         currency, sentence, confidence, extractor_version, created_at)
                        values (%s, %s, 'annual_report', %s, 2026, 'revenue', 'range', 10, 11, 'EUR', 'old', 0.9, 't', %s)""",
                     (cid, f_old, now - timedelta(days=60), now - timedelta(days=60)))
        conn.execute("""insert into guidance_statements (company_id, filing_id, source_kind, published_at, fiscal_year, metric, kind, low, high,
                                                         currency, sentence, confidence, extractor_version)
                        values (%s, %s, 'annual_report', %s, 2026, 'revenue', 'range', 11, 12, 'EUR', 'new', 0.9, 't')""",
                     (cid, f_ar, now - timedelta(hours=2)))
        s_old = conn.execute("""insert into consensus_snapshots (company_id, as_of, source_url, format, sha256, retrieved_at)
                                values (%s, %s, 'https://example.org/c1', 'html', %s, %s) returning id""",
                             (cid, date(2026, 10, 1), "a" * 64, now - timedelta(days=30))).fetchone()["id"]
        s_new = conn.execute("""insert into consensus_snapshots (company_id, as_of, source_url, format, sha256, n_analysts, retrieved_at)
                                values (%s, %s, 'https://example.org/c2', 'html', %s, 12, %s) returning id""",
                             (cid, date(2026, 12, 1), "b" * 64, now - timedelta(hours=1))).fetchone()["id"]
        for sid, v in ((s_old, 100.0), (s_new, 104.0)):
            conn.execute("""insert into consensus_values (snapshot_id, metric, label, fiscal_year, mean) values (%s, 'revenue', 'Revenue', 2026, %s)""", (sid, v))
        stories = []
        for imp, title in ((85, f"Big story {tag}"), (20, f"Small story {tag}")):
            st = conn.execute("""insert into news_stories (title, first_seen, last_seen, importance, publisher_count)
                                 values (%s, %s, %s, %s, 3) returning id::text""", (title, now - timedelta(hours=2), now - timedelta(hours=1), imp)).fetchone()["id"]
            conn.execute("""insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at, match_confidence, story_id)
                            values (%s, 'gdelt', 'reuters.com', %s, %s, %s, %s, 0.9, %s)""",
                         (cid, title, f"https://example.org/n/{st}", title.lower(), now - timedelta(hours=2), st))
            stories.append(st)
        conn.execute("""insert into price_move_events (company_id, date, kind, ret, excess_ret, threshold, detected_at)
                        values (%s, %s, 'silent_divergence', -0.08, -0.075, 0.03, %s)""", (cid, now.date() - timedelta(days=1), now - timedelta(hours=1)))
        conn.execute("""insert into holdings_13f_summary (company_id, period_end, holders, value_usd) values (%s, %s, 100, 5e9), (%s, %s, 110, 5.5e9)""",
                     (cid, now.date() - timedelta(days=120), cid, now.date() - timedelta(days=30)))
        fund = conn.execute("""insert into funds (name, accession, report_date, created_at) values (%s, %s, %s, %s) returning id""",
                            (f"Test Fund {tag}", f"acc-{tag}", now.date() - timedelta(days=40), now - timedelta(hours=2))).fetchone()["id"]
        conn.execute("""insert into fund_holdings (fund_id, company_id, issuer_name, value_usd, match_method, match_confidence)
                        values (%s, %s, 'Digest Test', 2500000, 'lei', 1)""", (fund, cid))
        conn.commit()
        yield {"cid": cid, "tag": tag, "now": now, "f_ar": f_ar, "f_maj": f_maj, "f_amend": f_amend, "stories": stories,
               "slug": f"digest-test-{tag}"}
        conn.execute("delete from digest_subscriptions where target like %s or label = %s", (f"%{tag}%", tag))
        conn.execute("delete from news_items where company_id = %s", (cid,))
        conn.execute("delete from news_stories where id = any(%s::uuid[])", (stories,))
        conn.execute("delete from consensus_snapshots where company_id = %s", (cid,))
        conn.execute("delete from insider_transactions where company_id = %s", (cid,))
        conn.execute("delete from guidance_statements where company_id = %s", (cid,))
        conn.execute("delete from financial_values where company_id = %s", (cid,))
        conn.execute("delete from filings where company_id = %s", (cid,))
        conn.execute("delete from funds where accession = %s", (f"acc-{tag}",))
        conn.execute("delete from companies where id = %s", (cid,))
        conn.commit()


def _sub(**kw) -> dict:
    base = {"id": None, "user_id": None, "lang": "en", "cadence": "daily", "sections": [], "min_importance": 60,
            "last_sent_at": None, "last_attempt_at": datetime(2026, 1, 1, tzinfo=U), "channel": "email"}
    return base | kw


def test_content_selection(world):
    now = world["now"]
    with connect() as conn:
        dg = content.collect(conn, _sub(), [{"kind": "company", "ref": world["cid"], "label": None}], now - timedelta(days=1), now + timedelta(minutes=1),
                             web_url="https://web.example")
    by = {}
    for e in dg.events:
        by.setdefault(e.section, []).append(e)
    heads = [e.headline for e in by["filings"]]
    assert any(f"Annual report {world['tag']}" in h for h in heads)
    assert not any("Old report" in h or "Failed" in h for h in heads)                   # backfill and failed filings stay out
    assert any(f"filing:{world['f_maj']}" in e.keys for e in by["holdings"])            # voting-rights filing -> holdings
    assert any(f"filing:{world['f_amend']}" in e.keys for e in by["restatements"])      # 10-K/A -> restatements
    rs = [e for e in by["restatements"] if e.keys[0].startswith("restate:")]
    assert len(rs) == 1 and "1.0 bn USD → 950.0 m USD (−5.0 %)" in rs[0].lines[0]       # net income re-read: no restatement
    ins = by["insiders"][0]
    assert ins.headline == "2 insider transactions" and any("Jane Buyer (CEO) bought 10,000 shares at 12.50 USD" in ln for ln in ins.lines)
    assert not any("Award Person" in ln for ln in ins.lines)                             # awards are not news
    assert any("BlackRock" in e.headline and "2.90 % → 5.10 %" in e.lines[0] for e in by["holdings"])
    g = by["guidance"][0]
    assert g.headline == "Guidance changed" and "revenue 2026 raised: 10–11 EUR → 11–12 EUR" in g.lines[0]
    c = by["consensus"][0]
    assert "Revenue 2026: 100.00 → 104.00 (+4.0 %)" in c.lines[0] and "12 analysts" in c.headline
    assert [e.headline for e in by["stories"]] == [f"Big story {world['tag']}"]          # below min importance: left out
    assert "−8.0 %" in by["price_moves"][0].headline and "no news found" in by["price_moves"][0].headline
    assert any(k.startswith("13f:") for e in by["holdings"] for k in e.keys)
    assert any(e.headline == "1 new N-PORT fund report hold the share" and "2.5 m USD" in e.lines[0] for e in by["holdings"])
    assert all(e.company == f"Digest Test {world['tag']} AG" for e in dg.events if e.company_id == world["cid"])


def test_stories_and_moves_follow_the_r2_news_and_move_rules(world):
    """Aliases of merged stories mark them as sent, look-backs stay out; earnings moves and moves whose headline came later
    are never 'without news'."""
    now, cid = world["now"], world["cid"]
    with connect() as conn:
        big = world["stories"][0]
        old_id = str(uuid.uuid4())
        conn.execute("insert into news_story_aliases (old_id, story_id) values (%s, %s)", (old_id, big))
        look = conn.execute("""insert into news_stories (title, first_seen, last_seen, importance, publisher_count, event_type)
                               values ('Ten years ago', %s, %s, 90, 2, 'retrospective') returning id::text""",
                            (now - timedelta(hours=2), now - timedelta(hours=1))).fetchone()["id"]
        conn.execute("""insert into news_items (company_id, source_key, source_name, title, url, title_norm, published_at, match_confidence, story_id)
                        values (%s, 'gdelt', 'reuters.com', 'Ten years ago', 'https://example.org/n/look', 'ten years ago x', %s, 0.9, %s)""",
                     (cid, now - timedelta(hours=2), look))
        later = conn.execute("select id from news_items where story_id = %s", (big,)).fetchone()["id"]
        conn.execute("""insert into price_move_events (company_id, date, kind, ret, excess_ret, threshold, detected_at)
                        values (%s, %s, 'earnings_move', 0.12, 0.11, 0.03, %s)""", (cid, now.date() - timedelta(days=2), now - timedelta(hours=1)))
        conn.execute("""insert into price_move_events (company_id, date, kind, ret, excess_ret, threshold, detected_at, later_news_id)
                        values (%s, %s, 'silent_divergence', 0.09, 0.08, 0.03, %s, %s)""",
                     (cid, now.date() - timedelta(days=3), now - timedelta(hours=1), later))
        conn.commit()
        try:
            dg = content.collect(conn, _sub(), [{"kind": "company", "ref": cid, "label": None}], now - timedelta(days=1),
                                 now + timedelta(minutes=1), web_url="https://web.example")
            st = [e for e in dg.events if e.section == "stories"]
            assert [e.headline for e in st] == [f"Big story {world['tag']}"]                  # the look-back is left out
            assert f"story:{old_id}" in st[0].keys and f"story:{big}" in st[0].keys
            pm = [e for e in dg.events if e.section == "price_moves"]
            assert len(pm) == 1 and "−8.0 %" in pm[0].headline                               # not the earnings move, not the later-news one
            # sent under the former id: not again
            assert content.dedupe(frozenset({f"story:{old_id}"}), st) == []
        finally:
            conn.execute("delete from price_move_events where company_id = %s and kind = 'earnings_move' or later_news_id = %s", (cid, later))
            conn.execute("delete from news_items where story_id = %s", (look,))
            conn.execute("delete from news_stories where id = %s", (look,))
            conn.execute("delete from news_story_aliases where old_id = %s", (old_id,))
            conn.commit()


def test_first_run_marks_undated_13f_without_showing(world):
    now = world["now"]
    with connect() as conn:
        dg = content.collect(conn, _sub(last_attempt_at=None), [{"kind": "company", "ref": world["cid"], "label": None}],
                             now - timedelta(days=1), now, web_url="https://web.example")
    assert not any(k.startswith("13f:") for e in dg.events for k in e.keys)
    assert any(k.startswith("13f:") for k in dg.baseline_keys)


def test_sections_filter_and_saved_search_resolver(world):
    now = world["now"]

    class FakeResolver:
        def companies(self, kind, params):
            return [world["cid"]]

        def filings(self, kind, params, since):
            return [world["f_ar"]]

    with connect() as conn:
        uid = conn.execute("insert into users (email, auth_provider, auth_subject) values (%s, 'email_code', %s) returning id::text",
                           (f"{world['tag']}@example.org", world["tag"])).fetchone()["id"]
        s1 = conn.execute("insert into saved_searches (user_id, name, query) values (%s, 'My screen', %s) returning id::text",
                          (uid, json.dumps({"kind": "screener", "params": {"index": "DAX"}}))).fetchone()["id"]
        s2 = conn.execute("insert into saved_searches (user_id, name, query) values (%s, 'Annual reports', %s) returning id::text",
                          (uid, json.dumps({"kind": "filings", "params": {"type": ["AR"]}}))).fetchone()["id"]
        conn.commit()
        try:
            items = [{"kind": "saved_search", "ref": s1, "label": None}, {"kind": "saved_search", "ref": s2, "label": None}]
            dg = content.collect(conn, _sub(user_id=uid, sections=["searches", "filings"]), items, now - timedelta(days=1), now + timedelta(minutes=1),
                                 web_url="https://web.example", resolver=FakeResolver())
            secs = {e.section for e in dg.events}
            assert secs <= {"searches", "filings"} and "searches" in secs
            ar = [e for e in dg.events if f"filing:{world['f_ar']}" in e.keys]
            assert len(ar) == 1 and ar[0].section == "searches" and "“Annual reports”" in ar[0].lines[0]   # once, in the first section
            other = content.collect(conn, _sub(user_id=None), items, now - timedelta(days=1), now + timedelta(minutes=1), web_url="w",
                                    resolver=FakeResolver())
            assert other.empty and len(other.notes) == 2                                                 # not the owner: nothing
        finally:
            conn.execute("delete from users where id = %s", (uid,))
            conn.commit()


# ───────────────────────── the job: send once, dedupe, failures ─────────────────────────

def _insert_sub(conn, tag: str, channel="slack", target=SLACK, **kw) -> str:
    sid = conn.execute(
        """insert into digest_subscriptions (manage_hash, label, channel, target, status, next_due_at, cadence, send_hour, timezone)
           values (%s, %s, %s, %s, 'active', %s, 'daily', 7, 'UTC') returning id::text""",
        (uuid.uuid4().hex, tag, channel, target, kw.get("due", datetime.now(U) - timedelta(minutes=1)))).fetchone()["id"]
    return sid


def test_job_sends_once_then_dedupes(world, monkeypatch):
    monkeypatch.setattr(channels.time, "sleep", lambda s: None)
    posts = []

    def handler(req):
        posts.append(json.loads(req.content)["text"])
        return httpx.Response(200, text="ok")

    with connect() as conn:
        sid = _insert_sub(conn, world["tag"])
        conn.execute("insert into digest_items (subscription_id, kind, ref) values (%s, 'company', %s)", (sid, world["cid"]))
        conn.commit()
    now = world["now"] + timedelta(minutes=5)
    stats = run.run(now=now, client=_mock(handler))
    assert stats.get("sent", 0) >= 1 and len(posts) >= 1
    assert f"Annual report {world['tag']}" in "".join(posts) and "Unsubscribe" in posts[-1]
    with connect() as conn:
        sub = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id = %s", (sid,)).fetchone()
        assert sub["last_sent_at"] == now and sub["next_due_at"] > now and sub["fail_count"] == 0
        keys = {r["event_key"] for r in conn.execute("select event_key from digest_sent_events where subscription_id = %s", (sid,))}
        assert f"filing:{world['f_ar']}" in keys
        log = conn.execute("select status, items from digest_sends where subscription_id = %s", (sid,)).fetchall()
        assert log[0]["status"] == "sent" and log[0]["items"] > 3
        # due again (forced) a day later with a widened window: nothing new -> nothing sent
        later = now + timedelta(days=1)
        conn.execute("update digest_subscriptions set next_due_at = %s, last_sent_at = %s where id = %s", (later, now - timedelta(days=2), sid))
        conn.commit()
    n = len(posts)
    assert run.run(now=later, client=_mock(handler)).get("empty", 0) >= 1
    assert len(posts) == n


def test_job_cooldown_retry_and_pause(world, monkeypatch):
    with connect() as conn:
        sid = _insert_sub(conn, world["tag"], channel="discord", target=DISCORD)
        conn.execute("insert into digest_items (subscription_id, kind, ref) values (%s, 'company', %s)", (sid, world["cid"]))
        conn.commit()
        sub = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id = %s", (sid,)).fetchone()
        now = world["now"] + timedelta(minutes=5)
        assert run.process_one(conn, sub | {"last_sent_at": now - timedelta(hours=3)}, now) == "cooldown"
        out = run.process_one(conn, sub, now, client=_mock(lambda r: httpx.Response(500, text="down")))
        assert out == "retry"
        sub = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id = %s", (sid,)).fetchone()
        assert sub["fail_count"] == 1 and sub["next_due_at"] == now + run.RETRY_AFTER and sub["status"] == "active"
        assert not conn.execute("select 1 from digest_sent_events where subscription_id = %s and event_key like 'filing:%%'",
                                (sid,)).fetchone()  # nothing marked as sent
        out = run.process_one(conn, sub, now, client=_mock(lambda r: httpx.Response(404, text="Unknown Webhook")))
        assert out == "paused"
        assert conn.execute("select status from digest_subscriptions where id = %s", (sid,)).fetchone()["status"] == "paused"
        conn.commit()


# ───────────────────────── API ─────────────────────────

def test_api_subscribe_manage_preview_unsubscribe(world, monkeypatch):
    monkeypatch.delenv("DIGEST_SMTP_HOST", raising=False)
    opts = client.get("/v1/digests/options").json()
    assert opts["channels"]["email"] is False and opts["channels"]["slack"] is True
    assert [s["key"] for s in opts["sections"]][0] == "restatements"
    body = {"channel": "slack", "target": SLACK + world["tag"], "label": world["tag"], "cadence": "twice_daily", "send_hour": 8,
            "timezone": "Europe/Berlin", "items": [{"kind": "company", "ref": world["slug"]}, {"kind": "index", "ref": "dax"}]}
    codes = _capture_codes(monkeypatch)
    r = client.post("/v1/digests", json=body)
    assert r.status_code == 201, r.text
    d = r.json()
    tok, sid = d["manage_token"], d["id"]
    # a chat target is confirmed like an e-mail address: pending until the code posted to the chat is entered
    assert d["status"] == "pending" and d["next_due_at"] is None and world["tag"] not in d["target"]
    assert len(codes) == 1 and codes[0][0] == body["target"]
    assert {(i["kind"], i["ref"]) for i in d["items"]} == {("company", world["cid"]), ("index", "DAX")}
    assert client.get(f"/v1/digests/{sid}").status_code == 404                              # no token
    assert client.get(f"/v1/digests/{sid}", headers={"X-Digest-Token": "dg_wrong"}).status_code == 404
    h = {"X-Digest-Token": tok}
    assert client.post(f"/v1/digests/{sid}/test", headers=h).status_code == 409             # no test message before confirmation
    assert client.post(f"/v1/digests/{sid}/verify", headers=h, json={"code": "000000" if codes[0][1] != "000000" else "111111"}).status_code == 422
    v = client.post(f"/v1/digests/{sid}/verify", headers=h, json={"code": codes[0][1]})
    assert v.status_code == 200 and v.json()["status"] == "active" and v.json()["next_due_at"] and v.json()["confirmed_at"]
    assert client.get(f"/v1/digests/{sid}", headers=h).json()["cadence"] == "twice_daily"
    u = client.post(f"/v1/digests/{sid}", headers=h, json={"lang": "de", "paused": True, "items": [{"kind": "company", "ref": world["cid"]}]})
    assert u.status_code == 200 and u.json()["status"] == "paused" and u.json()["lang"] == "de" and len(u.json()["items"]) == 1
    u = client.post(f"/v1/digests/{sid}", headers=h, json={"paused": False})
    assert u.json()["status"] == "active" and u.json()["next_due_at"]
    p = client.get(f"/v1/digests/{sid}/preview?format=json", headers=h).json()
    assert p["items"] >= 5 and any(e["section"] == "restatements" for e in p["events"])
    html = client.get(f"/v1/digests/{sid}/preview?format=html", headers=h)
    assert html.headers["content-type"].startswith("text/html") and "Neue Veröffentlichungen" in html.text
    assert "default-src 'none'" in html.headers["content-security-policy"]
    txt = client.get(f"/v1/digests/{sid}/preview?format=discord", headers=h).json()
    assert all(len(m) <= 2000 for m in txt["messages"])
    with connect() as conn:                                                                  # the preview marked nothing
        assert not conn.execute("select 1 from digest_sent_events where subscription_id = %s", (sid,)).fetchone()
    unsaved = client.post("/v1/digests/preview?format=text", json={"items": [{"kind": "company", "ref": world["slug"]}], "sections": ["guidance"]})
    assert unsaved.status_code == 200 and "Guidance changes" in unsaved.text and "New filings" not in unsaved.text
    assert client.post("/v1/digests/preview", json={"items": [{"kind": "company", "ref": "no-such-company-xyz"}]}).status_code == 422
    # unsubscribe: the GET page only shows a button (link scanners), the POST (one-click) unsubscribes
    utok = tokens.sign("unsub", sid)
    page = client.get(f"/v1/digests/unsubscribe?token={utok}")
    assert page.status_code == 200 and 'method="post"' in page.text
    assert client.get(f"/v1/digests/{sid}", headers=h).json()["status"] == "active"
    one = client.post(f"/v1/digests/unsubscribe?token={utok}", content="List-Unsubscribe=One-Click",
                      headers={"content-type": "application/x-www-form-urlencoded"})
    assert one.status_code == 200
    assert client.get(f"/v1/digests/{sid}", headers=h).json()["status"] == "unsubscribed"
    assert client.post("/v1/digests/unsubscribe", data={"token": "bad"}).status_code == 400
    assert client.delete(f"/v1/digests/{sid}", headers=h).status_code == 204
    assert client.get(f"/v1/digests/{sid}", headers=h).status_code == 404


def test_api_email_double_opt_in(world, monkeypatch):
    target = f"{world['tag']}@example.org"
    monkeypatch.delenv("DIGEST_SMTP_HOST", raising=False)
    r = client.post("/v1/digests", json={"channel": "email", "target": target, "label": world["tag"]})
    assert r.status_code == 422 and "not configured" in r.text                                 # e-mail is off by default
    monkeypatch.setenv("DIGEST_SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("DIGEST_SMTP_FROM", "digest@example.org")
    from app.routers import digests as rd
    monkeypatch.setattr(rd, "_send_confirmation", lambda sid: None)                          # no SMTP in tests
    assert client.post("/v1/digests", json={"channel": "email", "target": "not-an-address"}).status_code == 422
    r = client.post("/v1/digests", json={"channel": "email", "target": target, "label": world["tag"], "lang": "de",
                                         "items": [{"kind": "company", "ref": world["slug"]}]})
    assert r.status_code == 201
    d = r.json()
    again = client.post("/v1/digests", json={"channel": "email", "target": target, "label": world["tag"]})
    assert again.status_code == 409                                                            # one confirmation mail a day
    assert d["status"] == "pending" and d["next_due_at"] is None and d["target"].startswith(target[:2] + "…")
    FakeSMTP.sent = []
    stats = run.run(now=datetime.now(U), smtp_factory=FakeSMTP, client=_mock(_chat_ok))         # the job sends the confirmation mail only
    assert stats.get("confirm_sent", 0) >= 1
    mail = [m for m in FakeSMTP.sent if m["To"] == target]
    assert len(mail) == 1 and "bestätigen" in mail[0]["Subject"]
    link = next(ln for ln in mail[0].get_body(("plain",)).get_content().splitlines() if "/v1/digests/confirm?token=" in ln)
    ctok = link.split("token=", 1)[1].strip()
    page = client.get(f"/v1/digests/confirm?token={ctok}")
    assert page.status_code == 200 and 'method="post"' in page.text
    assert client.get(f"/v1/digests/{d['id']}", headers={"X-Digest-Token": d["manage_token"]}).json()["status"] == "pending"
    ok = client.post("/v1/digests/confirm", data={"token": ctok})
    assert ok.status_code == 200 and "Danke" in ok.text
    got = client.get(f"/v1/digests/{d['id']}", headers={"X-Digest-Token": d["manage_token"]}).json()
    assert got["status"] == "active" and got["confirmed_at"] and got["next_due_at"]
    assert client.get("/v1/digests/confirm?token=" + tokens.sign("unsub", d["id"])).status_code == 400   # wrong purpose


# ───────────────────────── round four: confirmation of chat targets, partial sends, secrets, SSRF ─────────────────────────

def _chat_ok(req):
    if "telegram" in str(req.url):
        return httpx.Response(200, json={"ok": True})
    return httpx.Response(200, text="ok")


def _capture_codes(monkeypatch) -> list[tuple[str, str]]:
    """Replaces the chat sender: [(target, code)] of every confirmation message, nothing goes out."""
    import re

    got: list[tuple[str, str]] = []

    def fake(channel, target, messages, client=None, cfg=None, *, start=0, on_sent=None):
        for i in range(start, len(messages)):
            m = re.search(r"\b(\d{6})\b", messages[i])
            got.append((target, m.group(1) if m else ""))
            if on_sent:
                on_sent(i)
    monkeypatch.setattr(channels, "send_chat", fake)
    return got


def test_chat_confirmation_limits_and_attempts(world, monkeypatch):
    codes = _capture_codes(monkeypatch)
    target = SLACK + "lim" + world["tag"]
    body = {"channel": "slack", "target": target, "label": world["tag"], "items": [{"kind": "company", "ref": world["slug"]}]}
    r = client.post("/v1/digests", json=body)
    assert r.status_code == 201 and r.json()["status"] == "pending" and len(codes) == 1
    d = r.json()
    h = {"X-Digest-Token": d["manage_token"]}
    again = client.post("/v1/digests", json=body)
    assert again.status_code == 409 and "24 hours" in again.json()["detail"]          # one code per chat and day
    assert len(codes) == 1
    assert client.post(f"/v1/digests/{d['id']}/confirm-again", headers=h).status_code == 429
    wrong = "000000" if codes[0][1] != "000000" else "111111"
    for _ in range(rd_mod().CODE_ATTEMPTS):
        assert client.post(f"/v1/digests/{d['id']}/verify", headers=h, json={"code": wrong}).status_code == 422
    assert client.post(f"/v1/digests/{d['id']}/verify", headers=h, json={"code": codes[0][1]}).status_code == 429  # locked
    # at most 3 digests per chat target
    other = SLACK + "max" + world["tag"]
    with connect() as conn:
        for _ in range(3):
            _insert_sub(conn, world["tag"], target=other)
        conn.commit()
    full = client.post("/v1/digests", json=body | {"target": other})
    assert full.status_code == 409 and "At most 3" in full.json()["detail"]


def rd_mod():
    from app.routers import digests as rd
    return rd


def test_confirmation_is_claimed_once(world, monkeypatch):
    codes = _capture_codes(monkeypatch)
    with connect() as conn:
        sid = conn.execute("""insert into digest_subscriptions (manage_hash, label, channel, target, status)
                              values (%s, %s, 'discord', %s, 'pending') returning id::text""",
                           (uuid.uuid4().hex, world["tag"], DISCORD + world["tag"])).fetchone()["id"]
        conn.commit()
        sub = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id = %s", (sid,)).fetchone()
        now = datetime.now(U)
        assert run.send_confirmation(conn, sub, now) is True
        assert run.send_confirmation(conn, sub, now) is None       # the same stale row (background task and job): not twice
        conn.commit()
    assert len(codes) == 1


def _outbox_sub(conn, world, channel="discord", target=None) -> dict:
    sid = _insert_sub(conn, world["tag"], channel=channel, target=target or DISCORD + "box" + world["tag"])
    conn.commit()
    return conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id = %s", (sid,)).fetchone()


def test_partial_send_resumes_with_the_missing_messages(world, monkeypatch):
    monkeypatch.setattr(channels.time, "sleep", lambda s: None)
    dg = _digest(3)
    builds = []

    def fake_build(conn, sub, items, now, channel=None, resolver=None):
        builds.append(1)
        return dg, render.Rendered("s", "t", None, ["m1", "m2", "m3"], shown=list(dg.events))
    monkeypatch.setattr(run, "build", fake_build)
    posts, fail = [], {"m2": 1}

    def handler(req):
        m = json.loads(req.content)["content"]
        if fail.get(m):
            fail[m] -= 1
            return httpx.Response(500, text="down")
        posts.append(m)
        return httpx.Response(204)
    with connect() as conn:
        sub = _outbox_sub(conn, world)
        now = world["now"]
        assert run.process_one(conn, sub, now, client=_mock(handler)) == "retry"
        conn.commit()
        assert posts == ["m1"]
        box = conn.execute("select sent_parts, parts from digest_outbox where subscription_id = %s", (sub["id"],)).fetchone()
        assert box["sent_parts"] == 1 and box["parts"] == 3
        sub = conn.execute(f"select {run.SUB_COLS} from digest_subscriptions where id = %s", (sub["id"],)).fetchone()
        assert run.process_one(conn, sub, now + run.RETRY_AFTER, client=_mock(handler)) == "sent"
        conn.commit()
        assert posts == ["m1", "m2", "m3"] and len(builds) == 1          # m1 once; the stored messages, not a new build
        assert not conn.execute("select 1 from digest_outbox where subscription_id = %s", (sub["id"],)).fetchone()
        keys = {r["event_key"] for r in conn.execute("select event_key from digest_sent_events where subscription_id = %s", (sub["id"],))}
        assert keys >= {"k:0", "k:1", "k:2"}


def test_error_after_sending_does_not_send_again(world, monkeypatch):
    monkeypatch.setattr(channels.time, "sleep", lambda s: None)
    dg = _digest(2)
    monkeypatch.setattr(run, "build", lambda conn, sub, items, now, channel=None, resolver=None:
                        (dg, render.Rendered("s", "t", None, ["a", "b"], shown=list(dg.events))))
    posts = []

    def handler(req):
        posts.append(json.loads(req.content)["content"])
        return httpx.Response(204)
    real_remember, boom = run._remember, {"n": 0}

    def remember(conn, sid, keys, now):
        if keys and keys[0].startswith("k:") and boom["n"] == 0:
            boom["n"] += 1
            raise RuntimeError("database hiccup after sending")
        return real_remember(conn, sid, keys, now)
    monkeypatch.setattr(run, "_remember", remember)
    with connect() as conn:
        sub = _outbox_sub(conn, world, target=DISCORD + "crash" + world["tag"])
    now = world["now"] + timedelta(minutes=5)
    run.run(now=now, client=_mock(handler))                       # sends a and b, then fails: rolled back, counted
    assert posts == ["a", "b"]
    with connect() as conn:
        s = conn.execute("select fail_count, status, next_due_at, last_error from digest_subscriptions where id = %s", (sub["id"],)).fetchone()
        assert s["fail_count"] == 1 and s["status"] == "active" and "internal error" in s["last_error"]
        conn.execute("update digest_subscriptions set next_due_at = %s where id = %s", (now, sub["id"]))
        conn.commit()
    run.run(now=now + timedelta(minutes=1), client=_mock(handler))
    assert posts == ["a", "b"]                                    # nothing sent twice; the outbox is completed
    with connect() as conn:
        s = conn.execute("select fail_count, last_sent_at from digest_subscriptions where id = %s", (sub["id"],)).fetchone()
        assert s["fail_count"] == 0 and s["last_sent_at"] == dg.until


def test_unexpected_errors_pause_after_n(world, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(run, "build", broken)
    with connect() as conn:
        sub = _outbox_sub(conn, world, target=DISCORD + "err" + world["tag"])
        conn.execute("update digest_subscriptions set fail_count = %s where id = %s", (run.PAUSE_AFTER_FAILURES - 1, sub["id"]))
        conn.commit()
    run.run(now=world["now"] + timedelta(minutes=5), client=_mock(_chat_ok))
    with connect() as conn:
        s = conn.execute("select status, fail_count, next_due_at from digest_subscriptions where id = %s", (sub["id"],)).fetchone()
    assert s["status"] == "paused" and s["fail_count"] == run.PAUSE_AFTER_FAILURES and s["next_due_at"] is None


def test_no_secret_switches_the_digest_off(monkeypatch):
    monkeypatch.delenv("DIGEST_SECRET", raising=False)
    monkeypatch.delenv("API_KEY_PEPPER", raising=False)
    monkeypatch.setenv("ADMIN_TOKEN", "an-admin-token-is-no-signing-secret")
    from app.digest.config import config
    assert not config().enabled
    with pytest.raises(tokens.DigestDisabled):
        tokens.sign("unsub", str(uuid.uuid4()))
    assert client.get("/v1/digests/options").json()["enabled"] is False
    r = client.post("/v1/digests", json={"channel": "slack", "target": SLACK})
    assert r.status_code == 503 and "DIGEST_SECRET" in r.json()["detail"]
    assert client.get("/v1/digests/unsubscribe?token=x").status_code == 503
    assert run.run() == {"disabled": 1}


def test_secret_rotation_keeps_links_and_manage_tokens(world, monkeypatch):
    monkeypatch.setenv("DIGEST_SECRET", "old-secret")
    sid = str(uuid.uuid4())
    old_link = tokens.sign("unsub", sid)
    tok = tokens.new_manage_token()
    old_hash = tokens.manage_hash(tok)
    with connect() as conn:
        real = conn.execute("""insert into digest_subscriptions (manage_hash, label, channel, target, status)
                               values (%s, %s, 'slack', %s, 'paused') returning id::text""", (old_hash, world["tag"], SLACK + "rot" + world["tag"])).fetchone()["id"]
        conn.commit()
    monkeypatch.setenv("DIGEST_SECRET", "new-secret")
    assert tokens.verify(old_link, "unsub") is None                       # without the previous secret: invalid
    monkeypatch.setenv("DIGEST_SECRET_PREVIOUS", "old-secret")
    assert tokens.verify(old_link, "unsub") == sid                        # rotation: still valid
    assert tokens.verify(tokens.sign("unsub", sid), "unsub") == sid
    assert client.get(f"/v1/digests/{real}", headers={"X-Digest-Token": tok}).status_code == 200
    with connect() as conn:                                               # stored again under the new secret
        assert conn.execute("select manage_hash from digest_subscriptions where id = %s", (real,)).fetchone()["manage_hash"] != old_hash
    monkeypatch.delenv("DIGEST_SECRET_PREVIOUS")
    assert client.get(f"/v1/digests/{real}", headers={"X-Digest-Token": tok}).status_code == 200


def test_forms_post_to_the_public_api_address(monkeypatch):
    monkeypatch.setenv("DIGEST_API_URL", "https://example.org/ocf-api/")
    page = client.get("/v1/digests/unsubscribe?token=" + tokens.sign("unsub", str(uuid.uuid4())))
    assert page.status_code == 200
    # the subscription does not exist: no form; with one it posts to the absolute address
    from app.routers.digests import _action
    assert _action("/v1/digests/unsubscribe") == "https://example.org/ocf-api/v1/digests/unsubscribe"


def test_telegram_lines_are_cut_with_valid_html():
    line = "<b>" + "x" * 50 + "</b> <a href=\"https://e.org/?a=1&amp;b=2\">" + "y &amp; z " * 30 + "</a>"
    cut = render.cut_html(line, 80)
    assert len(cut) <= 80 and cut.count("<a ") == cut.count("</a>") and cut.count("<b>") == cut.count("</b>")
    assert "&am…" not in cut and not cut.rstrip("</ab>").endswith("&")
    msgs = render.pack([line], 80, render.cut_html)
    assert msgs == [cut]
    assert render.cut_html("short", 80) == "short"


def test_saved_searches_run_as_internal_calls(monkeypatch):
    import dataclasses

    from app.core import middleware
    from app.core.config import settings as real
    s = dataclasses.replace(real(), rate_trusted_ips=[], rate_anon_per_min=1)
    monkeypatch.setattr(middleware, "settings", lambda: s)
    anon = TestClient(app)
    codes = [anon.get("/v1/digests/options").status_code for _ in range(3)]
    assert 429 in codes                                                   # an anonymous loop runs into the limit
    internal = TestClient(content._internal(app))
    assert {internal.get("/v1/digests/options").status_code for _ in range(5)} == {200}


def test_ssrf_guard_blocks_internal_addresses_everywhere(monkeypatch):
    from app import net_guard

    for ip in ("127.0.0.1", "10.1.2.3", "192.168.0.10", "169.254.169.254", "100.64.0.1", "::1", "fe80::1", "fd00::1",
               "::ffff:127.0.0.1", "64:ff9b::a9fe:a9fe", "0.0.0.0", "224.0.0.1"):
        assert net_guard.blocked_ip(ip), ip
    assert not net_guard.blocked_ip("93.184.216.34") and not net_guard.blocked_ip("2606:2800:220:1:248:1893:25c8:1946")
    monkeypatch.delenv("OPENCOMPANYFACTS_ENV", raising=False)                # not production: still blocked
    monkeypatch.setenv("DIGEST_ANY_WEBHOOK_HOST", "1")
    answers = {"hooks.example.org": ["93.184.216.34"], "rebind.example.org": ["93.184.216.34", "127.0.0.1"]}
    monkeypatch.setattr(net_guard, "resolve", lambda host, port: answers.get(host, ["10.0.0.1"]))
    assert channels.check_target("slack", "https://hooks.example.org/x") is None
    assert "private" in channels.check_target("slack", "https://rebind.example.org/x")
    assert "private" in channels.check_target("slack", "https://internal.example.org/x")
    assert channels.check_target("slack", "https://127.0.0.1/x") and channels.check_target("slack", "https://metadata.google.internal/x")
    # at send time the connection resolves again: an address that turned private is not dialled (DNS rebinding)
    answers["hooks.example.org"] = ["169.254.169.254"]
    from app import robots_gate

    c = net_guard.guarded_client(2)
    assert c.follow_redirects is False
    with robots_gate.exempt("test: no robots.txt lookup"):
        with pytest.raises(httpx.ConnectError) as e:
            c.post("https://hooks.example.org/x", json={})
        assert "private" in str(e.value)
        with pytest.raises(channels.SendError) as se:
            channels.send_chat("slack", "https://hooks.example.org/x", ["hi"])    # the default client is the guarded one
        assert "private" in str(se.value)


def test_a_failed_code_send_does_not_block_a_new_code(world, monkeypatch):
    def down(channel, target, messages, client=None, cfg=None, *, start=0, on_sent=None):
        raise channels.SendError("bot blocked")
    monkeypatch.setattr(channels, "send_chat", down)
    r = client.post("/v1/digests", json={"channel": "discord", "target": DISCORD + "fail" + world["tag"], "label": world["tag"],
                                         "items": [{"kind": "company", "ref": world["slug"]}]})
    assert r.status_code == 201 and r.json()["status"] == "pending"
    h = {"X-Digest-Token": r.json()["manage_token"]}
    assert client.post(f"/v1/digests/{r.json()['id']}/confirm-again", headers=h).status_code == 502   # tried again, failed again
    codes = _capture_codes(monkeypatch)
    assert client.post(f"/v1/digests/{r.json()['id']}/confirm-again", headers=h).status_code == 200   # nothing had arrived: allowed
    assert len(codes) == 1
    assert client.post(f"/v1/digests/{r.json()['id']}/confirm-again", headers=h).status_code == 429   # one code per chat and day
