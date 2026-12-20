"""ESG KPI definitions: ESRS XBRL concept patterns and table-row label patterns.

XBRL: ESRS facts are matched by the *local name* of the concept with a regular expression, inside any
taxonomy whose prefix or namespace contains "esrs" (the EFRAG ESRS taxonomy). The patterns follow the
ESRS taxonomy's naming (e.g. GrossScope1GreenhouseGasEmissions); they are verified against the facts
present, never assumed ( for what was found).

Tables: ESRS disclosures (E1-6 GHG, E1-5 energy, E3-4 water, E5-5 waste, S1-6/S1-16/S1-14 workforce,
EU taxonomy KPIs) appear as tables in the converted report text. A row label must match `row` and must
not match `exclude`; the unit comes from the row label or the table's caption.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Kpi:
    code: str
    label: str
    kind: str                      # 'ghg' | 'energy' | 'water' | 'waste' | 'percent' | 'count' | 'rate' | 'intensity'
    row: str                       # regex on the table row label (case-insensitive)
    exclude: str = r"(?!x)x"       # regex that disqualifies a row
    xbrl: tuple[str, ...] = field(default_factory=tuple)  # regexes on the ESRS concept local name


KPIS: list[Kpi] = [
    Kpi("ghg_scope1", "Gross Scope 1 GHG emissions", "ghg",
        r"(gross\s+)?scope\s*1\b(?!\s*(\+|and|&|und|et|[-–]\s*3|bis))",
        r"percent|%|share|regulated|trading|biogenic|intensity|target|base\s*year|reduction|"
        r"prozent|anteil|reguliert|biogen|ziel|basisjahr|reduktion|minderung",
        (r"^GrossScope1GreenhouseGasEmissions$",)),
    Kpi("ghg_scope2_location", "Gross location-based Scope 2 GHG emissions", "ghg",
        r"scope\s*2.*location|location[- ]based.*scope\s*2|scope\s*2.*standortba(?:siert|zogen)|standortbe?zogene.*scope\s*2|standortbasierte.*scope\s*2",
        r"percent|%|intensity|target|base\s*year|scope\s*1\s*(and|\+|&|und)|combined",
        (r"^GrossLocationBasedScope2GreenhouseGasEmissions$",)),
    Kpi("ghg_scope2_market", "Gross market-based Scope 2 GHG emissions", "ghg",
        r"scope\s*2.*market|market[- ]based.*scope\s*2|scope\s*2.*marktba(?:siert|zogen)|marktbe?zogene.*scope\s*2|marktbasierte.*scope\s*2",
        r"percent|%|intensity|target|base\s*year|scope\s*1\s*(and|\+|&|und)|combined",
        (r"^GrossMarketBasedScope2GreenhouseGasEmissions$",)),
    Kpi("ghg_scope3", "Gross Scope 3 GHG emissions (total)", "ghg",
        r"(total\s+)?(gross\s+)?(indirect\s+)?\(?scope\s*3\)?",
        r"^\s*\d{1,2}\b|categor|kategori|percent|%|intensity|target|base\s*year|upstream|downstream|purchased|capital goods|transport|travel|commut|waste|leased|investments|use of sold|end[- ]of[- ]life|franchis|processing|fuel",
        (r"^GrossScope3GreenhouseGasEmissions$",)),
    Kpi("ghg_total_location", "Total GHG emissions (location-based)", "ghg",
        r"total\s+(ghg|greenhouse gas)\s+emissions.*location|location[- ]based.*total\s+(ghg|greenhouse)",
        r"intensity|percent|%|target|\bper\s|/",
        (r"^TotalGHGEmissionsLocationBased$", r"^TotalGreenhouseGasEmissionsLocationBased$")),
    Kpi("ghg_total_market", "Total GHG emissions (market-based)", "ghg",
        r"total\s+(ghg|greenhouse gas)\s+emissions.*market|market[- ]based.*total\s+(ghg|greenhouse)",
        r"intensity|percent|%|target|\bper\s|/",
        (r"^TotalGHGEmissionsMarketBased$", r"^TotalGreenhouseGasEmissionsMarketBased$")),
    Kpi("ghg_intensity_revenue", "GHG intensity per net revenue", "intensity",
        r"(ghg|greenhouse gas).*intensity.*(net\s+)?revenue|intensity.*(ghg|greenhouse).*revenue",
        r"target|base\s*year",
        (r"GHGIntensity.*NetRevenue", r"GreenhouseGasIntensity.*Revenue")),
    Kpi("energy_total", "Total energy consumption (own operations)", "energy",
        r"total\s+energy\s+consumption|gesamtenergieverbrauch",
        r"percent|%|share|anteil|intensity|intensität|renewable|erneuerbar|fossil|nuclear|nuklear|target|ziel|aus\s+\w+\s+quellen|from\s+\w+\s+sources|"
        r"high\s+climate\s+impact|klimaintensiv",
        (r"^EnergyConsumptionRelatedToOwnOperations$", r"^TotalEnergyConsumption")),
    Kpi("energy_renewable_share", "Share of renewable sources in energy consumption", "percent",
        r"(share|percentage|proportion|anteil).*(renewable|erneuerbar).*(energy|energie)",
        r"target|electricity|strom|material",
        (r"^PercentageOfRenewableSourcesInTotalEnergyConsumption$",)),
    Kpi("water_consumption", "Total water consumption", "water",
        r"total\s+water\s+consumption|gesamtwasserverbrauch",
        r"intensity|percent|%|stress|target",
        (r"^TotalWaterConsumption$",)),
    Kpi("waste_total", "Total waste generated", "waste",
        r"total\s+(amount\s+of\s+)?waste(\s+generated)?\b|gesamtabfall",
        r"percent|%|hazardous|non[- ]hazardous|radioactive|recycl|diverted|directed|target|recovery|disposal|verwertung|beseitigung",
        (r"^TotalAmountOfWasteGenerated$", r"^WasteGenerated$")),
    Kpi("headcount", "Employees (headcount)", "count",
        r"^total\s+(number\s+of\s+)?employees(\s*\(headcount\))?$|^(total\s+)?number\s+of\s+employees(\s*\(headcount\))?$|total\s+headcount|headcount\s+total|^employees\s*\(headcount\)$|gesamtzahl\s+der\s+(beschäftigten|mitarbeitenden)",
        r"percent|%|turnover|left|female|male|women|men|temporary|permanent|part[- ]time|full[- ]time|non[- ]guaranteed|by\s+|over|per\s|ratio|covered|coverage|collective",
        (r"^NumberOfEmployeesHeadCount$", r"^NumberOfEmployees$")),
    Kpi("gender_pay_gap", "Gender pay gap", "percent",
        r"gender\s+pay\s+gap|unadjusted\s+pay\s+gap|geschlechtsspezifisch.*(lohn|entgelt)",
        r"target|adjusted(?!\s+pay)",
        (r"^GenderPayGap$",)),
    Kpi("women_top_management", "Women in top management", "percent",
        r"(women|female|frauen).*(top\s+management|senior\s+management|top\s+executives|führungsebene)",
        r"target|number\s+of(?!.*%)",
        (r"PercentageOfWomen.*TopManagement", r"TopManagement.*Female")),
    Kpi("employee_turnover", "Employee turnover rate", "percent",
        r"(employee\s+)?turnover\s+rate|rate\s+of\s+employee\s+turnover|fluktuation",
        r"target|number",
        (r"^RateOfEmployeeTurnover$", r"^EmployeeTurnoverRate$")),
    Kpi("fatalities", "Fatalities (own workforce)", "count",
        r"(number\s+of\s+)?fatalities|todesfälle",
        r"rate|percent|%|contractors?\s+only|value\s+chain",
        (r"NumberOfFatalities",)),
    Kpi("recordable_injury_rate", "Recordable work-related accident rate", "rate",
        r"(rate|frequency).*recordable|recordable.*(rate|frequency)|\btrir\b|lost[- ]time\s+injury\s+frequency",
        r"target|number\s+of|#|\bltif?r\b",
        (r"RateOfRecordableWorkRelatedAccidents",)),
    Kpi("taxonomy_turnover_aligned", "EU taxonomy-aligned turnover share", "percent",
        r"taxonomy[- ]aligned.*turnover|turnover.*taxonomy[- ]aligned|taxonomiekonform.*umsatz",
        r"eligible(?!.*aligned)|not\s+aligned|non[- ]aligned",
        (r"ProportionOfTaxonomyAlignedEconomicActivitiesInTotalTurnover", r"TaxonomyAligned.*Turnover")),
    Kpi("taxonomy_capex_aligned", "EU taxonomy-aligned CapEx share", "percent",
        r"taxonomy[- ]aligned.*cap\s*ex|cap\s*ex.*taxonomy[- ]aligned|taxonomiekonform.*(capex|investition)",
        r"eligible(?!.*aligned)|not\s+aligned|non[- ]aligned",
        (r"ProportionOfTaxonomyAlignedEconomicActivitiesInTotalCapEx", r"TaxonomyAligned.*CapEx")),
    Kpi("taxonomy_opex_aligned", "EU taxonomy-aligned OpEx share", "percent",
        r"taxonomy[- ]aligned.*op\s*ex|op\s*ex.*taxonomy[- ]aligned|taxonomiekonform.*opex",
        r"eligible(?!.*aligned)|not\s+aligned|non[- ]aligned",
        (r"ProportionOfTaxonomyAlignedEconomicActivitiesInTotalOpEx", r"TaxonomyAligned.*OpEx")),
]
BY_CODE = {k.code: k for k in KPIS}
# the KPI labels in German (the stored label is the English one above), resolved per request
LABELS_DE = {
    "ghg_scope1": "Scope-1-THG-Bruttoemissionen", "ghg_scope2_location": "Standortbasierte Scope-2-THG-Bruttoemissionen",
    "ghg_scope2_market": "Marktbasierte Scope-2-THG-Bruttoemissionen", "ghg_scope3": "Scope-3-THG-Bruttoemissionen (gesamt)",
    "ghg_total_location": "THG-Emissionen gesamt (standortbasiert)", "ghg_total_market": "THG-Emissionen gesamt (marktbasiert)",
    "ghg_intensity_revenue": "THG-Intensität je Nettoumsatz", "energy_total": "Gesamtenergieverbrauch (eigener Betrieb)",
    "energy_renewable_share": "Anteil erneuerbarer Quellen am Energieverbrauch", "water_consumption": "Gesamtwasserverbrauch",
    "waste_total": "Abfallaufkommen gesamt", "headcount": "Beschäftigte (Köpfe)", "gender_pay_gap": "Geschlechtsspezifisches Verdienstgefälle",
    "women_top_management": "Frauen in der obersten Führungsebene", "employee_turnover": "Fluktuationsrate der Beschäftigten",
    "fatalities": "Todesfälle (eigene Belegschaft)", "recordable_injury_rate": "Quote meldepflichtiger Arbeitsunfälle",
    "taxonomy_turnover_aligned": "Anteil taxonomiekonformer Umsatzerlöse (EU-Taxonomie)",
    "taxonomy_capex_aligned": "Anteil taxonomiekonformer CapEx (EU-Taxonomie)",
    "taxonomy_opex_aligned": "Anteil taxonomiekonformer OpEx (EU-Taxonomie)",
}

# normalised unit per kind and conversion factors from printed units (lower-case, spaces removed)
NORMAL_UNIT = {"ghg": "tCO2e", "energy": "MWh", "water": "m3", "waste": "t", "percent": "%",
               "count": "persons", "rate": "per million hours", "intensity": "tCO2e per EUR million"}
# the unit words above in German (units stay as stored; the response shows them in the request's language)
UNITS_DE = {"persons": "Personen", "per million hours": "je Mio. Arbeitsstunden", "tCO2e per EUR million": "tCO2e je Mio. EUR"}
# a scale word printed before the unit ("million t CO2e", "Mio. MWh", "thousand m³"); multiplies the unit's factor
SCALE_PREFIXES = (("million", 1e6), ("mio.", 1e6), ("mio", 1e6), ("mn", 1e6), ("thousand", 1e3), ("tsd.", 1e3), ("tsd", 1e3),
                  ("1,000", 1e3), ("1.000", 1e3), ("1000", 1e3))
UNIT_FACTORS = {
    "ghg": {"tco2e": 1, "tco2eq": 1, "tco2": 1, "tonnesco2e": 1, "metrictonsco2e": 1, "ktco2e": 1e3, "ktco2eq": 1e3,
            "ktco2": 1e3, "thousandtco2e": 1e3, "mtco2e": 1e6, "mtco2eq": 1e6, "mtco2": 1e6, "milliontco2e": 1e6},
    "energy": {"mwh": 1, "gwh": 1e3, "twh": 1e6, "kwh": 1e-3, "tj": 277.7778, "gj": 0.2777778, "pj": 277777.8},
    "water": {"m3": 1, "m³": 1, "thousandm3": 1e3, "thousandm³": 1e3, "1000m3": 1e3, "1,000m3": 1e3, "1.000m3": 1e3,
              "1000m³": 1e3, "1,000m³": 1e3, "megaliters": 1e3, "megalitres": 1e3, "ml": 1e3, "millionm3": 1e6, "millionm³": 1e6},
    "waste": {"t": 1, "tonnes": 1, "tons": 1, "metrictons": 1, "kt": 1e3, "thousandtonnes": 1e3},
}
