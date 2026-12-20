"""News quality scores: publisher family and tier, event type, importance and credibility, velocity and phase.

Pure functions over plain dicts; app/news_cluster.py feeds them the items of a story and stores the result.
Written for Open Company Facts (the idea of two separate scores follows public descriptions of news-ranking tools;
no code, tables or word lists were taken from elsewhere).

Two scores, kept apart on purpose (0-100 each):
  * importance: how much the news matters. 50 % severity of the event type (keyword rules, English and German),
    25 % source tier, 25 % confirmation by independent publishers; looking back ("10 years ago", anniversaries) is
    capped at 15, lifestyle content at 10. Stored without age; the API mixes in recency when it answers
    (importance_now = 0.85 * stored + 0.15 * 100 * exp(-age_hours / 72)); sort=importance orders by a stored ranking key,
    importance minus 5 points per day of age (rank_score), so an index serves it.
  * credibility: how far the report can be trusted. 60 % source tier, 40 % confirmation. Severity and age play no part.
Confirmation = independent publishers beside the first one (publisher_count - 1), capped at 4, 25 points each.

Source tiers come from app/news_publishers.json (1 = issuer / ad hoc / official, 2 = agency or major business press,
3 = other press, 4 = aggregator or unknown). Copies of one text (word 3-gram containment >= 0.85 over headline and
teaser) count as one publisher, unless both outlets are listed families of tier 1-3 (a listed outlet that prints
an agency copy is still a different publisher by our table).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path

PUBLISHERS = Path(__file__).resolve().parent / "news_publishers.json"
SYNDICATION_MIN = 0.85
SYNDICATION_MIN_WORDS = 6        # fewer words beyond that: two outlets can write the same short line by themselves
CONFIRM_CAP = 4
CONFIRM_POINTS = 25
RECENCY_SHARE = 0.15
RECENCY_HOURS = 72.0
HISTORICAL_CAP = 15
LIFESTYLE_CAP = 10
PEAK_WINDOW = timedelta(hours=1)
VELOCITY_ELEVATED = 3            # publishers within one hour
VELOCITY_SPIKE = 5
BREAKING_SPAN = timedelta(hours=6)
DEVELOPING_SPAN = timedelta(hours=48)
BREAKING_MAX_AGE = timedelta(hours=24)   # a story first seen longer ago is no longer breaking, however short its burst
SETTLED_AFTER = timedelta(hours=48)      # no new article for this long: the story has settled
RANK_POINTS_PER_DAY = 5.0                # ranking key: importance minus this per day of age (the slope of the recency term at 0)
RANK_EPOCH = datetime(2020, 1, 1, tzinfo=UTC)
SPIKE_RECENT = timedelta(hours=48)
SPIKE_BASELINE = timedelta(days=30)
SPIKE_MIN_FAMILIES = 2


def fold(text: str | None) -> str:
    """Lowercase, umlauts written out (ä -> ae, ß -> ss), other accents dropped: German and English text compared
    alike whether a feed writes 'Übernahme' or 'Uebernahme'."""
    s = unicodedata.normalize("NFKC", text or "").lower()
    s = s.replace("ä", "ae").replace("ö", "oe").replace("ü", "ue").replace("ß", "ss")
    s = unicodedata.normalize("NFKD", s)
    return "".join(ch for ch in s if not unicodedata.combining(ch))


# ---------------------------------------------------------------- publishers

@lru_cache(maxsize=1)
def publishers() -> dict:
    cfg = json.loads(PUBLISHERS.read_text(encoding="utf-8"))
    by_domain: dict[str, tuple[str, int]] = {}
    by_name: dict[str, tuple[str, int]] = {}
    for key, f in cfg["families"].items():
        for d in f.get("domains", []):
            by_domain[d.lower()] = (key, int(f["tier"]))
        for n in f.get("names", []):
            by_name[fold(n).strip()] = (key, int(f["tier"]))
    for d in cfg["official"]["domains"]:
        by_domain.setdefault(d.lower(), (f"official:{d.lower()}", 1))
    return {"tier_scores": {int(k): v for k, v in cfg["tier_scores"].items()}, "issuer_keys": set(cfg["issuer_source_keys"]),
            "distributors": {d.lower() for d in cfg["release_distributors"]["domains"]}, "by_domain": by_domain, "by_name": by_name}


def host_of(url_or_name: str | None) -> str:
    s = (url_or_name or "").strip().lower()
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", s).split("/")[0].split(":")[0]
    return s[4:] if s.startswith("www.") else s


def _domain_hit(host: str, table) -> str | None:
    """The listed domain this host belongs to (the domain itself or a subdomain of it)."""
    parts = host.split(".")
    for i in range(len(parts) - 1):
        d = ".".join(parts[i:])
        if d in table:
            return d
    return None


def site_family(host: str) -> str:
    """Family of an unlisted outlet: its registrable-looking domain (last two labels, three for co.uk and the like)."""
    parts = host.split(".")
    n = 3 if len(parts) >= 3 and parts[-2] in ("co", "com", "org", "net", "ac", "gov") and len(parts[-1]) == 2 else 2
    return "site:" + ".".join(parts[-n:]) if host else "site:unknown"


def outlet_by_name(name: str | None) -> tuple[str, int] | None:
    return publishers()["by_name"].get(fold(name).strip()) if name else None


ADHOC = re.compile(r"\b(?:eqs|dgap)[- ]adhoc\b|\bad[- ]hoc\b|\binsiderinformation\b|\binside information\b|art(?:ikel|\.)? ?17 mar",
                   re.I)


def family_and_tier(item: dict) -> tuple[str, int]:
    """(publisher family, tier 1-4) of one news item. Issuer channels and release distributors are the issuer's
    family ('issuer:<company id>'), tier 1; a headline flagged as an ad hoc disclosure is tier 1 from any outlet."""
    p = publishers()
    host = host_of(item.get("url")) or host_of(item.get("source_name"))
    issuer = f"issuer:{item.get('company_id')}"
    if item.get("source_key") in p["issuer_keys"] or _domain_hit(host, p["distributors"]):
        return issuer, 1
    hit = _domain_hit(host, p["by_domain"])
    fam, tier = p["by_domain"][hit] if hit else (outlet_by_name(item.get("source_name")) or (site_family(host), 4))
    if ADHOC.search(item.get("title") or ""):
        tier = 1
    return fam, tier


def tier_score(tier: int | None) -> int:
    return publishers()["tier_scores"].get(tier or 4, 30)


# ---------------------------------------------------------------- syndication

def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


def trigrams(text: str) -> set[tuple[str, str, str]]:
    w = _words(text)
    return {tuple(w[i:i + 3]) for i in range(len(w) - 2)}


def containment(a: str, b: str) -> float:
    """Share of the shorter text's word 3-grams found in the other (containment, not Jaccard: feeds cut teasers
    at different lengths)."""
    ta, tb = trigrams(a), trigrams(b)
    if not ta or not tb:
        return 0.0
    small, big = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    return len(small & big) / len(small)


def _grams(item: dict) -> set | None:
    """Word 3-grams of headline + teaser, kept on the item; None when the text is too short to call it a copy."""
    if "_grams" not in item:
        text = f"{item.get('title') or ''} {item.get('description') or ''}"
        item["_grams"] = trigrams(text) if len(_words(text)) >= SYNDICATION_MIN_WORDS else None
    return item["_grams"]


def is_copy(a: dict, b: dict) -> bool:
    ga, gb = _grams(a), _grams(b)
    if not ga or not gb:
        return False
    small, big = (ga, gb) if len(ga) <= len(gb) else (gb, ga)
    return len(small & big) / len(small) >= SYNDICATION_MIN


def _listed(fam: str, tier: int) -> bool:
    return not fam.startswith("site:") and tier <= 3


def publisher_groups(items: list[dict]) -> dict[str, str]:
    """family -> representative family after joining syndicated copies. Items need 'family' and 'tier'.
    Joining only ever lowers the count; two listed families (tier 1-3) are never joined."""
    parent = {it["family"]: it["family"] for it in items}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, a in enumerate(items):
        for b in items[i + 1:]:
            fa, fb = find(a["family"]), find(b["family"])
            if fa == fb or (_listed(a["family"], a["tier"]) and _listed(b["family"], b["tier"])):
                continue
            if is_copy(a, b):
                parent[max(fa, fb)] = min(fa, fb)
    return {f: find(f) for f in parent}


# ---------------------------------------------------------------- event type
#
# Rules over the headline written as plain words: folded (lowercase, umlauts written out) and every run of characters
# other than a-z and 0-9 turned into one space ("Lufthansa-Aktie" -> "lufthansa aktie", "S&P" -> "s p", "$6.3" -> "6 3").
# A phrase is a sequence of word patterns separated by spaces:
#   word         exactly this word                 uebernahme*      a word that starts with it
#   *klage       a word that ends in it            *kapitalerhoehung*  a word that contains it (German compounds)
#   +zahlen      a word that ends in it after at least one more letter ("quartalszahlen", not the verb "zahlen")
#   a|b          either word; in a phrase without ~ the | separates whole phrases ("job cuts|layoffs")
#   ~  ~5        up to 3 (5) other words in between                    #   a number
# A rule (type, severity, phrases, exceptions) matches when one of its phrases matches and none of its exceptions does.
# Rules are tried in this order and the first match gives the type: the specific reading before the general one
# ("upgrades Siemens to buy" is a rating, not a purchase; "declares quarterly dividend" a dividend, not results;
# "to report results on 5 May" a date, not results; "raises outlook" beats the results it comes with, "reaffirms
# outlook" does not). Written for Open Company Facts; the headline set in tests/fixtures/news_event_headlines.json
# holds the expected type of each pattern (tests/api/test_news_scoring_rules.py).

_W = "[a-z0-9]"
RATING_WORDS = "buy|sell|hold|neutral|overweight|underweight|outperform|underperform|accumulate|reduce|add|kaufen|verkaufen|halten|equal|market|sector|strong"
RATING_STRICT = "buy|sell|hold|neutral|overweight|underweight|outperform|underperform|accumulate|kaufen|verkaufen|halten"
ROLES = ("ceo|cfo|coo|cto|cio|cmo|chro|cso|cdo|chief|president|chairman|chairwoman|chairperson|chair|board|director|"
         "directors|vorstand*|*vorstand|aufsichtsrat*|+chef|chefin|+chefin|geschaeftsfuehr*|leiter|leiterin|head|managing|"
         "treasurer|counsel|executive|leadership|vorsitz*|+vorsitz|*vorsitzende*|*vorsitzender")
TOP_ROLES = "ceo|cfo|coo|cto|chief|chairman|chairwoman|chair|president|vorstand*|*vorstand|+chef|chefin|aufsichtsrat*|leiter|leiterin|head"
ROLE_VERBS = ("appoint*|reappoint*|named|names|name|nominat*|become|becomes|promoted|promotes|joins|joined|hires|hired|"
              "resign*|retire*|depart*|leave|leaves|ousted|fired|dismiss*|succeed*|successor*|succession|nachfolg*|"
              "ernenn*|ernannt|beruft|berufen|berufung|bestell*|verlaenger*|verlaesst|verlassen|zurueck|ruecktritt*|abberuf*|"
              "wechsel*|+wechsel|transition|replac*|appointment*|elect|elects|elected|gewaehlt|uebernimmt")

EVENT_RULES: list[tuple[str, int, tuple[str, ...], tuple[str, ...]]] = [
    ("insolvency", 95, (
        "*insolven*", "bankrupt*", "chapter 11", "zahlungsunfaehig*", "schutzschirm*", "glaeubigerschutz*", "starug",
        "creditor protection", "enters|entered|placed|goes|went ~2 administration|receivership", "receivership",
    ), ()),
    ("profit_warning", 90, (
        "*gewinnwarnung*", "*umsatzwarnung*", "profit warning*", "*prognosesenkung*",
        "senkt|senken|kappt|kappen|kassiert|kassieren|reduziert|reduzieren|korrigiert|korrigieren ~3 "
        "prognose*|*prognose|ausblick*|jahresziel*|gewinnziel*|umsatzziel*|ergebnisziel*|ziele",
        "prognose*|*prognose|ausblick|jahresziel* ~2 gesenkt|gekappt|kassiert|reduziert|zurueckgezogen",
        "cuts|cut|lowers|lowered|slashes|slashed|trims|trimmed|withdraws|withdrew|pulls|pulled|reduces|reduced|scraps|"
        "scrapped|suspends|suspended ~3 outlook|guidance|forecast|forecasts|targets",
        "outlook|guidance|forecast ~2 cut|lowered|slashed|withdrawn|trimmed|reduced",
        "warns|warned|warnt ~3 profit|profits|earnings|sales|revenue|revenues|demand|margin|margins|results|gewinn|umsatz",
    ), ("price target*", "*kursziel*", "ziel fuer", "analyst*")),
    ("rating", 50, (
        f"upgrade|upgrades|upgraded|upgrading|downgrade|downgrades|downgraded|downgrading ~4 to|from|at ~2 {RATING_WORDS}",
        "upgrade|upgrades|upgraded|downgrade|downgrades|downgraded ~4 stock|shares|aktie|aktien",
        "analyst|analysts|broker|brokers ~3 upgrade*|downgrade*",
        "price target*|target price*|kursziel*|*kursziel*",
        "hochgestuft|heraufgestuft|herabgestuft|abgestuft|runtergestuft|raufgestuft|hochstufung|heraufstufung|herabstufung|abstufung",
        "stuft|stufen|stufte ~4 hoch|herauf|herab|ab|rauf|runter|auf",
        f"hebt|senkt|setzt|belaesst|bestaetigt|nimmt ~4 auf {RATING_WORDS}",
        "hebt|senkt|erhoeht|reduziert|bestaetigt|belaesst ~3 ziel fuer",
        "*einstufung*", "kaufempfehlung*|verkaufsempfehlung*|kaufvotum|verkaufsvotum",
        "initiat*|starts|started|begins|resumes|resumed|assumes ~3 coverage",
        f"reiterat*|maintain*|keeps|reaffirm*|affirm* ~3 {RATING_STRICT}",
        "overweight|underweight|outperformer|equal weight|equalweight|market perform|sector perform|sector weight",
        f"rated|rating|ratings|votum ~2 {RATING_STRICT}",
        "credit rating*|kreditrating*|bonitaetsnote*|rating agency|ratingagentur*|moody s|fitch|s p global ratings|"
        "scope ratings|dbrs|investment grade|junk status|ramschniveau|ramschstatus",
        "rating ~2 upgrade|downgrade|affirmed|bestaetigt|action|outlook",
    ), ()),
    ("capital_increase", 75, (
        "*kapitalerhoehung*", "capital increase", "capital raise|capital raising", "raises|raised|raise ~4 equity|capital",
        "funding round|financing round|*finanzierungsrunde*|series a|series b|series c|series d",
        "rights issue|rights offering", "bezugsrecht*|*bezugsrecht*", "aktienplatzierung*|privatplatzierung*|private placement",
        "platziert|platzieren ~5 aktien|anteile", "placement of ~4 shares|stock",
        "wandelanleihe*|+wandelanleihe*|*wandelschuldverschreibung*|umtauschanleihe*",
        "convertible ~2 notes|bonds|bond|debentures",
        "equity offering|stock offering|share offering|secondary offering|follow on offering|public offering|"
        "underwritten offering|registered direct offering|at the market offering",
        "offering of ~4 common|ordinary ~2 stock|shares", "neue aktien",
        "ipo|ipos|boersengang*|+boersengang|going public|initial public offering",
    ), ()),
    ("buyback", 45, (
        "buyback*|buy back|buys back|bought back|share repurchase*|stock repurchase*|repurchase program*|repurchase plan|"
        "repurchase authori*", "repurchases ~3 shares", "*rueckkauf*", "own shares|eigene aktien|eigener aktien|eigenen aktien|treasury shares",
    ), ()),
    ("dividend", 45, ("dividend|dividends|*dividende*|*dividend|ausschuettung*|+ausschuettung*", "payout ~2 to shareholders"), ()),
    ("directors_dealings", 35, (
        "directors dealings|director dealings|directors dealing", "eigengeschaeft*|+eigengeschaeft*",
        "managers transaction*|manager transaction*|pdmr",
        "insider ~2 buy|buys|buying|bought|sell|sells|selling|sold|kauf|kaeufe|verkauf|verkaeufe|kauft|verkauft",
        "art 19 mar|artikel 19 mar",
    ), ()),
    ("management_change", 65, (
        f"{ROLES} ~6 {ROLE_VERBS}", f"{ROLE_VERBS} ~6 {ROLES}",
        f"step|steps|stepping|stepped ~1 down|aside|back ~6 {ROLES}", f"{ROLES} ~6 step|steps|stepping|stepped ~1 down|aside",
        f"new|neuer|neue|neuen|interim|kommissarisch* ~1 {TOP_ROLES}", f"wird|werden ~2 {TOP_ROLES}",
        f"announces|announce|names|stellt ~3 as|als ~4 {ROLES}",
        "vorstandsvertrag*|leadership change|leadership transition|management change|fuehrungswechsel|*chefwechsel|"
        "vorstandswechsel|personalie|personalien",
    ), ()),
    ("takeover", 80, (
        "*uebernahme*", "uebernimmt|uebernehmen|uebernommen",
        "takeover*|take over|takes over|taking over|took over",
        "acquisition|acquisitions|acquire|acquires|acquired|acquiring|acquirer",
        "merger*|merge|merges|merged|merging", "fusion|fusionen|fusionier*|fusionsplaene|fusionsgespraeche",
        "bid for|bids for|tender offer|exchange offer|cash offer|all cash transaction|per share in cash|kaufangebot*|"
        "*uebernahmeangebot*|*pflichtangebot*|*umtauschangebot*",
        "squeeze out|beherrschungsvertrag*|delisting*|going private|take private|taken private|buyout*|management buyout",
        "buys|to buy|agrees to buy|agreed to buy|bought|kauft",
        "stake in|stake of|stake from|beteiligung an|anteil an|anteile an|mehrheit an|mehrheitsbeteiligung*|"
        "minderheitsbeteiligung*|anteilskauf*|*anteilskaufvertrag*|majority stake|minority stake|controlling stake",
        "divest*|disposal of", "sale of ~4 business|unit|division|stake|subsidiary|operations|portfolio|assets|segment",
        "sells|sold|sell|verkauft|veraeussert|veraeussern ~4 business|unit|division|stake|subsidiary|tochter*|sparte|"
        "geschaeft*|beteiligung*|anteil*|operations|portfolio|segment|assets",
        "spin off|spinoff|carve out|abspaltung*",
    ), ("customer acquisition|talent acquisition|data acquisition|user acquisition|acquisition cost*",
        "nuclear fusion|fusion energy|fusion power|fusion reactor|kernfusion*|fusionsenergie",
        "kostenuebernahme|amtsuebernahme|verantwortungsuebernahme", "of the year")),
    ("restructuring", 65, (
        "*stellenabbau*", "*arbeitsplatzabbau*",
        "job cuts|job losses|layoff|layoffs|lay off|lays off|laid off|redundanc*|headcount reduction",
        "cut|cuts|cutting|slash|slashes|slashing|eliminate|eliminates|eliminating|shed|sheds|shedding ~3 "
        "jobs|positions|roles|workforce|staff|employees",
        "streicht|streichen|abbau|abbauen|baut ~4 stellen|jobs|arbeitsplaetze",
        "restruktur*|*restrukturierung*|restructur*|reorganis*|reorganiz*|neuausrichtung|sanierungsplan*|sanierungskurs|"
        "sanierungsfall|sanierungsprogramm*|sanierungskonzept*|turnaround",
        "closes|close|closing|closure|shuts|shut|shutting|schliesst|schliessen ~3 plant|plants|factory|factories|site|"
        "sites|werk|werke|standort*|fabrik*|mill",
        "werksschliessung*|plant closure*|site closure*|*standortschliessung*",
        "sparprogramm*|+sparprogramm*|*sparpaket*|kostensenkung*|cost cutting|cost cuts|cost reduction program*|"
        "cost savings program*|efficiency program*|kurzarbeit",
    ), ()),
    ("litigation", 60, (
        "*klage|*klagen|klagt|verklagt|verklagen|anklage*|lawsuit*|sues|sued|suing",
        "court|courts|*gericht|*gerichts|*gerichte|*gerichten|*gerichtshof|gerichtlich*|tribunal",
        "urteil|urteile|*urteil|ruling|verdict|judgment|judgement|jury",
        "wins|won|loses|lost|files|filed|rejects|rejected|dismisses|dismissed ~2 appeal|appeals|lawsuit|suit|claims|case",
        "appeals court|berufung eingelegt",
        "ermittlung*|+ermittlung*|ermittelt|investigation*|investigat*|probe|probes|razzia|durchsuchung*|staatsanwalt*|"
        "prosecutor*|prosecution|attorney general|attorneys general|indict*|charged with|charges against|faces charges",
        "*bussgeld*|fined|penalty|penalties|geldstrafe*|+strafe", "fines ~3 for|over",
        "kartell|kartelle|kartellverfahren|kartellstrafe*|kartellvorwurf*|kartellermittlung*",
        "antitrust ~3 probe|investigation|lawsuit|case|fine|suit",
        "class action|sammelklage*|musterfeststellungsklage*|schadenersatz*|schadensersatz*",
        "damages ~2 claim*|lawsuit|award*",
        "settle|settles|settled|settlement ~3 lawsuit|lawsuits|claims|case|charges|probe|investigation|suit|dispute",
        "rechtsstreit*|*rechtsstreit|gerichtsverfahren|strafverfahren|verfahren gegen",
        "legal ~2 dispute|action|battle|proceedings|challenge", "patent ~2 dispute|infringement|lawsuit|klage|streit",
        "allegation*|vorwurf|vorwuerfe|+vorwurf|+vorwuerfe|accused|accuses|beschuldigt",
        "fraud|betrug|bribery|korruption*|bestechung*|money laundering|geldwaesche*|whistleblower",
    ), ("investigational", "investigator*", "tips", "how to", "erkennen", "protect yourself|protect your|protect customers",
        "prevent fraud|fraud prevention", "fight against", "awareness", "scam|scams|scammer*")),
    ("guidance", 60, (
        "raises|raised|raise|lifts|lifted|lift|increases|increased|boosts|boosted|ups|upped|upgrades|upgraded|improves|"
        "improved|hikes|hiked ~3 outlook|guidance|forecast|forecasts|fy|targets|target|ambitions|expectations|view",
        "outlook|guidance|forecast|prognose|ausblick|jahresziel* ~2 raised|lifted|increased|upgrade|upgraded|improved|"
        "angehoben|erhoeht|hochgesetzt|verbessert",
        "guidance upgrade|outlook upgrade|*prognoseerhoehung*|*prognoseanhebung*",
        "hebt|heben|erhoeht|erhoehen|verbessert ~3 prognose*|*prognose|ausblick*|jahresziel*|*ziele|ziele|gewinnziel*|"
        "umsatzziel*|ergebnisziel*|margenziel*|mittelfristziel*",
        "provides|providing|gives|issues|initiates|introduces|updates|update ~4 outlook|guidance|forecast|expectations",
    ), ()),
    ("clinical", 50, (
        "phase 1|phase 2|phase 3|phase i|phase ii|phase iii|phase 1b|phase 2a|phase 2b|phase iib|phase iia",
        "pivotal", "topline ~2 results|data", "top line results|top line data", "primary endpoint*|secondary endpoint*",
        "clinical ~3 trial*|study|studies|data|results|program*|programme*|development|hold",
        "trial|trials|studie|studien ~3 results|data|met|meets|failed|fails|success*|erfolgreich|ergebnis*|daten",
        "studienergebnis*|*studiendaten*",
        "positive|negative|topline|interim|final ~3 data|results",
        "data ~8 cancer|tumor|tumour|patients|disease|syndrome|carcinoma|leukemia|lymphoma|vaccine|therapy",
        "investigational", "overall survival|progression free",
    ), ("data center*", "data centre*", "rechenzentr*")),
    # product recalls (regulatory): also the German separable verb ("ruft 120.000 Fahrzeuge zurück") and the participle;
    # a bond or share that is called back is financing, not a recall
    ("regulatory", 55, (
        "recall|recalls|recalled|recalling|rueckruf*|+rueckruf*|zurueckgerufen|zurueckrufen",
        "ruft|rufen|rief|riefen ~6 zurueck",
    ), ("anleihe*|+anleihe|*anleihen|bond|bonds|schuldschein*|botschafter*|ambassador*|recall election|recall vote|"
        "hauptversammlung|general meeting",)),
    ("regulatory", 55, (
        "fda|ema|chmp|nmpa|pmda|mhra|swissmedic|bfarm",
        "approval|approvals",
        "approved|approves|approve ~3 in|by|for ~2 us|eu|europe|japan|china|uk|canada|fda|ema|regulator*|authorities|"
        "commission|treatment|patients|use|sale",
        "receives|received|grants|granted|wins|won|secures|obtains|obtained ~3 approval|clearance|zulassung|authori*",
        "*zulassung*|zugelassen|marketing authori*",
        "genehmig*|*genehmigung*", "clearance", "cleared ~3 by|for", "510 k", "fedramp", "ce mark*",
        "regulator|regulators|regulatory|regulierer|aufsichtsbehoerde*|*aufsicht|bafin|finma|esma|kartellamt|"
        "bundeskartellamt|bundesnetzagentur|competition authority|wettbewerbsbehoerde*",
        "antitrust ~2 approval|clearance",
        "recall|recalls|recalled|rueckruf*|+rueckruf*", "rate case|price cap", "sanction|sanctions|sanktion*",
        "license|licence|lizenz ~2 granted|revoked|entzogen|erteilt", "warning letter|import alert|complete response letter",
    ), ("shareholder*", "board", "aufsichtsrat*", "hauptversammlung", "general meeting", "neuzulassung*", "*neuzulassungen")),
    ("investor_event", 15, (
        "to|will ~1 report|announce|release|publish|host|hold|webcast ~7 results|earnings|call|webcast|conference|"
        "investor*|figures|zahlen|bericht",
        "date|dates|timing|schedule ~3 for|of ~7 results|earnings|release|call",
        "conference call date|earnings date|release date|call date",
        "schedules|scheduled|sets|set ~6 call|date|release",
        "announcement set|earnings advisory|results advisory",
        "announces|announce ~6 conference|earnings call", "announces|announce ~6 webcast",
        "webcast of|webcast for|webcasts",
        "zahlen|+zahlen|ergebnisse|bericht|+bericht ~5 veroeffentlichen|vorlegen|bekanntgeben|vorstellen",
        "participat*|present|presents|presenting|speak|speaks|speaking|attend|attends ~8 conference|conferences|"
        "summit|forum|symposium|investor*|fireside",
        "fireside chat", "investor day|investor conference*|investor call|investor presentation|investor update|"
        "investor site visit|capital markets day|kapitalmarkttag|analyst day|analyst meeting|roadshow",
        "hauptversammlung|annual general meeting|annual meeting of shareholders|general meeting|agm|egm|nomination committee",
    ), ()),
    ("earnings", 55, (
        "quarter|quarterly|quarters|annual|fy|interim|preliminary|financial|"
        "operating|earnings|fiscal|record|months|half|q1|q2|q3|q4|h1|h2|1q|2q|3q|4q|year ~3 results",
        "results ~3 for|of ~3 quarter|q1|q2|q3|q4|fiscal|first|second|third|fourth|full|year|nine|six|three|period|half|months",
        "reports|reported|posts|posted|delivers|delivered|announces|announced ~5 revenue|revenues|sales|profit|profits|loss|"
        "losses|earnings|ebitda|ebit|eps|results|growth|quarter|margin|income|turnover",
        "q1|q2|q3|q4|1q|2q|3q|4q|*quartal*",
        "+zahlen", "zahlen ~2 fuer|zum|zur|zu ~3 quartal*|geschaeftsjahr|halbjahr|jahr|monate",
        "berichtet|berichten|legt|legen|veroeffentlicht|meldet|melden|praesentiert ~4 zahlen|ergebnis*|umsatz*|gewinn*|bilanz",
        "halbjahr*|+halbjahr*|bilanz|bilanzpressekonferenz|jahresabschluss|*umsatz|umsatz*|+gewinn|gewinn|gewinne|gewinns|"
        "verlust|verluste|nettoverlust|quartalsverlust|jahresverlust|*ueberschuss|ueberschuss|"
        "*ergebnis|*ergebnisse|ergebniswende|ergebnisanstieg|ergebnisrueckgang|ergebnissprung",
        "net income|net profit|net loss|operating profit|operating income|pre tax|pretax|profit before tax|gross margin|"
        "operating margin|ebitda|ebit|eps|earnings per share|free cash flow|turnover|organic growth|like for like|"
        "comparable sales|same store sales|order intake|auftragseingang*",
        "profit|profits|revenue|revenues|sales|earnings ~2 rise|rises|rose|jump|jumps|jumped|fall|falls|fell|drop|drops|"
        "dropped|slump*|surge*|soar*|grow|grows|grew|growth|increase*|decline*|beat|beats|miss|misses|missed|top|tops|"
        "topped|up|down|double*|record|climb*|slip*|plunge*",
        "record ~2 profit|revenue|revenues|sales|earnings|results|quarter|year|umsatz|gewinn",
        "nine months|nine month|9 months|9 month|first half|neun monate*|neunmonats*", "ersten ~2 monate|monaten",
        "neuf premiers mois|chiffre d affaires|chiffres cles|premier semestre",
        "trading update|trading statement|business update|pre close|preclose|zwischenmitteilung|quartalsmitteilung|"
        "quarterly statement|interim statement|interim report|annual report|geschaeftsbericht|halbjahresbericht|quartalsbericht",
        "assets under management|verwaltetes vermoegen",
        "beats|beat|misses|missed|tops|topped ~3 estimates|expectations|forecasts|consensus|erwartungen|prognosen",
        "erwartungen ~2 uebertroffen|verfehlt", "uebertrifft|verfehlt ~3 erwartungen|prognose*|schaetzung*",
    ), ("survey", "umfrage*", "research", "study", "studie", "wahl*", "election*")),
    ("guidance", 50, (
        "reaffirms|reaffirmed|affirms|affirmed|confirms|confirmed|reiterates|reiterated|maintains|maintained|narrows|"
        "narrowed|updates|updated|bestaetigt|bekraeftigt|konkretisiert|praezisiert ~3 outlook|guidance|forecast|"
        "prognose*|*prognose|ausblick*|jahresziel*|ziele|targets",
        "prognose|ausblick ~2 bestaetigt|bekraeftigt|konkretisiert", "*prognosebestaetigung*",
    ), ()),
    ("financing", 40, (
        "senior notes|senior secured notes|senior unsecured notes|notes offering|notes due|bond issue|bond offering|"
        "anleihe*|+anleihe*|schuldschein*|+schuldschein*|green bond*|eurobond*|commercial paper",
        "issues|issue|issued|places|placed|prices|priced|raises ~3 bond|bonds", "bond|bonds ~2 offering|issue|issuance|placement|due",
        "offering of ~4 notes", "pricing of ~6 offering|notes", "prices ~4 offering|notes",
        "credit facility|credit facilities|revolving credit|revolving facility|term loan|loan facility|kreditlinie*|"
        "konsortialkredit*|darlehen*|+darlehen*|kreditvertrag*|finanzierungsvertrag*",
        "refinanc*|refinanzier*|+refinanzierung*|securiti*|verbriefung*|redemption|redeem*|tilgung*",
        "debt ~2 offering|issue|financing|reduction|repayment|exchange|tender|placement",
    ), ()),
    ("voting_rights", 20, (
        "stimmrecht*|+stimmrecht*|voting rights|total number of voting|wphg|major shareholding*|major holding*|"
        "bedeutende beteiligung*|meldeschwelle*|schwellenwert*",
        "notification of ~3 holding|holdings", "beteiligung ~2 auf #",
        "erhoeht|reduziert|senkt|increases|reduces ~2 beteiligung|stake|holding", "anteil ~3 auf #",
        "share capital|grundkapital|outstanding shares|number of shares|aktien und stimmrechte|antal roester|antal aktier",
    ), ()),
    ("order", 40, (
        "auftrag|auftraege|+auftrag|+auftraege|auftrags*|+auftrags*", "zuschlag|zuschlaege|+zuschlag",
        "awarded|awards|award|wins|won|secures|secured|lands|landed|receives|received|books|booked|signs|signed|obtains|"
        "nets|bags ~5 contract|contracts|order|orders|project|projects|deal|deals|tender|tenders|framework",
        "awarded #", "contract award*|auftragsvergabe", "contract|contracts|order|orders|deal ~2 worth|valued|supply|deliver|build",
        "liefervertrag*|+liefervertrag*|rahmenvertrag*|+rahmenvertrag*",
        "selected|chosen|picked|tapped ~4 to|as|by|for", "selects|chooses|picks|taps|beauftragt|beauftragen|beauftragung",
    ), ("in order to", "in order for")),
    ("partnership", 30, (
        "partner|partners|partnering|partnered|partnership*|+partnerschaft*|partnerschaft*|kooperation*|+kooperation*|"
        "cooperation|collaborat*|zusammenarbeit|samarbejde|samarbete|team up|teams up|teamed up|teaming up|alliance|"
        "allianz|joint venture*|memorandum of understanding|mou|joins forces|join forces|associe|strategic agreement|"
        "exclusive agreement|agreement with|vereinbarung mit|letter of intent|absichtserklaerung",
        "sign|signs|signed|enter|enters|entered|unterzeichnet|schliesst|schliessen ~3 agreement|agreements|vereinbarung*|abkommen",
        "strategic|exclusive|licensing|content|distribution ~3 agreement|agreements",
    ), ("partner of the year", "client partner|managing partner|senior partner|general partner|limited partner|partner at")),
    ("product", 30, (
        "launch|launches|launched|launching|unveil*|introduc*|debut|debuts|debuted|rolls out|rolled out|rolling out|"
        "roll out|rollout|markteinfuehrung*|praesentiert|new product*|neues produkt|neue produkte|now available|"
        "available now|generally available|general availability",
        "stellt ~4 vor", "bringt ~4 auf den markt",
        "expands|expanded|extends|bolsters|erweitert ~6 portfolio|family|lineup|range|sortiment|angebot|offering|platform|suite",
        "showcase*", "new ~2 platform|solution|solutions|feature|features|capabilit*|service|model|version|generation",
        "neue generation|ai native",
    ), ()),
]


def _alt(a: str) -> str:
    if a == "#":
        return r"\d+"
    lead = tail = ""
    if a[0] in "+*":
        lead, a = _W + ("+" if a[0] == "+" else "*"), a[1:]
    if a.endswith("*"):
        tail, a = _W + "*", a[:-1]
    return lead + re.escape(a) + tail


def phrase_regex(phrase: str) -> str:
    """One phrase of the rule language above as a regular expression over plain words."""
    if "~" not in phrase and "|" in phrase:  # without a gap, | separates whole phrases ("job cuts|layoffs")
        return "|".join(phrase_regex(p) for p in phrase.split("|"))
    out: list[str] = []
    gap = 0
    for tok in phrase.split():
        if tok[0] == "~":
            gap = int(tok[1:] or 3)
            continue
        if out:
            out.append(f"(?: {_W}+){{0,{gap}}} " if gap else " ")
        out.append("(?:" + "|".join(_alt(a) for a in tok.split("|")) + ")")
        gap = 0
    return "(?<![a-z0-9])" + "".join(out) + "(?![a-z0-9])"


def _rx(phrases: tuple[str, ...]):
    return re.compile("|".join(phrase_regex(p) for p in phrases)) if phrases else None


_EVENT_RX = [(t, s, _rx(p), _rx(x)) for t, s, p, x in EVENT_RULES]
EVENT_TYPES = tuple(dict.fromkeys(t for t, _, _, _ in EVENT_RULES))
OTHER_SEVERITY = 25
ADHOC_SEVERITY = 85  # inside information is price-relevant by law: at least this severe, typed by its topic when it names one


def plain_words(text: str | None) -> str:
    """Folded text as words separated by single spaces: what the event rules read."""
    return " ".join(re.findall(r"[a-z0-9]+", fold(text)))


def event_rule(text: str | None) -> tuple[str, int] | None:
    """(type, severity) of the first event rule that matches this text, None when none does."""
    w = plain_words(text)
    if not w:
        return None
    for typ, sev, rx, ex in _EVENT_RX:
        if rx.search(w) and not (ex and ex.search(w)):
            return typ, sev
    return None


HISTORICAL = re.compile(r"\bvor \d+ jahren\b|\b\d+ years ago\b|\bjahrestag|\banniversary\b|\bon this day\b|\bthis day in history\b|"
                        r"\bheute vor\b|\bjubilaeum\b|\b\d+ jahre nach\b|\b\d+ years after\b|\brueckblick\b|\blooking back\b|"
                        r"\bthrowback\b|\bwas (?:heute )?vor \d+ jahren\b|\bdamals\b|\bhistory of\b|\bgeschichte (?:von|des|der)\b|"
                        r"^\d+ (?:jahre|years)\b|\b\d+(?:st|nd|rd|th) anniversary\b|\b\d+ jahre (?:jubilaeum|firmengeschichte)\b")
LIFESTYLE = re.compile(r"\brezept\w*|\brecipe|\bhoroscope|\bhoroskop|\bcelebrit|\bpromi\b|\bpromis\b|\bfashion\b|\bmode[- ]?trend|"
                       r"\burlaubstipp|\btravel tips\b|\bgift guide\b|\bgeschenkideen|\bbest gifts\b|\bschnaeppchen|\bdeals? of the day\b|"
                       r"\bblack friday\b|\bcyber monday\b|\bgewinnspiel|\bsweepstake|\bquiz\b|\bkreuzwortraetsel|\bin pictures\b|"
                       r"\bbildergalerie|\bwallpaper\b|\bunboxing\b|\bstyling\b|\bdiaet\b|\bdiet tips\b|\bholiday (?:season|shopping|"
                       r"gifts?|style|decorations?|fraud|scams?)\b|\bthis holiday\b|\bthe holidays\b|\bweihnacht\w*|\bchristmas\b|"
                       r"\bthanksgiving\b|\bgifts?\b|\btips\b|\bgetaway\b")

EVENT_LABELS: dict[str, tuple[str, str]] = {
    "insolvency": ("Insolvency", "Insolvenz"),
    "profit_warning": ("Profit warning", "Gewinnwarnung"),
    "takeover": ("Takeover / merger", "Übernahme / Fusion"),
    "ad_hoc": ("Ad hoc disclosure", "Ad-hoc-Mitteilung"),
    "capital_increase": ("Capital increase", "Kapitalerhöhung"),
    "restructuring": ("Restructuring / job cuts", "Umbau / Stellenabbau"),
    "management_change": ("Management change", "Führungswechsel"),
    "litigation": ("Legal / investigation", "Rechtsstreit / Ermittlungen"),
    "guidance": ("Outlook", "Prognose"),
    "clinical": ("Clinical data", "Studiendaten"),
    "regulatory": ("Regulatory", "Behörden / Zulassung"),
    "investor_event": ("Investor dates", "Termine für Anleger"),
    "earnings": ("Results", "Geschäftszahlen"),
    "rating": ("Rating / analysts", "Rating / Analysten"),
    "dividend": ("Dividend", "Dividende"),
    "buyback": ("Share buyback", "Aktienrückkauf"),
    "financing": ("Debt financing", "Fremdfinanzierung"),
    "order": ("Order / contract", "Auftrag / Vertrag"),
    "partnership": ("Partnership", "Partnerschaft"),
    "directors_dealings": ("Directors' dealings", "Directors' Dealings"),
    "product": ("Product", "Produkt"),
    "voting_rights": ("Voting rights", "Stimmrechte"),
    "retrospective": ("Looking back", "Rückblick"),
    "lifestyle": ("Lifestyle", "Lifestyle"),
    "other": ("Other", "Sonstiges"),
}
TIER_LABELS: dict[int, tuple[str, str]] = {
    1: ("Issuer / official", "Emittent / amtlich"),
    2: ("Agency / business press", "Agentur / Wirtschaftspresse"),
    3: ("Press", "Presse"),
    4: ("Aggregator / other", "Aggregator / sonstige"),
}


def classify(title: str | None, description: str | None = None) -> tuple[str, int, bool, bool]:
    """(event type, severity, historical, lifestyle) from the headline (and teaser, which only adds a type when the
    headline has none)."""
    t = fold(title)
    hist, life = bool(HISTORICAL.search(t)), bool(LIFESTYLE.search(t))
    best = event_rule(title) or event_rule(description) or ("other", OTHER_SEVERITY)
    if ADHOC.search(t):
        best = (best[0] if best[0] != "other" else "ad_hoc", max(best[1], ADHOC_SEVERITY))
    if hist:
        return "retrospective", best[1], True, life
    if life and best[0] in ("other", "product"):
        return "lifestyle", best[1], hist, True
    return best[0], best[1], hist, life


@lru_cache(maxsize=1)
def score_version() -> str:
    """Fingerprint of everything a stored score depends on: the event rules, the publisher table and the constants.
    Stored with each story (news_stories.score_version); a new value makes app.news_cluster score every story again,
    a slice per run."""
    h = hashlib.sha256()
    h.update(repr(EVENT_RULES).encode())
    h.update(PUBLISHERS.read_bytes())
    h.update(repr((HISTORICAL.pattern, LIFESTYLE.pattern, ADHOC.pattern, OTHER_SEVERITY, ADHOC_SEVERITY, CONFIRM_CAP,
                   CONFIRM_POINTS, HISTORICAL_CAP, LIFESTYLE_CAP, SYNDICATION_MIN, SYNDICATION_MIN_WORDS,
                   RANK_POINTS_PER_DAY, BREAKING_SPAN, DEVELOPING_SPAN, BREAKING_MAX_AGE, SETTLED_AFTER)).encode())
    return "score-" + h.hexdigest()[:12]


def confirmation(publisher_count: int) -> int:
    return min(CONFIRM_CAP, max(0, publisher_count - 1)) * CONFIRM_POINTS


def importance(severity: int, tier: int | None, publisher_count: int, historical: bool = False, lifestyle: bool = False) -> int:
    v = round(0.5 * severity + 0.25 * tier_score(tier) + 0.25 * confirmation(publisher_count))
    if historical:
        v = min(v, HISTORICAL_CAP)
    if lifestyle:
        v = min(v, LIFESTYLE_CAP)
    return max(0, min(100, v))


def credibility(tier: int | None, publisher_count: int) -> int:
    return max(0, min(100, round(0.6 * tier_score(tier) + 0.4 * confirmation(publisher_count))))


def importance_now(stored: int | None, published_at: datetime, now: datetime) -> int | None:
    """The stored importance with recency mixed in (same formula as the SQL in app/routers/news.py)."""
    if stored is None:
        return None
    age_h = max(0.0, (now - published_at).total_seconds() / 3600)
    return round((1 - RECENCY_SHARE) * stored + RECENCY_SHARE * 100 * math.exp(-age_h / RECENCY_HOURS))


# ---------------------------------------------------------------- story level

def peak(first_by_publisher: list[datetime]) -> tuple[int, datetime | None]:
    """Most publishers whose first item falls in one PEAK_WINDOW, and when that window began."""
    ts = sorted(first_by_publisher)
    best, at, j = 0, None, 0
    for i, t in enumerate(ts):
        while ts[j] < t - PEAK_WINDOW:
            j += 1
        if i - j + 1 > best:
            best, at = i - j + 1, ts[j]
    return best, at


def velocity_level(peak_count: int) -> str:
    return "spike" if peak_count >= VELOCITY_SPIKE else "elevated" if peak_count >= VELOCITY_ELEVATED else "normal"


def phase(first_seen: datetime, last_seen: datetime, now: datetime | None = None) -> str:
    """From the story's course and its age: settled when nothing new came for SETTLED_AFTER; sustained when reported
    over more than two days; breaking for one burst (< 6 h) first seen within the last 24 hours; developing otherwise.
    Without now, the course alone as of the last article."""
    now = now or last_seen
    span = last_seen - first_seen
    if now - last_seen > SETTLED_AFTER:
        return "settled"
    if span > DEVELOPING_SPAN:
        return "sustained"
    if span < BREAKING_SPAN and now - first_seen < BREAKING_MAX_AGE:
        return "breaking"
    return "developing"


def rank_score(importance: int | None, at: datetime | None) -> float | None:
    """Ranking key for sort=importance, stored so an index can serve it: importance minus RANK_POINTS_PER_DAY per day
    of age. Written as importance + points x days since RANK_EPOCH, which orders the same at any moment (the age of
    every item grows alike), so it needs no recomputation as time passes. A day of age weighs 5 points: an article
    of importance 70 from yesterday ranks with one of 65 from today."""
    if importance is None or at is None:
        return None
    return round(importance + RANK_POINTS_PER_DAY * (at - RANK_EPOCH).total_seconds() / 86400, 4)


def score_story(items: list[dict], now: datetime | None = None) -> tuple[dict, dict[str, dict]]:
    """Scores of one story and of each of its items. Items: id, company_id, source_key, source_name, url, title,
    description, published_at. Returns (story fields, {item id: item fields}). The stored phase is the one at now
    (default: the current time); the API works it out again when it answers."""
    for it in items:
        it["family"], it["tier"] = family_and_tier(it)
        it["event_type"], it["severity"], it["historical"], it["lifestyle"] = classify(it["title"], it.get("description"))
    groups = publisher_groups(items)
    first: dict[str, datetime] = {}
    for it in items:
        g = groups[it["family"]]
        first[g] = min(first.get(g, it["published_at"]), it["published_at"])
    n_pub = len(first)
    serious = [it for it in items if not it["historical"] and not it["lifestyle"]] or items
    top = max(serious, key=lambda it: (it["severity"], -it["tier"]))
    best_tier = min(it["tier"] for it in items)
    lead = min(items, key=lambda it: (it["tier"], -it["severity"], it["published_at"], str(it["id"])))
    pk, pk_at = peak(list(first.values()))
    first_seen = min(it["published_at"] for it in items)
    last_seen = max(it["published_at"] for it in items)
    span_h = max(1.0, (last_seen - first_seen).total_seconds() / 3600)
    all_hist = all(it["historical"] for it in items)
    all_life = all(it["lifestyle"] for it in items)
    story = {
        "title": lead["title"], "lead_item_id": lead["id"], "first_seen": first_seen, "last_seen": last_seen,
        "peak": pk, "peak_at": pk_at, "velocity": round(n_pub / span_h, 3), "velocity_level": velocity_level(pk),
        "item_count": len(items), "publisher_count": n_pub, "company_count": len({it["company_id"] for it in items}),
        "phase": phase(first_seen, last_seen, now or datetime.now(UTC)), "tier": best_tier,
        "event_type": "retrospective" if all_hist else "lifestyle" if all_life and top["event_type"] in ("other", "lifestyle") else top["event_type"],
        "importance": importance(top["severity"], best_tier, n_pub, all_hist, all_life),
        "credibility": credibility(best_tier, n_pub), "score_version": score_version(),
    }
    story["rank_score"] = rank_score(story["importance"], last_seen)
    per_item = {}
    for it in items:
        imp = importance(it["severity"], it["tier"], n_pub, it["historical"], it["lifestyle"])
        per_item[it["id"]] = {"publisher_family": it["family"], "tier": it["tier"], "event_type": it["event_type"],
                              "importance": imp, "credibility": credibility(it["tier"], n_pub),
                              "rank_score": rank_score(imp, it["published_at"])}
    return story, per_item


# ---------------------------------------------------------------- company level

def company_activity(rows: list[tuple[datetime, str | None]], now: datetime) -> dict:
    """News volume of one company: the last 48 h against the 30 days before (per 48 h). rows: (published_at,
    publisher family). 'elevated' from twice, 'spike' from three times the usual volume, and only when at least
    two publisher families carry it (one outlet's burst is no signal)."""
    recent = [(t, f) for t, f in rows if t > now - SPIKE_RECENT]
    base = [t for t, _ in rows if now - SPIKE_RECENT - SPIKE_BASELINE < t <= now - SPIKE_RECENT]
    families = len({f for _, f in recent if f})
    per = len(base) / (SPIKE_BASELINE / SPIKE_RECENT)
    ratio = len(recent) / per if per else (float(len(recent)) if recent else 0.0)
    level = "normal"
    if families >= SPIKE_MIN_FAMILIES:
        if ratio >= 3 and len(recent) >= 3:
            level = "spike"
        elif ratio >= 2 and len(recent) >= 2:
            level = "elevated"
    return {"items_48h": len(recent), "families_48h": families, "baseline_per_48h": round(per, 2),
            "ratio": round(ratio, 2), "level": level}
