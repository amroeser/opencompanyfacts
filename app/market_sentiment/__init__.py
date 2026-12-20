"""OCF market sentiment: a transparent index from 0 (very pessimistic) to 100 (very optimistic) per region, computed from
data OCF already holds. Not a copy of any commercial "fear and greed" index; method: docs/methods/market-sentiment.md.

Components (raw value per trading day; each becomes the percentile of its value among the region's own values of the
previous three years, at least one year, so 50 means "as usual for this market"):
  breadth      share of the region's index members closing above their 50-day average
  highs_lows   (new 52-week highs - new 52-week lows) / members with 52 weeks of closes
  momentum     benchmark level / its 125-day average - 1
  volatility   realised volatility of the benchmark over 20 days, annualised; inverted (calm = high percentile)
  safe_haven   20-day return of the benchmark minus the 20-day return of a 10-year government bond (duration 8)
  news         mean headline sentiment (news_sentiment) of the region's companies over 7 days, at least 20 headlines
  positioning  CFTC: speculators' net position in US equity index futures, share of open interest (US only)
The score is the plain mean of the component percentiles of the day, given at least MIN_COMPONENTS of them.

Benchmark: the region's index level (index_levels) when at least a year of levels is stored, else an equal-weighted
composite of the members' daily returns (each return capped at +-50 %). Members' closes come from price_bars of each
company's own price provider (price_symbols, status ok), as in app.market_overview: a second provider's bars of the same
company never mix in. Breadth and highs/lows are computed one way over the whole history: from market_breadth (the
market overview: above_50 / with_50 and (new_highs - new_lows) / with_52w) only when that table covers the loaded
history from its start, else from the members' price_bars on every day (no break where the table's history begins).

Days: a headline counts for the trading day whose close can reflect it (app.news_sessions: after the close of the
region's exchange, on a weekend or a holiday it belongs to the next trading day). The CFTC positions of a Tuesday count
from the day they are published: Friday, or the next business day when a US federal holiday falls in that week
(cot_release_day).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

WINDOW = 756            # three years of trading days
MIN_OBS = 250           # at least one year
NEWS_MIN_OBS = 60       # headline sentiment has a shorter history
MIN_COMPONENTS = 3
MIN_NEWS_ITEMS = 20
BOND_DURATION = 8.0
LOOKBACK_DAYS = 1650    # loaded history: the percentile window plus the 252 days the slowest component needs
RET_CAP = 0.5

COMPONENTS = ("breadth", "highs_lows", "momentum", "volatility", "safe_haven", "news", "positioning")
INVERTED = {"volatility"}
LABELS = {
    "breadth": ("Market breadth", "Marktbreite"),
    "highs_lows": ("New highs vs. new lows", "Neue Hochs gegenüber neuen Tiefs"),
    "momentum": ("Momentum (125-day line)", "Momentum (125-Tage-Linie)"),
    "volatility": ("Volatility (inverted)", "Volatilität (umgekehrt)"),
    "safe_haven": ("Stocks vs. government bonds", "Aktien gegenüber Staatsanleihen"),
    "news": ("News sentiment", "Nachrichtenstimmung"),
    "positioning": ("Futures positioning (CFTC)", "Futures-Positionierung (CFTC)"),
}
EXPLAIN = {
    "breadth": ("Share of index members closing above their 50-day average.", "Anteil der Indexmitglieder mit Schlusskurs über ihrem 50-Tage-Durchschnitt."),
    "highs_lows": ("New 52-week highs minus new 52-week lows, as a share of members.", "Neue 52-Wochen-Hochs minus neue 52-Wochen-Tiefs, als Anteil der Mitglieder."),
    "momentum": ("Benchmark relative to its 125-day average.", "Vergleichsindex im Verhältnis zu seinem 125-Tage-Durchschnitt."),
    "volatility": ("Realised 20-day volatility of the benchmark; calm markets score high.", "Realisierte 20-Tage-Volatilität des Vergleichsindex; ruhige Märkte ergeben hohe Werte."),
    "safe_haven": ("20-day return of stocks minus that of 10-year government bonds.", "20-Tage-Rendite der Aktien minus der von 10-jährigen Staatsanleihen."),
    "news": ("Mean headline sentiment of the region's companies over 7 days.", "Mittlere Schlagzeilen-Stimmung der Unternehmen der Region über 7 Tage."),
    "positioning": ("Speculators' net position in US equity index futures, share of open interest.", "Netto-Position der Spekulanten in US-Aktienindex-Futures, Anteil am offenen Interesse."),
}
BANDS = ((20, ("Very pessimistic", "Sehr pessimistisch")), (40, ("Pessimistic", "Pessimistisch")), (60, ("Neutral", "Neutral")),
         (80, ("Optimistic", "Optimistisch")), (101, ("Very optimistic", "Sehr optimistisch")))


@dataclass(frozen=True)
class Region:
    code: str
    label: tuple[str, str]
    index_regions: tuple[str, ...]      # indices.region values whose members form the universe
    benchmark: str                      # indices.code
    curves: tuple[str, ...]             # yield_curve_points.curve_id, first one with data wins
    cot: bool
    mic: str = "XETR"                   # exchange whose close and trading days the headlines are aligned to


REGIONS = {r.code: r for r in (
    Region("US", ("United States", "USA"), ("US",), "SPX", ("ust_par",), True, "XNYS"),
    Region("DE", ("Germany", "Deutschland"), ("DE",), "DAX", ("bbk_bund",), False, "XETR"),
    Region("EU", ("Euro area", "Euroraum"), ("EU", "DE", "FR", "NL", "ES", "IT", "BE", "AT", "FI", "IE", "PT"), "SX5E", ("ecb_aaa", "bbk_bund"), False,
           "XETR"),
)}


def band(score: float | None) -> tuple[str, str] | None:
    if score is None or (isinstance(score, float) and math.isnan(score)):
        return None
    return next(lbl for lim, lbl in BANDS if score < lim)


# ───────────────────────── pure computations ─────────────────────────

def rolling_percentile(x: pd.Series, window: int = WINDOW, min_obs: int = MIN_OBS) -> pd.Series:
    """Percentile (0..100) of each value among the non-missing values of the trailing window, itself excluded; ties count
    half. NaN while fewer than min_obs values are there. Pure."""
    v = x.to_numpy(dtype=float)
    out = np.full(len(v), np.nan)
    for i in range(len(v)):
        if np.isnan(v[i]):
            continue
        w = v[max(0, i - window + 1):i]
        w = w[~np.isnan(w)]
        if len(w) < min_obs:
            continue
        out[i] = 100.0 * ((w < v[i]).sum() + 0.5 * (w == v[i]).sum()) / len(w)
    return pd.Series(out, index=x.index)


def price_frame(rows: list[tuple]) -> pd.DataFrame:
    """[(company_id, date, close)] -> closes, one column per company, on the days on which at least half of the companies
    with a close in the surrounding month traded (holidays of a few listings are not days). Pure."""
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=["cid", "date", "close"])
    df["close"] = df["close"].astype(float)
    px = df.pivot_table(index="date", columns="cid", values="close", aggfunc="last").sort_index()
    px.index = pd.to_datetime(px.index)
    have = px.notna().sum(axis=1)
    typical = have.rolling(21, min_periods=1, center=True).max()
    return px[have >= 0.5 * typical]


def breadth_from_prices(px: pd.DataFrame) -> tuple[pd.Series, pd.Series]:
    """(share above the 50-day average, net new highs share). Pure."""
    ma50 = px.rolling(50, min_periods=50).mean()
    with50 = ma50.notna() & px.notna()
    above = ((px > ma50) & with50).sum(axis=1)
    breadth = (above / with50.sum(axis=1).replace(0, np.nan))
    prev = px.shift(1)
    hi = prev.rolling(252, min_periods=240).max()
    lo = prev.rolling(252, min_periods=240).min()
    base = (hi.notna() & px.notna()).sum(axis=1).replace(0, np.nan)
    net = ((px > hi).sum(axis=1) - (px < lo).sum(axis=1)) / base
    return breadth, net


def composite(px: pd.DataFrame) -> pd.Series:
    """Equal-weighted level from the members' daily returns (capped), starting at 100. Pure."""
    ret = (px / px.shift(1) - 1).clip(-RET_CAP, RET_CAP)
    valid = ret.notna().sum(axis=1)
    r = ret.mean(axis=1).where(valid >= 0.5 * px.notna().sum(axis=1).clip(lower=1), 0.0).fillna(0.0)
    return 100 * (1 + r).cumprod()


