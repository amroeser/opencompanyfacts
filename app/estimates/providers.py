"""Estimates providers. Each maps a provider's documented response onto Consensus / Ratings / PriceTarget.

Built against the providers' public documentation (links per class). No live credentials were available while
writing them, so the tests use responses written by hand from the documented schemas (tests/api/test_estimates.py,
labelled as such). An operator who connects a provider should run Settings > Data sources > Test once and report
mismatches.

Symbols: Finnhub and Financial Modeling Prep take exchange-suffixed tickers (SAP.DE, AAPL) like Yahoo, so the price
module's MIC mapping is reused. FactSet and LSEG accept ISINs, which avoids guessing a local symbol.
"""
from __future__ import annotations

from datetime import UTC, date, datetime

import httpx

from app.core.source_keys import get_key
from app.i18n import tl
from app.estimates import (
    Consensus,
    EstimatesResult,
    EstimatesUnavailable,
    Instrument,
    PriceTarget,
    Ratings,
)

TIMEOUT = 20.0
UA = "opencompanyfacts/0.1 (estimates adapter)"


def _f(v) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def _i(v) -> int | None:
    f = _f(v)
    return None if f is None else int(round(f))


def _need(name: str) -> str:
    v = get_key(name)
    if not v:
        raise EstimatesUnavailable("missing_key", tl(f"{name} is not set (Settings > Data sources & API keys)",
                                                     f"{name} ist nicht gesetzt (Einstellungen > Datenquellen & API-Schlüssel)"))
    return v


def _today() -> str:
    return date.today().isoformat()


def ratings_mean(sb, b, h, s, ss) -> float | None:
    """Mean on the common 1 (strong buy) .. 5 (strong sell) scale from the five counts."""
    counts = [x or 0 for x in (sb, b, h, s, ss)]
    n = sum(counts)
    if not n:
        return None
    return round(sum((i + 1) * c for i, c in enumerate(counts)) / n, 2)


def ratings_label(mean: float | None) -> str | None:
    if mean is None:
        return None
    for limit, label in ((1.5, "Strong buy"), (2.5, "Buy"), (3.5, "Hold"), (4.5, "Sell")):
        if mean < limit:
            return label
    return "Strong sell"


def suffixed_symbol(inst: Instrument) -> str:
    from app.prices import yahoo_symbol
    sym = yahoo_symbol(inst.ticker, inst.mic) if inst.ticker else None
    if not sym:
        raise EstimatesUnavailable("no_symbol", tl("No exchange listing known for this company, so the provider cannot be queried",
                                                   "Für dieses Unternehmen ist keine Börsennotierung bekannt, der Anbieter lässt sich daher nicht abfragen"))
    return sym


class Provider:
    key = ""

    def fetch(self, inst: Instrument) -> EstimatesResult:  # pragma: no cover - interface
        raise NotImplementedError


class FakeProvider(Provider):
    """Deterministic numbers for tests and demos. Never offered on the settings page."""
    key = "fake"

    def fetch(self, inst: Instrument) -> EstimatesResult:
        seed = sum(ord(ch) for ch in inst.company_id) % 50
        year = date.today().year
        cons = [Consensus("eps", f"FY{year + k}", f"{year + k}-12-31", 5.0 + seed / 10 + k, 5.0 + seed / 10 + k,
                          6.0 + seed / 10 + k, 4.0 + seed / 10 + k, 20 - k, "EUR", _today()) for k in (0, 1)]
        cons += [Consensus("revenue", f"FY{year}", f"{year}-12-31", 30e9 + seed * 1e8, None, 32e9, 28e9, 18, "EUR", _today())]
        mean = ratings_mean(8, 10, 5, 1, 0)
        return EstimatesResult(
            provider=self.key, instrument=inst.isin or inst.ticker or inst.company_id, consensus=cons,
            ratings=Ratings(8, 10, 5, 1, 0, mean, ratings_label(mean), _today()),
            price_target=PriceTarget(120.0 + seed, 118.0 + seed, 150.0 + seed, 90.0 + seed, 22, "EUR", _today()),
            notes=["Fake provider: invented numbers for tests."])


