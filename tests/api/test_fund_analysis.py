"""Fund analysis: pure helpers of app.funds.analysis, app.funds.peers and the history parts of app.funds.lookthrough."""
from datetime import date

import pytest

from app.funds import analysis as a
from app.funds import history, lookthrough, peers


def _months(n, y=2020, m=1):
    out = []
    for i in range(n):
        k = m - 1 + i
        out.append(date(y + k // 12, k % 12 + 1, 1))
    return out


def test_months_of_a_filing():
    assert lookthrough._months(date(2026, 2, 28)) == [date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]
    assert lookthrough._months(None) == [None, None, None]


def test_drawdown_finds_the_largest_fall():
    dd, hi, lo = a.drawdown([0.1, -0.2, -0.1, 0.5, -0.05])
    assert dd == pytest.approx(0.8 * 0.9 - 1)
    assert (hi, lo) == (0, 2)
    assert a.drawdown([0.01, 0.02])[0] == 0.0


def test_return_stats():
    ms = _months(36)
    rets = [0.01] * 36
    st = a.return_stats(ms, rets, {(m.year, m.month): 0.0 for m in ms})
    assert st["r_1y"] == pytest.approx(1.01 ** 12 - 1)
    assert st["r_3y_ann"] == pytest.approx(1.01 ** 12 - 1)
    assert st["max_drawdown"] == 0.0
    assert st["vol_ann"] is None or st["vol_ann"] == pytest.approx(0.0, abs=1e-12)
    assert a.return_stats([], [])["months"] == 0
    st = a.return_stats(ms[:6], rets[:6])
    assert st["r_1y"] is None and st["r_all_ann"] is None


def test_beta_against_the_market():
    ms = _months(24)
    mkt = {(m.year, m.month): (0.02 if i % 2 else -0.01) for i, m in enumerate(ms)}
    rets = [2 * mkt[(m.year, m.month)] + 0.001 for m in ms]
    st = a.return_stats(ms, rets, {k: 0.0 for k in mkt}, mkt)
    assert st["beta"] == pytest.approx(2.0)
    assert st["alpha_ann"] == pytest.approx(0.012)
    assert st["r2"] == pytest.approx(1.0)


def test_calendar_years_mark_partial_years():
    ys = a.calendar_years(_months(14, 2020, 11), [0.0] * 14)
    assert [(y["year"], y["months"], y["partial"]) for y in ys] == [(2020, 2, True), (2021, 12, False)]


def test_contiguous_stops_at_a_gap():
    pts = [(date(2020, 1, 1), 0.1), (date(2020, 2, 1), 0.1), (date(2020, 6, 1), 0.2), (date(2020, 7, 1), 0.3)]
    assert a._contiguous(pts) == pts[2:]


def test_change_between_filings():
    assert a.change([1, 2], [50, 50], [1, 2], [25, 25]) == pytest.approx(0.0)   # same mix, smaller fund
    assert a.change([1], [100], [2], [100]) == pytest.approx(100.0)
    assert a.change([1, 2], [50, 50], [1, 3], [50, 50]) == pytest.approx(50.0)
    assert a.change([], [], [1], [1]) is None


def test_weighted_fundamentals():
    hold = [{"pct": 60, "metrics": {"pe": 10, "roe": 0.2}}, {"pct": 30, "metrics": {"pe": 30, "roe": 0.1}}, {"pct": 10, "metrics": {"pe": -5}}]
    out = a.weighted_fundamentals(hold, 100)
    assert out["pe"]["value"] == pytest.approx(90 / (60 / 10 + 30 / 30))     # harmonic, losses left out
    assert out["pe"]["covered_pct"] == 90
    assert out["roe"]["value"] == 0.2
    assert a.weighted_median([(1, 1), (5, 3)]) == 5


def test_peers_exact_overlap():
    assert peers.exact([1, 2, 3], [10, 20, 70], [2, 3, 4], [30, 5, 65]) == (25.0, 2)


def test_key_hash_is_stable_and_signed():
    assert lookthrough.key_hash("L549300ABC") == lookthrough.key_hash("L549300ABC")
    assert -2 ** 63 <= lookthrough.key_hash("x") < 2 ** 63


def test_debt_profile():
    d = lookthrough.debt_profile([50, 250, 50, 200, 5, 40], 60)
    assert d == {"pct": 60, "maturity_years": 5.0, "coupon": 4.0, "default_pct": 5, "fixed_pct": 40}
    assert lookthrough.debt_profile([0] * 6, 0) is None


def test_quarters_from_the_listing():
    html = ('<a href="/files/dera/data/form-n-port-data-sets/2019q4_nport.zip">x</a>'
            '<a href="/files/dera/data/form-n-port-data-sets/2026q3_nport.zip">y</a>')
    assert [q for q, _ in history.quarters(html)] == ["2026q3", "2019q4"]


def test_risk_figures():
    i = {"CREDIT_SPREAD_3MON_INVEST": "1", "CREDIT_SPREAD_1YR_INVEST": "2", "BORROWING_PAY_WITHIN_1YR": "100"}
    f = {"lent_usd": 0.0, "level3_pct": 1.5, "restricted_pct": 0.0, "derivatives": {}}
    r = lookthrough.risk_of(i, [{"CURRENCY_CODE": "USD", "INTRST_RATE_CHANGE_5YR_DV01": "7"}], "N/A", f)
    assert r["spread_ig"]["1y"] == 2 and r["spread_hy"] is None
    assert r["dv01"] == {"USD": {"3m": None, "1y": None, "5y": 7.0, "10y": None, "30y": None}}
    assert r["borrowings"] == 100 and r["index"] is None and r["lent_usd"] is None


def test_fee_data_sets_by_name():
    from app.funds import fees
    base = "/files/dera/data/mutual-fund-prospectus-risk/return-summary-data-sets/"
    html = "".join(f'<a href="{base}{n}_rr1.zip">' for n in ("2024", "2025q3", "2026q3", "2026-11"))
    sets = fees.data_sets(html)
    assert [(s[1], s[0]) for s in sets] == [("2026-11", date(2026, 11, 30)), ("2026q3", date(2026, 9, 30)), ("2025q3", date(2025, 9, 30)), ("2024", date(2024, 12, 31))]
    assert [s[1] for s in fees.recent(sets, date(2026, 12, 5))] == ["2026-11", "2026q3", "2025q3"]


def test_fee_merge_keeps_the_newest_prospectus():
    from app.funds import fees
    acc = {"C1": {"filed": "20250101", "net": 1.0, "load": 5.0}}
    fees.merge(acc, {"C1": {"filed": "20260101", "net": 0.8}, "C2": {"filed": "20240101", "net": 0.1}})
    assert acc == {"C1": {"filed": "20260101", "net": 0.8, "load": 5.0}, "C2": {"filed": "20240101", "net": 0.1}}
    fees.merge(acc, {"C1": {"filed": "20240101", "net": 9.9}})
    assert acc["C1"]["net"] == 0.8


def test_sec_code_words():
    from app.funds import labels
    xsl = """<xsl:when test="$category = 'ASSET_CATEGORY_TYPE'"><xsl:choose>
      <xsl:when test="$abbr = 'STIV'"> Short-term investment vehicle (e.g., money market fund) </xsl:when>
      <xsl:when test="$abbr = 'EC'"> Equity-common </xsl:when></xsl:choose>"""
    d = labels.parse_codes(xsl)
    assert labels.short(d["ASSET_CATEGORY_TYPE"]["STIV"]) == "Short-term investment vehicle"
    xsd = '<xs:simpleType name="ISSUER_CATEGORY_TYPE"><xs:enumeration value="NUSS" />    <!-- Non-U.S. sovereign  --></xs:simpleType>'
    assert labels.parse_schema(xsd) == {"ISSUER_CATEGORY_TYPE": {"NUSS": "Non-U.S. sovereign"}}
    assert labels.parse_countries("<xsl:when test=\"$stateCode='KR'\">KOREA (THE REPUBLIC OF)</xsl:when><xsl:when test=\"$stateCode='US-AK'\">ALASKA</xsl:when>") == {"KR": "Korea (the Republic of)"}
    assert labels.label({}, "X", "OTHER") == "Other" and labels.label({"X": {"EC": "Equity-common"}}, "X", "EC") == "Equity-common"


def test_derived_class_agreement():
    from app.oics.derive import agreement
    assert agreement([("A.B.C.D", "A.B.C.E", 3), ("X.Y.Z.Q", "A.B.C.D", 1)]) == {1: 0.75, 2: 0.75, 3: 0.75, 4: 0.0}


def _model() -> dict:
    hist = [{"date": d, "fund_id": "f", "net_assets": na, "positions": 500, "issuers": 490, "top10_pct": 35.0, "effective_n": 50.0, "equity_pct": 99.0,
             "matched_pct": 95.0, "asset_mix": {"EC": 99.0, "STIV": 1.0}, "issuer_mix": {"CORP": 100.0}, "country_mix": {"US": 98.0, "IE": 2.0},
             "sectors": {"Technology": 30.0}, "change_pct": ch, "debt": None, "leverage": 1.01} for d, na, ch in (("2025-06-30", 1e12, None), ("2026-06-30", 1.2e12, 4.0))]
    series = [{"month": f"2025-{m:02d}-01", "r": 0.01} for m in range(1, 13)]
    m = {"fund": {"id": "f", "series_id": "S1", "name": "Test Index Fund", "registrant": "Test Trust", "filer_cik": "1", "is_etf": False, "index": None},
         "history": hist, "classes": [{"class_id": "C1", "ticker": "TST", "name": "Admiral", "expense_ratio": 0.04, "max_sales_load": None,
                                       "stats": a.return_stats([date.fromisoformat(s["month"]) for s in series], [s["r"] for s in series]), "series": series}],
         "main_class": "C1", "calendar_years": a.calendar_years([date.fromisoformat(s["month"]) for s in series], [0.01] * 12), "market_years": [],
         "flows": {"months": [{"month": "2026-06-01", "net": 5e8}], "net_12m": None, "net_12m_pct": None}, "risk": {"level3_pct": 0.0, "restricted_pct": 0.0},
         "debt": None, "top": [{"name": "Apple Inc", "asset": "EC", "country": "US", "pct": 7.0}], "changes": [], "changes_from": None,
         "fundamentals": {"rows": {"pe": {"value": 22.0, "covered_pct": 90.0, "method": "harmonic"}}, "companies": 400}, "peers": [],
         "words": {"ASSET_CATEGORY_TYPE": {"EC": "Equity-common", "STIV": "Short-term investment vehicle"}, "COUNTRY": {"US": "United States of America", "IE": "Ireland"}},
         "date": "2026-12-05"}
    return m


def test_fund_report_renders_without_reader_flaws():
    from app.report_pdf import audit, fund
    from app.report_pdf.lang import language
    m = _model()
    for lang in ("de", "en"):
        with language(lang):
            html, info = fund.render(m)
        assert info["pages"] > 10
        assert audit.hard(audit.check(html, m, lang)) == []


def test_series_key_and_placeholders():
    assert lookthrough.series_key("S000002839", "36405") == "S000002839"
    assert lookthrough.series_key("N/A", "0000884394") == "CIK884394"     # SPDR S&P 500 ETF Trust: one fund across its filings
    assert lookthrough._given("None") is None and lookthrough._given(" N/A ") is None and lookthrough._given("QQQ") == "QQQ"


def test_fee_typing_errors_are_refused():
    from app.funds import fees
    assert fees.plausible({"gross": 15.0, "net": 15.0}) == {}
    assert fees.plausible({"gross": 1.2, "net": 1.0, "management": 0.8}) == {"gross": 1.2, "net": 1.0, "management": 0.8}


class _Res:
    def __init__(self, text):
        self.text, self.provider, self.model, self.input_tokens, self.output_tokens, self.stop_reason, self.byok = text, "fake", "test-model", 1, 1, None, False


def test_fund_facts_carry_the_figures():
    from app.funds import assess
    m = _model()
    f = assess.facts(m, m["words"])
    text = " ".join(x["text"] for x in f)
    assert "1.2 trillion USD" in text and "Equity-common 99.0 %" in text and "ongoing costs 0.04 %" in text and "Apple Inc 7.00 %" in text
    assert all(x["kind"] == "fact" for x in f)


def test_fund_assessment_drops_invented_numbers(monkeypatch):
    from app.ai import grounding
    from app.funds import assess
    m = _model()
    ctx, cmap = grounding.render(assess.facts(m, m["words"]))
    text = ("## Kosten\nDie Klasse TST kostet 0.04 % im Jahr [F7]. Der Fonds wuchs um 987,654 Kunden. [F2]\n\n"
            "## Größe\nDas Vermögen lag bei 1.2 trillion USD [F2].\n\n## Leer\nEr hält 123,456 Aktien [F99].")
    chk = grounding.check(text, ctx, cmap)
    assert chk["unverified_numbers"] == ["987,654", "123,456"]          # "1.2 trillion USD" is in a fact as written
    out, removed = assess.clean(text, chk["unverified_numbers"], chk["unknown_citations"])
    assert out == "## Kosten\nDie Klasse TST kostet 0.04 % im Jahr [F7].\n\n## Größe\nDas Vermögen lag bei 1.2 trillion USD [F2]."
    assert len(removed) == 2
    de = "Am 30. Juni 2026 lag das Vermögen bei 1,2 Billionen USD [F2]; Aktien machten 99,0 % aus [F3], die Klasse kostet 0,04 % [F7]."
    assert grounding.check(de, ctx, cmap)["unverified_numbers"] == []        # German format of the same figures passes


def test_fund_report_with_ai_chapter():
    from app.report_pdf import audit, fund
    from app.report_pdf.lang import language
    m = _model()
    m["ai_text"] = {"text": "## Wofür der Fonds steht\nDer Fonds hält vor allem Aktien [F3]. **Kosten:** 0.04 % im Jahr [F7].",
                    "ai": {"model": "test-model"}, "check": {"removed_sentences": ["x"]}, "created_at": "2026-12-05T10:00:00", "as_of": "2026-06-30"}
    assert fund.ai_html(m["ai_text"]["text"]) == "<h3>Wofür der Fonds steht</h3><p>Der Fonds hält vor allem Aktien. <b>Kosten:</b> 0.04 % im Jahr.</p>"
    for lang in ("de", "en"):
        with language(lang):
            html, info = fund.render(m)
        assert ("KI-Einschätzung" if lang == "de" else "AI assessment") in html
        assert ("ohne Sprachmodell" not in html) and ("without a language model" not in html)
        assert audit.hard(audit.check(html, m, lang)) == []


def test_names_in_capitals_take_the_spelling_the_data_uses():
    from app.funds.names import casing, readable
    forms = casing(["iShares Core S&P 500 ETF", "iShares MSCI EAFE Value ETF", "SPDR Portfolio S&P 500 ETF", "Vanguard FTSE All-World ex-US Index Fund", "Fund of Funds"])
    assert readable("ISHARES CORE MSCI EAFE ETF", forms) == "iShares Core MSCI EAFE ETF"
    assert readable("VANGUARD FTSE ALL-WORLD EX-US INDEX FUND", forms) == "Vanguard FTSE All-World ex-US Index Fund"
    assert readable("OF COURSE FUND OF FUNDS", forms) == "Of Course Fund of Funds"
    assert readable("SPDR GOLD TRUST", forms) == "SPDR Gold Trust"            # gold never seen: capitalised; SPDR seen
    assert readable("Already Mixed CASE", forms) == "Already Mixed CASE"


def test_sec_words_read_as_groups():
    from app.funds.labels import readable
    d = readable({"EC": "Equity-common", "EP": "Equity-preferred", "STIV": "Short-term investment vehicle", "ABS": "asset-backed securities",
                  "DE": "Derivative-equity", "DIR": "Derivative-interest rate"})
    assert d["EC"] == "Equity: common" and d["DIR"] == "Derivative: interest rate"
    assert d["STIV"] == "Short-term investment vehicle"            # a lone hyphenated word is not a group
    assert d["ABS"] == "Asset-backed securities"