def raw_components(px: pd.DataFrame, level: pd.Series, yields: pd.Series | None, news: pd.Series | None,
                   positioning: pd.Series | None, breadth: tuple[pd.Series, pd.Series] | None = None) -> pd.DataFrame:
    """Raw value of every component per day (index: the days of px). Pure."""
    idx = px.index
    level = level.reindex(idx).ffill()
    if breadth is None:
        b, hl = breadth_from_prices(px)
    elif covers_history(breadth[0], px.index):
        b, hl = breadth             # the market overview's table holds the whole history: it alone
    else:
        b, hl = breadth_from_prices(px)   # one method for every day: never the table's rows after the members' bars
    out = pd.DataFrame(index=idx)
    out["breadth"] = b.reindex(idx)
    out["highs_lows"] = hl.reindex(idx)
    out["momentum"] = level / level.rolling(125, min_periods=125).mean() - 1
    ret = level / level.shift(1) - 1
    out["volatility"] = ret.rolling(20, min_periods=20).std() * math.sqrt(252)
    if yields is not None and len(yields):
        y = yields.reindex(idx.union(yields.index)).sort_index().ffill().reindex(idx)
        out["safe_haven"] = (level / level.shift(20) - 1) - (-BOND_DURATION * (y - y.shift(20)) / 100.0)
    else:
        out["safe_haven"] = np.nan
    out["news"] = news.reindex(idx) if news is not None else np.nan
    if positioning is not None and len(positioning):
        out["positioning"] = positioning.reindex(idx.union(positioning.index)).sort_index().ffill().reindex(idx)
    else:
        out["positioning"] = np.nan
    return out