class FinnhubProvider(Provider):
    """Finnhub REST, https://finnhub.io/docs/api: /stock/recommendation (free tier), /stock/price-target,
    /stock/eps-estimate and /stock/revenue-estimate (premium). Missing premium endpoints are reported as notes."""
    key = "finnhub"
    base = "https://finnhub.io/api/v1"

    def fetch(self, inst: Instrument, client: httpx.Client | None = None) -> EstimatesResult:
        token = _need("FINNHUB_API_KEY")
        sym = suffixed_symbol(inst)
        res = EstimatesResult(provider=self.key, instrument=sym)
        own = client is None
        client = client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA})
        try:
            def get(path: str, **params):
                r = client.get(f"{self.base}{path}", params={"symbol": sym, **params},
                               headers={"X-Finnhub-Token": token})
                if r.status_code in (401, 403):
                    res.notes.append(f"{path}: not included in this Finnhub plan (HTTP {r.status_code})")
                    return None
                r.raise_for_status()
                return r.json()

            rec = get("/stock/recommendation")
            if rec:
                last = sorted(rec, key=lambda x: x.get("period") or "")[-1]
                m = ratings_mean(last.get("strongBuy"), last.get("buy"), last.get("hold"), last.get("sell"), last.get("strongSell"))
                res.ratings = Ratings(_i(last.get("strongBuy")), _i(last.get("buy")), _i(last.get("hold")),
                                      _i(last.get("sell")), _i(last.get("strongSell")), m, ratings_label(m), last.get("period"))
            pt = get("/stock/price-target")
            if pt and pt.get("targetMean") is not None:
                res.price_target = PriceTarget(_f(pt.get("targetMean")), _f(pt.get("targetMedian")), _f(pt.get("targetHigh")),
                                               _f(pt.get("targetLow")), _i(pt.get("numberAnalysts")), pt.get("currency"),
                                               (pt.get("lastUpdated") or "")[:10] or None)
            for path, metric, avg, hi, lo in (("/stock/eps-estimate", "eps", "epsAvg", "epsHigh", "epsLow"),
                                              ("/stock/revenue-estimate", "revenue", "revenueAvg", "revenueHigh", "revenueLow")):
                d = get(path, freq="annual")
                for row in (d or {}).get("data", [])[:4]:
                    res.consensus.append(Consensus(metric, f"FY{row.get('year') or str(row.get('period', ''))[:4]}",
                                                   row.get("period"), _f(row.get(avg)), None, _f(row.get(hi)), _f(row.get(lo)),
                                                   _i(row.get("numberAnalysts")), None, _today()))
        finally:
            if own:
                client.close()
        return res


class FMPProvider(Provider):
    """Financial Modeling Prep "stable" API, https://site.financialmodelingprep.com/developer/docs:
    analyst-estimates, grades-consensus, price-target-consensus."""
    key = "fmp"
    base = "https://financialmodelingprep.com/stable"

    def fetch(self, inst: Instrument, client: httpx.Client | None = None) -> EstimatesResult:
        apikey = _need("FMP_API_KEY")
        sym = suffixed_symbol(inst)
        res = EstimatesResult(provider=self.key, instrument=sym)
        own = client is None
        client = client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA})
        try:
            def get(path: str, **params):
                r = client.get(f"{self.base}/{path}", params={"symbol": sym, "apikey": apikey, **params})
                if r.status_code in (401, 402, 403):
                    res.notes.append(f"{path}: not included in this FMP plan (HTTP {r.status_code})")
                    return None
                r.raise_for_status()
                return r.json()

            est = get("analyst-estimates", period="annual", limit=4) or []
            this_year = date.today().year
            for row in sorted(est, key=lambda x: x.get("date") or ""):
                if int(str(row.get("date", "0"))[:4] or 0) < this_year:
                    continue
                fy = f"FY{str(row.get('date'))[:4]}"
                res.consensus.append(Consensus("eps", fy, row.get("date"), _f(row.get("epsAvg")), None, _f(row.get("epsHigh")),
                                               _f(row.get("epsLow")), _i(row.get("numAnalystsEps")), None, _today()))
                res.consensus.append(Consensus("revenue", fy, row.get("date"), _f(row.get("revenueAvg")), None,
                                               _f(row.get("revenueHigh")), _f(row.get("revenueLow")),
                                               _i(row.get("numAnalystsRevenue")), None, _today()))
            g = (get("grades-consensus") or [None])[0]
            if g:
                m = ratings_mean(g.get("strongBuy"), g.get("buy"), g.get("hold"), g.get("sell"), g.get("strongSell"))
                res.ratings = Ratings(_i(g.get("strongBuy")), _i(g.get("buy")), _i(g.get("hold")), _i(g.get("sell")),
                                      _i(g.get("strongSell")), m, g.get("consensus") or ratings_label(m), _today())
            t = (get("price-target-consensus") or [None])[0]
            if t:
                res.price_target = PriceTarget(_f(t.get("targetConsensus")), _f(t.get("targetMedian")), _f(t.get("targetHigh")),
                                               _f(t.get("targetLow")), None, None, _today())
        finally:
            if own:
                client.close()
        return res


