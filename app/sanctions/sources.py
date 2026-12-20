"""The official lists: where they are, under which terms, how they are read.

robots.txt (read 2026-12-13 from the production server; every request still goes through app.robots_gate, redirect hops included):
- sanctionslistservice.ofac.treas.gov: no robots.txt (404); the download answers with a redirect to a signed file on
  Treasury's S3 bucket (*.s3.us-gov-west-1.amazonaws.com).
- data.trade.gov: no robots.txt (404).
- webgate.ec.europa.eu: no robots.txt (404).
- sanctionslist.fcdo.gov.uk: robots.txt answers 403, which RFC 9309 treats as "no rules".
- scsanctions.un.org: no robots.txt (404); the download redirects to a signed file on unsolprodfiles.blob.core.windows.net.
No Crawl-delay is set anywhere; we still wait PAUSE_S between two files of the same host and read each file once a day.
Requests carry our own User-Agent (app name and the operator's contact from SEC_USER_AGENT), never a browser's.

Not used: OpenSanctions (CC BY-NC, not compatible with this project's reuse terms) and the OFSI Consolidated List of
Asset Freeze Targets (closed on 28 January 2026; the UK Sanctions List of the FCDO is now the only UK source).
"""
from __future__ import annotations

from dataclasses import dataclass

MAX_BYTES = 150 * 1024 * 1024   # the largest file (OFAC SDN) has about 30 MB
TIMEOUT_S = 300
PAUSE_S = 5.0


@dataclass(frozen=True)
class ListSpec:
    key: str
    authority: str          # OFAC, BIS/State (CSL), EU, UK, UN
    name: str
    url: str
    fmt: str                # parser key in app.sanctions.parse.PARSERS
    licence: str
    terms_url: str
    kind: str = "sanctions"  # sanctions | export_control


LISTS: tuple[ListSpec, ...] = (
    ListSpec("ofac_sdn", "OFAC", "OFAC Specially Designated Nationals and Blocked Persons List (SDN)",
             "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.XML", "ofac",
             "Work of the US federal government, public domain (17 U.S.C. 105)", "https://ofac.treasury.gov/sanctions-list-service"),
    ListSpec("ofac_cons", "OFAC", "OFAC Consolidated Sanctions List (non-SDN lists: SSI, NS-MBS, CMIC, CAPTA, PLC, ...)",
             "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/CONSOLIDATED.XML", "ofac",
             "Work of the US federal government, public domain (17 U.S.C. 105)", "https://ofac.treasury.gov/sanctions-list-service"),
    ListSpec("us_csl", "US Commerce/State", "US Consolidated Screening List without the Treasury lists (BIS Entity List, Denied "
             "Persons, Unverified, Military End User; State ITAR Debarred, Nonproliferation)",
             "https://data.trade.gov/downloadable_consolidated_screening_list/v1/consolidated.csv", "csl",
             "Work of the US federal government (International Trade Administration), no licence restrictions stated; ITA asks "
             "users to check the official publication in the Federal Register and the agencies' own lists",
             "https://www.trade.gov/consolidated-screening-list", "export_control"),
    ListSpec("eu_fsf", "EU", "EU Consolidated Financial Sanctions List (FSF)",
             "https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList_1_1/content?token=dG9rZW4tMjAxNw", "eu",
             "European Commission reuse policy (Decision 2011/833/EU): reuse with acknowledgement of the source",
             "https://data.europa.eu/data/datasets/consolidated-list-of-persons-groups-and-entities-subject-to-eu-financial-sanctions"),
    ListSpec("uk_fcdo", "UK", "UK Sanctions List (FCDO)",
             "https://sanctionslist.fcdo.gov.uk/docs/UK-Sanctions-List.xml", "uk",
             "Crown copyright, Open Government Licence v3.0", "https://www.gov.uk/government/publications/the-uk-sanctions-list"),
    ListSpec("un_sc", "UN", "United Nations Security Council Consolidated List",
             "https://scsanctions.un.org/resources/xml/en/consolidated.xml", "un",
             "Official document of the UN Security Council, published for implementation by all states; United Nations terms of use",
             "https://main.un.org/securitycouncil/en/content/un-sc-consolidated-list"),
)
BY_KEY = {s.key: s for s in LISTS}


# off unless named in SANCTIONS_LISTS: the reuse terms of the UN Security Council list are not settled for this project
OFF_BY_DEFAULT = frozenset({"un_sc"})


def selected(value: str | None) -> list[ListSpec]:
    """The lists named in SANCTIONS_LISTS (comma separated keys); empty: all of them except OFF_BY_DEFAULT (the UN
    list). Unknown keys are ignored."""
    keys = [k.strip() for k in (value or "").split(",") if k.strip()]
    return [s for s in LISTS if (s.key in keys if keys else s.key not in OFF_BY_DEFAULT)]