def scores(raw: pd.DataFrame) -> pd.DataFrame:
    """Percentile per component (volatility inverted) and the score: mean of the day's percentiles when at least
    MIN_COMPONENTS are there. Pure."""
    pct = pd.DataFrame(index=raw.index)
    for c in COMPONENTS:
        if c not in raw:
            continue
        p = rolling_percentile(raw[c], WINDOW, NEWS_MIN_OBS if c == "news" else MIN_OBS)
        pct[c] = 100 - p if c in INVERTED else p
    n = pct.notna().sum(axis=1)
    pct["score"] = pct[list(c for c in COMPONENTS if c in pct)].mean(axis=1).where(n >= MIN_COMPONENTS)
    pct["n"] = n
    return pct


def covers_history(table: pd.Series, days: pd.DatetimeIndex, warmup: int = 60) -> bool:
    """True when the table has values from the start of the history (the first warm-up days excepted: a 50-day average
    exists from day 50 on in either method). Pure."""
    t = table.dropna()
    if t.empty or len(days) == 0:
        return False
    return t.index.min() <= days[min(warmup, len(days) - 1)]


def session_days(rows: list[tuple], mic: str) -> list[tuple]:
    """[(published_at, sum, count)] -> [(trading day, sum, count)]: each headline on the trading day whose close can
    reflect it (app.news_sessions; after the close, weekends and holidays: the next trading day). Pure but for the
    calendar."""
    from app import news_sessions
    by: dict[date, list[float]] = {}
    for ts, s, n in rows:
        d = news_sessions.effective_trading_day(ts, mic)
        acc = by.setdefault(d, [0.0, 0.0])
        acc[0] += float(s)
        acc[1] += float(n)
    return [(d, v[0], v[1]) for d, v in sorted(by.items())]


