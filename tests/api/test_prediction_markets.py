"""Prediction markets (app/prediction_markets, app/routers/prediction_markets.py): parsing of recorded Polymarket and
Kalshi answers, themes from the sources' tags, the strict company match, storage and the API."""
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import exports, freshness, news, worker
from app import prediction_markets as P
from app.db import connect
from app.main import app
from app.prediction_markets.__main__ import store

FX = Path(__file__).resolve().parent.parent / "fixtures" / "r3_sentiment"
client = TestClient(app)


def _fx(name):
    return json.loads((FX / name).read_text("utf-8"))


COMPANIES = [
    {"id": "c-nvda", "slug": "nvidia-corp", "name": "NVIDIA Corporation", "legal_name": None, "lei": None},
    {"id": "c-msft", "slug": "microsoft-corp", "name": "Microsoft Corp", "legal_name": None, "lei": None},
    {"id": "c-aapl", "slug": "apple-inc", "name": "Apple Inc.", "legal_name": None, "lei": None},
    {"id": "c-goog", "slug": "alphabet-inc", "name": "Alphabet Inc.", "legal_name": None, "lei": None},
    {"id": "c-tsla", "slug": "tesla-inc", "name": "Tesla, Inc.", "legal_name": None, "lei": None},
    {"id": "c-sie", "slug": "siemens-ag", "name": "Siemens AG", "legal_name": None, "lei": None},
    {"id": "c-sien", "slug": "siemens-energy-ag", "name": "Siemens Energy AG", "legal_name": None, "lei": None},
    {"id": "c-apx1", "slug": "apex-a", "name": "Apex Holdings Inc.", "legal_name": None, "lei": None},
    {"id": "c-apx2", "slug": "apex-b", "name": "Apex Holdings plc", "legal_name": None, "lei": "X"},
    {"id": "c-fed", "slug": "fed-corp", "name": "Fed Corp", "legal_name": None, "lei": None},
    {"id": "c-next", "slug": "next-plc", "name": "Next plc", "legal_name": None, "lei": None},
]


@pytest.fixture(scope="module")
def aliases():
    return P.alias_index(COMPANIES, news.build_name_index(COMPANIES))


def test_polymarket_binary_markets_and_group_titles():
    ms = P.parse_polymarket_events(_fx("polymarket_events.json"))
    assert ms and all(0 <= m.probability <= 1 for m in ms)
    fed = [m for m in ms if m.event_title == "How many Fed rate cuts in 2026?"]
    assert len(fed) == 5 and "fed-rates" in fed[0].tags and fed[0].url.startswith("https://polymarket.com/event/")
    assert any("(1 (25 bps))" in m.question or "25 bps" in m.question for m in fed)


def test_non_binary_markets_are_skipped():
    ev = [{"id": "1", "slug": "x", "title": "Match", "tags": [], "markets": [
        {"id": "9", "question": "Who wins?", "outcomes": '["Team A", "Team B"]', "outcomePrices": '["0.4", "0.6"]'}]}]
    assert P.parse_polymarket_events(ev) == []
    assert P.parse_polymarket_events({"error": "rate limited"}) == []


def test_themes_need_tag_and_title():
    ms = P.parse_polymarket_events(_fx("polymarket_events.json"))
    fed = next(m for m in ms if m.event_title == "How many Fed rate cuts in 2026?")
    assert P.theme_of(fed) == "fed_rates"
    m = P.Market("polymarket", "1", "Will it rain in Paris?", "u", 0.5, tags=["fed-rates"])
    assert P.theme_of(m) is None                                   # a tag alone is not enough


def test_company_match_is_strict(aliases):
    assert P.match_company("Will NVIDIA be the largest company in the world?", aliases)[0] == "c-nvda"
    assert P.match_company("Tesla deliveries above 500k in Q4?", aliases)[0] == "c-tsla"
    assert P.match_company("Apple or Microsoft largest by market cap?", aliases) is None       # two companies
    assert P.match_company("Will apple prices rise?", aliases) is None                          # not a name
    assert P.match_company("Apex Holdings to be acquired?", aliases) is None                    # two companies share it
    assert P.match_company("Siemens Energy wins order", aliases)[0] == "c-sien"                 # longest match wins
    assert P.match_company("Fed cuts rates in December?", aliases) is None                      # macro word, never a company


def test_common_words_do_not_name_a_company_at_the_start(aliases):
    titles = ["Will Salvador Illa be the next Prime Minister of Spain?", "Next Prime Minister of Spain?", "Next plc to raise its dividend?"]
    common = P.common_words(titles)
    assert "next" in common
    assert P.match_company(titles[1], aliases, common=common) is None
    assert P.match_company("Will Next raise prices? (No Next Chancellor)", aliases, common=common) is None
    assert P.match_company("Tesla deliveries above 500k?", aliases, common=common)[0] == "c-tsla"  # not a common word


