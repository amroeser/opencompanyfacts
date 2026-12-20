"""Macro catalog: countries, indicators and the source priority for each country dashboard."""

# code, name, iso3, region, groups, sort
COUNTRIES = [
    ("EA", "Euro area", None, "Europe", ["aggregate"], 1),
    ("EU", "European Union", None, "Europe", ["aggregate"], 2),
    ("DE", "Germany", "DEU", "Europe", ["EU", "EA", "G7", "G20"], 10),
    ("FR", "France", "FRA", "Europe", ["EU", "EA", "G7", "G20"], 11),
    ("IT", "Italy", "ITA", "Europe", ["EU", "EA", "G7", "G20"], 12),
    ("ES", "Spain", "ESP", "Europe", ["EU", "EA"], 13),
    ("NL", "Netherlands", "NLD", "Europe", ["EU", "EA"], 14),
    ("BE", "Belgium", "BEL", "Europe", ["EU", "EA"], 15),
    ("AT", "Austria", "AUT", "Europe", ["EU", "EA"], 16),
    ("IE", "Ireland", "IRL", "Europe", ["EU", "EA"], 17),
    ("FI", "Finland", "FIN", "Europe", ["EU", "EA"], 18),
    ("PT", "Portugal", "PRT", "Europe", ["EU", "EA"], 19),
    ("GR", "Greece", "GRC", "Europe", ["EU", "EA"], 20),
    ("LU", "Luxembourg", "LUX", "Europe", ["EU", "EA"], 21),
    ("SK", "Slovakia", "SVK", "Europe", ["EU", "EA"], 22),
    ("SI", "Slovenia", "SVN", "Europe", ["EU", "EA"], 23),
    ("LT", "Lithuania", "LTU", "Europe", ["EU", "EA"], 24),
    ("LV", "Latvia", "LVA", "Europe", ["EU", "EA"], 25),
    ("EE", "Estonia", "EST", "Europe", ["EU", "EA"], 26),
    ("HR", "Croatia", "HRV", "Europe", ["EU", "EA"], 27),
    ("CY", "Cyprus", "CYP", "Europe", ["EU", "EA"], 28),
    ("MT", "Malta", "MLT", "Europe", ["EU", "EA"], 29),
    ("BG", "Bulgaria", "BGR", "Europe", ["EU"], 30),
    ("CZ", "Czechia", "CZE", "Europe", ["EU"], 31),
    ("DK", "Denmark", "DNK", "Europe", ["EU"], 32),
    ("HU", "Hungary", "HUN", "Europe", ["EU"], 33),
    ("PL", "Poland", "POL", "Europe", ["EU"], 34),
    ("RO", "Romania", "ROU", "Europe", ["EU"], 35),
    ("SE", "Sweden", "SWE", "Europe", ["EU"], 36),
    ("GB", "United Kingdom", "GBR", "Europe", ["G7", "G20"], 40),
    ("CH", "Switzerland", "CHE", "Europe", [], 41),
    ("NO", "Norway", "NOR", "Europe", [], 42),
    ("US", "United States", "USA", "Americas", ["G7", "G20"], 50),
    ("CA", "Canada", "CAN", "Americas", ["G7", "G20"], 51),
    ("MX", "Mexico", "MEX", "Americas", ["G20"], 52),
    ("BR", "Brazil", "BRA", "Americas", ["G20"], 53),
    ("AR", "Argentina", "ARG", "Americas", ["G20"], 54),
    ("JP", "Japan", "JPN", "Asia-Pacific", ["G7", "G20"], 60),
    ("CN", "China", "CHN", "Asia-Pacific", ["G20"], 61),
    ("IN", "India", "IND", "Asia-Pacific", ["G20"], 62),
    ("KR", "Korea", "KOR", "Asia-Pacific", ["G20"], 63),
    ("AU", "Australia", "AUS", "Asia-Pacific", ["G20"], 64),
    ("ID", "Indonesia", "IDN", "Asia-Pacific", ["G20"], 65),
    ("SA", "Saudi Arabia", "SAU", "Middle East & Africa", ["G20"], 70),
    ("TR", "Türkiye", "TUR", "Middle East & Africa", ["G20"], 71),
    ("ZA", "South Africa", "ZAF", "Middle East & Africa", ["G20"], 72),
    ("WLD", "World", None, "World", ["aggregate"], 99),
]
ISO3 = {c: i3 for c, _, i3, *_ in COUNTRIES if i3}
EUROSTAT_GEO = {c: ("EL" if c == "GR" else c) for c, *_ in COUNTRIES if c not in ("US", "CA", "MX", "BR", "AR", "JP", "CN", "IN", "KR", "AU", "ID", "SA", "ZA", "GB", "WLD")}
EUROSTAT_GEO.update({"EA": "EA20", "EU": "EU27_2020", "TR": "TR"})
WB_CODE = {**{c: c for c, *_ in COUNTRIES if c not in ("EA", "EU", "WLD")}, "EA": "EMU", "EU": "EUU", "WLD": "WLD"}

