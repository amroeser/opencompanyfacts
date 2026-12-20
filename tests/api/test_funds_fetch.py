"""Fund holdings download (app/funds): the newest quarter is found on the SEC listing page. No network."""
from app.funds import newest_quarter


def test_newest_quarter_from_listing_page():
    html = ('<a href="/files/dera/data/form-n-port-data-sets/2026q2_nport.zip">Q2</a>'
            '<a href="/files/dera/data/form-n-port-data-sets/2026q3_nport.zip">Q3</a>'
            '<a href="/files/dera/data/form-n-port-data-sets/2025q4_nport.zip">Q4</a>')
    assert newest_quarter(html) == ("https://www.sec.gov/files/dera/data/form-n-port-data-sets/2026q3_nport.zip", "2026q3")
    assert newest_quarter("<p>nothing</p>") is None
