from app.regulation.hide import url_language


def test_language_comes_from_the_address():
    assert url_language("https://www.bundesbank.de/de/presse/pressemitteilungen/x") == "de"
    assert url_language("https://www.bundesbank.de/en/press/press-releases/x") == "en"
    assert url_language("https://www.esma.europa.eu/press-news/esma-news/x") is None
    assert url_language(None) is None