def test_elections_only_national_votes_with_volume():
    big = P.Market("polymarket", "1", "Will Jordan Bardella win the 2027 French presidential election?", "u", 0.3, tags=["elections"], volume=5e6)
    noise = P.Market("polymarket", "2", "Will Chris Murphy win the 2028 Democratic presidential nomination?", "u", 0.1, tags=["elections"], volume=2e7)
    small = P.Market("polymarket", "3", "Will X win the 2027 Serbian presidential election?", "u", 0.1, tags=["elections"], volume=20_000.0)
    assert P.theme_of(big) == "elections" and P.theme_of(noise) is None and P.theme_of(small) is None


def test_classify_largest_company_event(aliases):
    ms = P.classify(P.parse_polymarket_events(_fx("polymarket_events.json")), aliases)
    largest = [m for m in ms if m.event_title == "Largest Company end of December 2026?"]
    assert {m.company_id for m in largest} >= {"c-nvda", "c-msft", "c-aapl", "c-goog", "c-tsla"}
    assert all(m.theme == "company" for m in largest)
    assert all(m.theme or m.company_id for m in ms)


def test_kalshi_series_selection_and_markets():
    series = _fx("kalshi_series.json")["series"]
    picked = P.kalshi_series_selection(series)
    tickers = [s["ticker"] for s in picked]
    assert "KXFED" in tickers and "KXCPI" in tickers and "KXCOSTCOHOTDOG" in tickers
    assert not any(s.get("frequency") == "daily" for s in picked)
    fed = next(s for s in picked if s["ticker"] == "KXFED")
    ms = P.parse_kalshi_events(_fx("kalshi_events_fed.json")["events"], fed)
    assert ms and all(m.source == "kalshi" and m.url == "https://kalshi.com/markets/kxfed" for m in ms)
    assert all(P.theme_of(m) == "fed_rates" for m in ms)


def test_kalshi_mid_price_when_no_trade():
    ev = [{"event_ticker": "E", "title": "Fed rate", "markets": [{"ticker": "T", "market_type": "binary", "title": "Fed above 3%?",
                                                                  "last_price_dollars": "0.0000", "yes_bid_dollars": "0.40", "yes_ask_dollars": "0.50"}]}]
    assert P.parse_kalshi_events(ev, {"ticker": "KXFED"})[0].probability == pytest.approx(0.45)


@pytest.fixture
def stored():
    cid = str(uuid.uuid4())
    slug = f"pm-test-{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC)
    with connect() as c:
        c.execute("insert into companies (id, slug, name, country_code) values (%s, %s, 'PM Test Corp', 'US')", (cid, slug))
        tag = uuid.uuid4().hex[:8]
        ms = [P.Market("polymarket", f"t-{tag}-1", "Fed cuts in March? (test)", "https://polymarket.com/event/x", 0.62, theme="fed_rates",
                       volume=500_000.0, tags=["fed-rates"]),
              P.Market("kalshi", f"t-{tag}-2", "PM Test Corp layoffs?", "https://kalshi.com/markets/x", 0.2, theme="company", company_id=cid,
                       match_rule="alias:pm test", volume=50_000.0),
              P.Market("kalshi", f"t-{tag}-3", "Fed thin market (test)", "https://kalshi.com/markets/y", 0.1, theme="fed_rates", volume=10.0)]
        store(c, ms, now)
        c.execute("""insert into prediction_market_days (market_id, day, probability)
                     select id, current_date - 7, 0.5 from prediction_markets where source_id = %s""", (f"t-{tag}-1",))
        c.commit()
    yield slug, tag
    with connect() as c:
        c.execute("delete from prediction_markets where source_id like %s", (f"t-{tag}-%",))
        c.execute("delete from companies where id = %s", (cid,))
        c.commit()


def test_api_lists_by_theme_and_company_and_hides_thin_markets(stored):
    slug, tag = stored
    items = client.get("/v1/prediction-markets?theme=fed_rates&limit=200").json()["items"]
    mine = [i for i in items if "(test)" in i["question"]]
    assert [i["question"] for i in mine] == ["Fed cuts in March? (test)"]                     # the thin one is left out
    assert mine[0]["change_7d"] == pytest.approx(0.12) and mine[0]["theme_label"]
    r = client.get(f"/v1/companies/{slug}/prediction-markets").json()
    assert r["total"] == 1 and r["items"][0]["company"]["slug"] == slug and "not a forecast" in r["disclaimer"]
    h = client.get(f"/v1/prediction-markets/{mine[0]['id']}/history").json()
    assert len(h["days"]) == 2
    assert client.get("/v1/prediction-markets?theme=weather").status_code == 422
    assert client.get("/v1/prediction-markets/999999999/history").status_code == 404