def us_federal_holidays(year: int) -> set[date]:
    """US federal holidays (observed): the days on which the CFTC does not publish. Pure."""
    from app import market_calendar as cal
    days = {date(year, 1, 1), date(year, 7, 4), date(year, 11, 11), date(year, 12, 25)}
    if year >= 2021:
        days.add(date(year, 6, 19))
    out = {cal.us_observed(d) for d in days}
    out |= {cal.nth_weekday(year, 1, 0, 3), cal.nth_weekday(year, 2, 0, 3), cal.nth_weekday(year, 5, 0, -1), cal.nth_weekday(year, 9, 0, 1),
            cal.nth_weekday(year, 10, 0, 2), cal.nth_weekday(year, 11, 3, 4)}
    if date(year + 1, 1, 1).weekday() == 5:   # New Year on a Saturday: observed on 31 December
        out.add(date(year, 12, 31))
    return out


def cot_release_day(report_date: date) -> date:
    """Day the CFTC publishes the positions of a Tuesday: that week's Friday (15:30 New York, before the close); when
    a federal holiday falls on a weekday of that week (Monday to Friday), the next business day after the Friday
    (usually the Monday). Pure."""
    fri = report_date + timedelta(days=(4 - report_date.weekday()) % 7)
    hol = us_federal_holidays(fri.year) | us_federal_holidays(report_date.year)
    if not any(fri - timedelta(days=4) <= h <= fri for h in hol):
        return fri
    d = fri + timedelta(days=1)
    while d.weekday() >= 5 or d in hol or d in us_federal_holidays(d.year):
        d += timedelta(days=1)
    return d


def news_series(rows: list[tuple]) -> pd.Series:
    """[(day, sum of scores, count)] -> 7-day mean where at least MIN_NEWS_ITEMS headlines. Pure."""
    if not rows:
        return pd.Series(dtype=float)
    df = pd.DataFrame(rows, columns=["date", "s", "n"]).astype({"s": float, "n": float})
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").asfreq("D", fill_value=0.0)
    s, n = df["s"].rolling(7, min_periods=1).sum(), df["n"].rolling(7, min_periods=1).sum()
    return (s / n).where(n >= MIN_NEWS_ITEMS)


def positioning_series(rows: list[tuple]) -> pd.Series:
    """[(report date, sum net, sum open interest)] -> net share, dated on the day of publication (cot_release_day). Pure."""
    if not rows:
        return pd.Series(dtype=float)
    df = pd.DataFrame(rows, columns=["date", "net", "oi"]).astype({"net": float, "oi": float})
    df["date"] = pd.to_datetime([cot_release_day(pd.Timestamp(d).date()) for d in df["date"]])
    s = (df["net"] / df["oi"].replace(0, np.nan)).groupby(df["date"]).last()
    return s


# ───────────────────────── loading and storing ─────────────────────────

def _has(conn, table: str) -> bool:
    return conn.execute("select to_regclass(%s) is not null as x", (table,)).fetchone()["x"]