class FactSetProvider(Provider):
    """FactSet Estimates API v2, https://developer.factset.com/api-catalog/factset-estimates-api:
    POST /consensus (metrics EPS, SALES, PRICE_TGT; relative fiscal periods) and POST /consensus-ratings.
    Authentication: HTTP basic with the user's USERNAME-SERIAL and API key."""
    key = "factset"
    base = "https://api.factset.com/content/factset-estimates/v2"
    METRICS = {"EPS": "eps", "SALES": "revenue", "EBITDA": "ebitda"}

    def fetch(self, inst: Instrument, client: httpx.Client | None = None) -> EstimatesResult:
        user = _need("FACTSET_USERNAME_SERIAL")
        key = _need("FACTSET_API_KEY")
        if not inst.isin:
            raise EstimatesUnavailable("no_symbol", tl("No ISIN known for this company, so FactSet cannot be queried",
                                                       "Für dieses Unternehmen ist keine ISIN bekannt, FactSet lässt sich daher nicht abfragen"))
        res = EstimatesResult(provider=self.key, instrument=inst.isin)
        own = client is None
        client = client or httpx.Client(timeout=TIMEOUT, headers={"User-Agent": UA})
        try:
            body = {"ids": [inst.isin], "metrics": [*self.METRICS, "PRICE_TGT"], "periodicity": "ANN",
                    "relativeFiscalStart": 1, "relativeFiscalEnd": 2, "currency": "LOCAL"}
            r = client.post(f"{self.base}/consensus", json=body, auth=(user, key))
            r.raise_for_status()
            for row in r.json().get("data", []):
                if row.get("metric") == "PRICE_TGT":
                    res.price_target = PriceTarget(_f(row.get("mean")), _f(row.get("median")), _f(row.get("high")),
                                                   _f(row.get("low")), _i(row.get("estimateCount")), row.get("currency"),
                                                   row.get("estimateDate"))
                    continue
                metric = self.METRICS.get(row.get("metric"))
                if metric:
                    res.consensus.append(Consensus(metric, f"FY{row.get('fiscalYear')}", row.get("fiscalEndDate"),
                                                   _f(row.get("mean")), _f(row.get("median")), _f(row.get("high")),
                                                   _f(row.get("low")), _i(row.get("estimateCount")), row.get("currency"),
                                                   row.get("estimateDate")))
            r = client.post(f"{self.base}/consensus-ratings", json={"ids": [inst.isin]}, auth=(user, key))
            r.raise_for_status()
            rows = r.json().get("data", [])
            if rows:
                x = sorted(rows, key=lambda z: z.get("estimateDate") or "")[-1]
                buy, ow, hold = _i(x.get("buyCount")), _i(x.get("overweightCount")), _i(x.get("holdCount"))
                uw, sell = _i(x.get("underweightCount")), _i(x.get("sellCount"))
                # FactSet's five buckets: buy, overweight, hold, underweight, sell (mean 1 = buy ... 3 = sell)
                m = ratings_mean(buy, ow, hold, uw, sell)
                res.ratings = Ratings(buy, ow, hold, uw, sell, m, x.get("meanLabel") or ratings_label(m), x.get("estimateDate"))
                res.notes.append("FactSet buckets mapped as buy, overweight, hold, underweight, sell onto strong buy ... strong sell.")
        finally:
            if own:
                client.close()
        return res