def test_wiring():
    assert {"prediction_markets", "prediction_market_days"} <= exports.EXCLUDED_TABLES
    assert worker.JOBS["prediction_markets"].module == "app.prediction_markets"
    assert "prediction_markets" in freshness.BY_KEY


# ───────────────────────── round four: status from the source, markets that dropped out, stale ─────────────────────────

def test_status_comes_from_the_source():
    base = {"id": "1", "question": "Fed cut?", "outcomes": '["Yes", "No"]', "active": True}
    def poly(**kw):
        return P.parse_polymarket_events([{"id": "e", "slug": "e", "markets": [base | kw]}])[0]
    assert (poly(outcomePrices='["0.4", "0.6"]').status, poly(outcomePrices='["0.4", "0.6"]').result) == ("open", None)
    r = poly(outcomePrices='["1", "0"]', closed=True, umaResolutionStatus="resolved")
    assert (r.status, r.result, r.closed) == ("resolved", "Yes", True)
    assert poly(outcomePrices='["0.4", "0.6"]', closed=True).status == "closed"           # trading ended, outcome open
    assert poly(outcomePrices='["0.4", "0.6"]', archived=True).status == "archived"
    k = {"ticker": "T", "market_type": "binary", "title": "CPI above 3%?", "last_price_dollars": "0.99"}
    assert P.parse_kalshi_events([{"markets": [k | {"status": "active"}]}], {})[0].status == "open"
    s = P.parse_kalshi_events([{"markets": [k | {"status": "settled", "result": "no"}]}], {})[0]
    assert (s.status, s.result) == ("resolved", "No")
    assert P.parse_kalshi_events([{"markets": [k | {"status": "closed"}]}], {})[0].status == "closed"


def test_markets_that_dropped_out_are_read_again_or_marked_stale(stored):
    from datetime import timedelta

    from app.prediction_markets.__main__ import refresh_missing

    slug, tag = stored
    now = datetime.now(UTC)
    with connect() as c:
        # three open markets the listings did not contain any more: one resolved at the source, one unreadable but
        # recent, one unreadable for three days
        c.execute("update prediction_markets set updated_at = %s where source_id = %s", (now - timedelta(hours=12), f"t-{tag}-2"))
        c.execute("update prediction_markets set updated_at = %s where source_id = %s", (now - timedelta(days=3), f"t-{tag}-3"))
        c.commit()

        def fetch(source, source_id):
            if source_id == f"t-{tag}-2":
                return P.Market("kalshi", source_id, "x", "u", 1.0, status="resolved", result="Yes", closed=True, volume=60_000.0)
            raise RuntimeError("not found")
        st = refresh_missing(c, "kalshi", now, fetch=fetch, limit=1000)
        c.commit()
        rows = {r["source_id"]: r for r in c.execute("select source_id, status, result, probability::float8 as p from prediction_markets "
                                                      "where source_id like %s", (f"t-{tag}-%",)).fetchall()}
    assert rows[f"t-{tag}-2"]["status"] == "resolved" and rows[f"t-{tag}-2"]["result"] == "Yes" and rows[f"t-{tag}-2"]["p"] == 1.0
    assert rows[f"t-{tag}-3"]["status"] == "stale" and st["stale"] >= 1
    assert rows[f"t-{tag}-1"]["status"] == "open"                                            # other source: untouched
    r = client.get(f"/v1/companies/{slug}/prediction-markets").json()
    assert r["total"] == 0                                                                    # resolved: not listed as open
    r = client.get(f"/v1/companies/{slug}/prediction-markets?include_closed=true").json()
    assert r["items"][0]["status"] == "resolved" and r["items"][0]["result"] == "Yes"


def test_open_market_not_read_for_two_days_is_not_listed(stored):
    from datetime import timedelta

    slug, tag = stored
    with connect() as c:
        c.execute("update prediction_markets set updated_at = now() - interval '3 days' where source_id = %s", (f"t-{tag}-1",))
        c.commit()
    items = client.get("/v1/prediction-markets?theme=fed_rates&limit=200").json()["items"]
    assert not [i for i in items if i["question"] == "Fed cuts in March? (test)"]
    assert timedelta(days=P.STALE_DAYS) == timedelta(days=2)