# code, label, unit, category, description, source priority (headline), sort
INDICATORS = [
    ("gdp_growth_q", "Real GDP growth, quarter on quarter", "%", "Growth", "Seasonally and calendar adjusted, chain-linked volumes.", ["estat", "oecd"], 10),
    ("gdp_growth_yoy_q", "Real GDP growth, year on year (quarterly)", "%", "Growth", "Change against the same quarter of the previous year.", ["estat", "oecd"], 11),
    ("gdp_growth_y", "Real GDP growth, annual", "%", "Growth", "Annual change of real GDP. IMF values after the latest actual year are projections.", ["imf", "wb"], 12),
    ("gdp_usd", "GDP, current prices", "USD bn", "Growth", "Nominal GDP in current US dollars.", ["wb"], 13),
    ("gdp_pc_usd", "GDP per capita, current prices", "USD", "Growth", "Nominal GDP per person in current US dollars.", ["wb"], 14),
    ("cpi_yoy", "Consumer prices, annual rate", "%", "Prices", "HICP for EU countries, CPI elsewhere (monthly where available, else annual).", ["estat", "oecd", "bls", "imf", "wb"], 20),
    ("core_cpi_yoy", "Core consumer prices, annual rate", "%", "Prices", "Excluding energy and unprocessed food (HICP) or food and energy (US CPI).", ["estat", "oecd", "bls"], 21),
    ("house_prices_yoy", "House prices, annual rate", "%", "Prices", "Residential property prices.", ["estat", "bis"], 22),
    ("unemployment", "Unemployment rate", "%", "Labour", "ILO definition, seasonally adjusted where available.", ["estat", "oecd", "bls", "imf", "wb"], 30),
    ("policy_rate", "Central bank policy rate", "%", "Rates", "Main policy rate (ECB deposit facility rate for the euro area).", ["ecb", "bis"], 40),
    ("yield_2y", "Government bond yield, 2 years", "%", "Rates", "Euro area AAA curve for the euro area, Treasury par yield for the US.", ["ecb", "ust"], 41),
    ("yield_10y", "Government bond yield, 10 years", "%", "Rates", "EMU convergence-criterion long-term rate for EU countries.", ["estat", "ecb", "ust", "oecd"], 42),
    ("gov_debt", "Government debt", "% of GDP", "Public finances", "General government gross debt (Maastricht for the EU).", ["estat", "imf", "wb"], 50),
    ("gov_balance", "Government balance", "% of GDP", "Public finances", "General government net lending (+) / borrowing (−).", ["estat", "imf"], 51),
    ("current_account", "Current account balance", "% of GDP", "External", "Balance of payments current account.", ["imf", "wb"], 60),
    ("broad_money", "Broad money", "% of GDP", "Money", "Broad money relative to GDP.", ["wb"], 70),
    ("m3_growth", "M3 annual growth", "%", "Money", "Euro area monetary aggregate M3.", ["ecb"], 71),
    ("fx_vs_eur", "Exchange rate against the euro", "units per EUR", "FX", "ECB euro foreign exchange reference rate.", ["ecb"], 80),
    ("commodity", "Commodity prices", "USD", "Commodities", "World Bank Commodity Price Data (Pink Sheet), monthly averages.", ["wbcmo"], 90),
]

# sources: key -> (name, homepage, licence)
SOURCES = {
    "estat": ("Eurostat", "https://ec.europa.eu/eurostat", "Eurostat, CC BY 4.0 (reuse with attribution)"),
    "ecb": ("European Central Bank", "https://data.ecb.europa.eu", "ECB statistics, reuse permitted with attribution (Source: ECB)"),
    "wb": ("World Bank", "https://data.worldbank.org", "World Bank, CC BY 4.0"),
    "wbcmo": ("World Bank Commodity Price Data (Pink Sheet)", "https://www.worldbank.org/en/research/commodity-markets", "World Bank, CC BY 4.0"),
    "imf": ("International Monetary Fund, World Economic Outlook", "https://data.imf.org/en/datasets/IMF.RES:WEO", "© IMF; reuse with attribution under the IMF terms of use (imf.org/external/terms.htm)"),
    "bis": ("Bank for International Settlements", "https://data.bis.org", "BIS statistics, free reuse with attribution (BIS terms of use)"),
    "oecd": ("OECD Data Explorer", "https://data-explorer.oecd.org", "OECD, CC BY 4.0"),
    "bls": ("US Bureau of Labor Statistics", "https://www.bls.gov", "US public domain"),
    "ust": ("US Department of the Treasury", "https://home.treasury.gov", "US public domain"),
}