class LSEGProvider(Provider):
    """LSEG Data Library for Python (`pip install lseg-data`), https://developers.lseg.com/en/api-catalog/lseg-data-platform/lseg-data-library-for-python.
    Session: "desktop" uses a running LSEG Workspace on the same machine with an app key (Workspace App Key
    Generator); "platform" uses LSEG Data Platform credentials (app key, user, password). Fields are I/B/E/S
    consensus fields (TR.*), queried by ISIN. The library is optional and not in requirements.txt."""
    key = "lseg"
    FIELDS = {
        "eps": ("TR.EPSMean", "TR.EPSMedian", "TR.EPSHigh", "TR.EPSLow", "TR.EPSNumIncEstimates"),
        "revenue": ("TR.RevenueMean", "TR.RevenueMedian", "TR.RevenueHigh", "TR.RevenueLow", "TR.RevenueNumIncEstimates"),
    }
    TARGET = ("TR.PriceTargetMean", "TR.PriceTargetMedian", "TR.PriceTargetHigh", "TR.PriceTargetLow", "TR.PriceTargetNumIncEstimates")
    RECS = ("TR.NumOfStrongBuy", "TR.NumOfBuy", "TR.NumOfHold", "TR.NumOfSell", "TR.NumOfStrongSell", "TR.RecMean", "TR.RecLabel")

    def _session(self):
        try:
            import lseg.data as ld  # optional dependency
        except ModuleNotFoundError as e:
            raise EstimatesUnavailable("missing_library", tl("Install the LSEG Data Library: pip install lseg-data",
                                                             "Die LSEG Data Library installieren: pip install lseg-data")) from e
        app_key = _need("LSEG_APP_KEY")
        kind = (get_key("LSEG_SESSION") or "desktop").lower()
        if kind == "platform":
            grant = ld.session.platform.GrantPassword(username=_need("LSEG_USERNAME"), password=_need("LSEG_PASSWORD"))
            session = ld.session.platform.Definition(app_key=app_key, grant=grant).get_session()
        else:
            session = ld.session.desktop.Definition(app_key=app_key).get_session()
        session.open()
        ld.session.set_default(session)
        return ld, session

    def fetch(self, inst: Instrument, frame_fn=None) -> EstimatesResult:
        """frame_fn(universe, fields, parameters) -> list[dict] replaces the library call in tests."""
        if not inst.isin:
            raise EstimatesUnavailable("no_symbol", tl("No ISIN known for this company, so LSEG cannot be queried",
                                                       "Für dieses Unternehmen ist keine ISIN bekannt, LSEG lässt sich daher nicht abfragen"))
        res = EstimatesResult(provider=self.key, instrument=inst.isin)
        session = None
        if frame_fn is None:
            ld, session = self._session()

            def frame_fn(universe, fields, parameters):
                df = ld.get_data(universe=universe, fields=list(fields), parameters=parameters)
                return df.to_dict(orient="records")
        try:
            year = date.today().year
            for k, period in ((0, "FY1"), (1, "FY2")):
                for metric, fields in self.FIELDS.items():
                    rows = frame_fn([inst.isin], fields, {"Period": period})
                    if rows:
                        v = list(rows[0].values())[-5:]
                        res.consensus.append(Consensus(metric, f"FY{year + k} ({period})", None, _f(v[0]), _f(v[1]),
                                                       _f(v[2]), _f(v[3]), _i(v[4]), None, _today()))
            rows = frame_fn([inst.isin], self.TARGET, {})
            if rows:
                v = list(rows[0].values())[-5:]
                res.price_target = PriceTarget(_f(v[0]), _f(v[1]), _f(v[2]), _f(v[3]), _i(v[4]), None, _today())
            rows = frame_fn([inst.isin], self.RECS, {})
            if rows:
                v = list(rows[0].values())[-7:]
                res.ratings = Ratings(_i(v[0]), _i(v[1]), _i(v[2]), _i(v[3]), _i(v[4]), _f(v[5]),
                                      v[6] if isinstance(v[6], str) else ratings_label(_f(v[5])), _today())
            res.notes.append("FY1/FY2 are the provider's next two fiscal years; currency as reported by I/B/E/S.")
        finally:
            if session is not None:
                session.close()
        return res


PROVIDERS: dict[str, type[Provider]] = {p.key: p for p in (FakeProvider, FinnhubProvider, FMPProvider, FactSetProvider, LSEGProvider)}


def get_provider(name: str) -> Provider:
    cls = PROVIDERS.get(name)
    if not cls:
        raise EstimatesUnavailable("unknown_provider", tl(f"Unknown estimates provider '{name}'", f"Unbekannter Schätzungsanbieter '{name}'"))
    return cls()


def fetched_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