def load_region(conn, reg: Region, today: date) -> dict:
    since = today - timedelta(days=LOOKBACK_DAYS)
    members = [r["company_id"] for r in conn.execute(
        """select distinct m.company_id from index_members m join indices i on i.code = m.index_code where i.region = any(%s)""",
        (list(reg.index_regions),)).fetchall()]
    rows = conn.execute(
        """select b.company_id::text, b.date, coalesce(b.adj_close, b.close) as c
           from price_bars b join price_symbols ps on ps.company_id = b.company_id and ps.provider = b.provider and ps.status = 'ok'
           where b.company_id = any(%s) and b.date >= %s""",   # each company's own provider (as app.market_overview)
        (members, since), prepare=False).fetchall() if members else []
    px = price_frame([(r["company_id"], r["date"], r["c"]) for r in rows])
    lv = conn.execute("""select date, close from index_levels where index_code = %s and date >= %s order by date""", (reg.benchmark, since)).fetchall()
    level = None
    source_level = "composite"
    if len(lv) >= MIN_OBS:
        level = pd.Series([float(r["close"]) for r in lv], index=pd.to_datetime([r["date"] for r in lv])).groupby(level=0).last()
        source_level = "index_levels"
    breadth = None
    source_breadth = "price_bars"
    if _has(conn, "market_breadth"):
        b = conn.execute(
            """select date, above_50::float8 / nullif(with_50, 0) as b, (new_highs - new_lows)::float8 / nullif(with_52w, 0) as hl
               from market_breadth where index_code = %s and date >= %s order by date""", (reg.benchmark, since)).fetchall()
        if b:   # used only when it covers the whole history (covers_history); else price_bars on every day
            ix = pd.to_datetime([r["date"] for r in b])
            breadth = (pd.Series([r["b"] for r in b], index=ix, dtype=float), pd.Series([r["hl"] for r in b], index=ix, dtype=float))
            if not px.empty and covers_history(breadth[0], px.index):
                source_breadth = "market_breadth"
            else:
                breadth = None
    yields = None
    for curve in reg.curves:
        y = conn.execute("""select day, value from yield_curve_points where curve_id = %s and tenor_months = 120 and day >= %s order by day""",
                         (curve, since)).fetchall()
        if y:
            yields = pd.Series([float(r["value"]) for r in y], index=pd.to_datetime([r["day"] for r in y])).groupby(level=0).last()
            break
    news = None
    if members and _has(conn, "news_sentiment"):
        # five-minute bins (closes are on the hour, half hour or five past), then the trading day of each bin
        nr = conn.execute(
            """select date_bin('5 minutes', n.published_at, timestamptz '2000-01-01 00:00+00') as t, sum(s.score)::float8 as s, count(*) as n
               from news_items n join news_sentiment s on s.news_id = n.id
               where n.company_id = any(%s) and n.published_at >= %s and n.published_at <= now() + interval '1 hour'
               group by 1 order by 1""", (members, since)).fetchall()
        news = news_series(session_days([(r["t"], r["s"], r["n"]) for r in nr], reg.mic))
    positioning = None
    if reg.cot and _has(conn, "cot_positions"):
        pr = conn.execute(
            """select p.report_date, sum(p.net_spec)::float8 as net, sum(p.open_interest)::float8 as oi
               from cot_positions p join cot_markets m on m.code = p.code
               where m.tracked and m.category = 'equity_index' and m.region = %s and p.report_date >= %s
               group by 1 order by 1""", (reg.code, since)).fetchall()
        positioning = positioning_series([(r["report_date"], r["net"], r["oi"]) for r in pr])
    return {"px": px, "level": level, "breadth": breadth, "yields": yields, "news": news, "positioning": positioning,
            "sources": {"level": source_level, "breadth": source_breadth, "members": len(members)}}


def compute(data: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    px = data["px"]
    if px.empty:
        return pd.DataFrame(), pd.DataFrame()
    level = data["level"] if data["level"] is not None else composite(px)
    raw = raw_components(px, level, data["yields"], data["news"], data["positioning"], data["breadth"])
    return raw, scores(raw)


def store(conn, region: str, raw: pd.DataFrame, pct: pd.DataFrame, sources: dict) -> int:
    from psycopg.types.json import Jsonb
    n = 0
    for ts, row in pct.iterrows():
        if pd.isna(row.get("score")):
            continue
        comps = {}
        for c in COMPONENTS:
            if c in pct and not pd.isna(row[c]):
                comps[c] = {"raw": float(raw.at[ts, c]), "percentile": round(float(row[c]), 1)}
        comps["_sources"] = sources
        conn.execute(
            """insert into market_sentiment (region, date, score, components, n_components, computed_at) values (%s, %s, %s, %s, %s, now())
               on conflict (region, date) do update set score = excluded.score, components = excluded.components,
                 n_components = excluded.n_components, computed_at = now()""",
            (region, ts.date(), round(float(row["score"]), 1), Jsonb(comps), int(row["n"])))
        n += 1
    return n