# German texts of the indicators above, by code: label, category, description (the English stays in INDICATORS and the
# database; app/routers/macro.py picks the German one when the request asks for German)
INDICATORS_DE = {
    "gdp_growth_q": ("Reales BIP-Wachstum, gegenüber dem Vorquartal", "Wachstum", "Saison- und kalenderbereinigt, verkettete Volumen."),
    "gdp_growth_yoy_q": ("Reales BIP-Wachstum, gegenüber dem Vorjahresquartal", "Wachstum", "Veränderung gegenüber dem gleichen Quartal des Vorjahres."),
    "gdp_growth_y": ("Reales BIP-Wachstum, jährlich", "Wachstum", "Jährliche Veränderung des realen BIP. IWF-Werte nach dem letzten Ist-Jahr sind Prognosen."),
    "gdp_usd": ("BIP, in jeweiligen Preisen", "Wachstum", "Nominales BIP in jeweiligen US-Dollar."),
    "gdp_pc_usd": ("BIP je Einwohner, in jeweiligen Preisen", "Wachstum", "Nominales BIP je Einwohner in jeweiligen US-Dollar."),
    "cpi_yoy": ("Verbraucherpreise, Jahresrate", "Preise", "HVPI für EU-Länder, sonst VPI (monatlich, wo verfügbar, sonst jährlich)."),
    "core_cpi_yoy": ("Kerninflation, Jahresrate", "Preise", "Ohne Energie und unverarbeitete Lebensmittel (HVPI) bzw. ohne Nahrungsmittel und Energie (US-VPI)."),
    "house_prices_yoy": ("Wohnimmobilienpreise, Jahresrate", "Preise", "Preise für Wohnimmobilien."),
    "unemployment": ("Arbeitslosenquote", "Arbeitsmarkt", "ILO-Definition, saisonbereinigt, wo verfügbar."),
    "policy_rate": ("Leitzins der Zentralbank", "Zinsen", "Wichtigster Leitzins (für den Euroraum der Einlagesatz der EZB)."),
    "yield_2y": ("Rendite von Staatsanleihen, 2 Jahre", "Zinsen", "Für den Euroraum die AAA-Zinsstrukturkurve, für die USA die Par-Rendite der Treasuries."),
    "yield_10y": ("Rendite von Staatsanleihen, 10 Jahre", "Zinsen", "Für EU-Länder der langfristige Zinssatz des WWU-Konvergenzkriteriums."),
    "gov_debt": ("Staatsverschuldung", "Öffentliche Finanzen", "Bruttoschulden des Gesamtstaats (für die EU nach Maastricht)."),
    "gov_balance": ("Finanzierungssaldo des Staates", "Öffentliche Finanzen", "Finanzierungsüberschuss (+) bzw. -defizit (−) des Gesamtstaats."),
    "current_account": ("Leistungsbilanzsaldo", "Außenwirtschaft", "Leistungsbilanz der Zahlungsbilanz."),
    "broad_money": ("Geldmenge (weit gefasst)", "Geldmenge", "Weit gefasste Geldmenge im Verhältnis zum BIP."),
    "m3_growth": ("M3, jährliche Wachstumsrate", "Geldmenge", "Geldmengenaggregat M3 des Euroraums."),
    "fx_vs_eur": ("Wechselkurs gegenüber dem Euro", "Devisen", "Euro-Referenzkurs der EZB."),
    "commodity": ("Rohstoffpreise", "Rohstoffe", "Rohstoffpreisdaten der Weltbank (Pink Sheet), Monatsdurchschnitte."),
}

# German licence texts of SOURCES, by source key
LICENCE_DE = {
    "estat": "Eurostat, CC BY 4.0 (Weiterverwendung mit Quellenangabe)",
    "ecb": "EZB-Statistiken, Weiterverwendung mit Quellenangabe erlaubt (Quelle: EZB)",
    "wb": "Weltbank, CC BY 4.0",
    "wbcmo": "Weltbank, CC BY 4.0",
    "imf": "© IWF; Weiterverwendung mit Quellenangabe nach den Nutzungsbedingungen des IWF (imf.org/external/terms.htm)",
    "bis": "BIZ-Statistiken, freie Weiterverwendung mit Quellenangabe (Nutzungsbedingungen der BIZ)",
    "oecd": "OECD, CC BY 4.0",
    "bls": "Gemeinfrei (US-Bundesbehörde)",
    "ust": "Gemeinfrei (US-Bundesbehörde)",
}
