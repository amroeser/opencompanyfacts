"""Investment report as a PDF: narrative part, valuation part following IDW S 1, pictures, charts, sources.

    data.py       everything the report states, read from the database, every figure with its source
    planning.py   planning calculation and capitalised earnings value (pure functions, refuses to guess)
    narrative.py  text from figures by rules (works without AI)
    pictures.py   freely licensed pictures from Wikimedia Commons; art.py draws the fallback artwork
    charts.py     SVG charts;  html.py  the document;  pdf.py  printing with Chromium
    jobs.py       database jobs;  __main__.py  the worker and the command line
Nothing here is imported by the API process except jobs.py (no browser, no rendering in the API).
"""
