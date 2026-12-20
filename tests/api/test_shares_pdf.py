"""Share count from the share-capital statement of annual reports (app.financials_pdf.shares): pure, no database."""
from app.financials_pdf.shares import agrees_with_eps, shares_from_text


def test_english_and_german_statements():
    md = ("<!-- page 290 -->\nThe capital stock of Bayer AG amounted to €2,515,005,649.92 as of December 31, 2025, divided into "
          "982,424,082 no-par registered shares. The capital stock and the number of shares were thus unchanged.\n")
    assert shares_from_text(md)[:2] == (982_424_082, 290)
    de = ("<!-- page 19 -->\nGezeichnetes Kapital Das Grundkapital ist eingeteilt in 2.641.318.800 auf den Namen lautende "
          "nennwertlose Stückaktien (Aktien ohne Nennbetrag) und beträgt 2.641.318.800,00 €.")
    assert shares_from_text(de)[0] == 2_641_318_800
    prior = ("The issued capital was divided into 861,104,914 (September 30, 2024: 799,309,712) registered shares with no-par value.")
    assert shares_from_text(prior)[0] == 861_104_914


def test_authorised_conditional_and_second_class_are_left_out():
    md = ("The authorized capital was up to €400 million, divided into up to 399,654,856 shares. "
          "Das Grundkapital ist bedingt erhöht um bis zu 190.423.349,76 €, eingeteilt in bis zu 74.384.121 auf den Inhaber "
          "lautende Stückaktien. "
          "The subscribed capital comprises 153,125,000 ordinary shares and 153,125,000 non-voting preference shares. "
          "The issued share capital is divided into 561,134,926 ordinary shares (91.12%) and preferred stock.")
    assert shares_from_text(md) is None


def test_most_frequent_statement_wins():
    md = ("The share capital is divided into 75,000,000 registered shares. "
          "The conditional capital amounts to EUR 7,500 thousand and is divided into 7,500,000 no-par-value shares. "
          "Scout24 SE's share capital of EUR 75,000 thousand that is divided into 75,000,000 no-par-value shares.")
    assert shares_from_text(md)[0] == 75_000_000


def test_eps_cross_check():
    assert agrees_with_eps(982e6, 1_300e6, 1.32)          # 985 m weighted shares
    assert not agrees_with_eps(98.2e6, 1_300e6, 1.32)     # a count off by a factor of ten
    assert agrees_with_eps(982e6, None, 1.32) and agrees_with_eps(982e6, -500e6, 1.2)


def test_worker_runs_shares_before_market_metrics(monkeypatch):
    from app import worker
    assert worker.JOBS["shares_pdf"].module == "app.financials_pdf.shares"
    assert worker.AFTER_INGEST.index("shares_pdf") < worker.AFTER_INGEST.index("market_metrics")
    calls = []
    monkeypatch.setattr(worker, "run_job", lambda name: calls.append(name) or True)
    next(e for e in worker.SCHEDULE if e[0] == "de pipeline")[2]()
    assert calls == ["de_pipeline", "ixbrl", "text_figures", "segments_pdf", "shares_pdf", "market_metrics"]
