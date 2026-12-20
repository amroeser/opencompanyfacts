"""Market-data routes: 13F holders, managers, insider transactions, dividend history,
reporting calendar, macro series. Sources and limits: """
import re
import time
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.db import connect
from app.dividends.history import dividend_history
from app.i18n import pick, tl
from app.main import _company_id

router = APIRouter(tags=["market data"])

# source notes hold (English, German) pairs; _src() resolves them per request
SEC_13F = {"name": ("SEC Form 13F data sets", "SEC-Datensätze Form 13F"), "url": "https://www.sec.gov/data-research/sec-markets-data/form-13f-data-sets",
           "licence": ("US public domain", "Gemeinfrei (US-Bundesbehörde)")}
SEC_345 = {"name": ("SEC Insider Transactions data sets (Forms 3, 4, 5)", "SEC-Datensätze Insidergeschäfte (Formulare 3, 4, 5)"),
           "url": "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets",
           "licence": ("US public domain", "Gemeinfrei (US-Bundesbehörde)")}
# EU notices (app.issuer_notices): managers' transactions (MAR Art. 19) and voting-rights notifications (TD Art. 12)
_ISSUER_LICENCE = ("Mandatory publication of the issuer; facts stored with a link to the issuer's notice",
                   "Pflichtveröffentlichung des Emittenten; gespeichert sind die Angaben mit einem Link auf die Mitteilung des Emittenten")
_AFM_LICENCE = ("Source: AFM (Netherlands Authority for the Financial Markets); reuse with acknowledgement of the AFM as source",
                "Quelle: AFM (niederländische Finanzmarktaufsicht); Weiterverwendung mit Nennung der AFM als Quelle")
ISSUER_MAR = {"name": ("Managers' transactions (MAR Art. 19) published on the issuers' own websites",
                       "Eigengeschäfte von Führungskräften (MAR Art. 19), veröffentlicht auf den Websites der Emittenten"), "url": None,
              "licence": _ISSUER_LICENCE}
AFM_MAR19 = {"name": ("AFM register: managers' transactions (MAR 19)", "AFM-Register: Eigengeschäfte von Führungskräften (MAR 19)"),
             "url": "https://www.afm.nl/en/sector/registers/meldingenregisters/transacties-leidinggevenden-mar19-", "licence": _AFM_LICENCE}
ISSUER_VR = {"name": ("Voting-rights notifications (WpHG § 40 / TD Art. 12) published on the issuers' own websites",
                      "Stimmrechtsmitteilungen (WpHG § 40 / TD Art. 12), veröffentlicht auf den Websites der Emittenten"), "url": None,
             "licence": _ISSUER_LICENCE}
AFM_SUBST = {"name": ("AFM register: substantial holdings", "AFM-Register: bedeutende Beteiligungen"),
             "url": "https://www.afm.nl/en/sector/registers/meldingenregisters/substantiele-deelnemingen", "licence": _AFM_LICENCE}
INSIDER_SOURCES = {"sec_form345": SEC_345, "issuer_ir": ISSUER_MAR, "afm_mar19": AFM_MAR19}
HOLDING_SOURCES = {"issuer_ir": ISSUER_VR, "afm": AFM_SUBST}


def _src(d: dict) -> dict:
    """A source note in the request's language."""
    return {k: pick(v) for k, v in d.items()}


class Holder(BaseModel):
    manager_cik: str
    manager_name: str
    is_curated: bool
    value_usd: float
    shares: float | None
    share_of_13f_value: float | None
    change_shares: float | None = None


class MajorHolding(BaseModel):
    """Latest voting-rights notification per holder (EU issuers)."""
    holder_name: str
    holder_seat: str | None
    voting_rights_pct: float | None        # voting rights attached to shares
    instruments_pct: float | None          # voting rights through instruments
    total_pct: float | None
    capital_pct: float | None = None       # AFM register only
    previous_total_pct: float | None
    threshold_crossed: float | None        # derived from the previous and the new share; null when it cannot be told
    direction: str | None                  # up | down
    threshold_date: str | None
    published_on: str | None
    regulator: str                         # WpHG | Wft
    source: str                            # issuer_ir | afm
    source_url: str | None


class Holders(BaseModel):
    period_end: str | None
    holders_total: int | None
    value_total_usd: float | None
    items: list[Holder]
    match_methods: dict[str, int]
    source: dict
    note: str
    major_holdings: list[MajorHolding] = []
    sources: list[dict] = []


class Position(BaseModel):
    cusip: str
    issuer_name: str
    title_of_class: str | None
    put_call: str | None
    value_usd: float
    shares: float | None
    weight: float
    company_slug: str | None
    company_name: str | None
    previous_shares: float | None = None
    change: str | None = None          # new | added | reduced | unchanged


class Manager(BaseModel):
    cik: str
    name: str
    name_as_filed: str | None = None
    is_curated: bool
    period_end: str | None
    previous_period_end: str | None
    total_value_usd: float
    positions: list[Position]
    positions_total: int = 0
    exited_total: int = 0
    options_value_usd: float = 0.0
    exited: list[Position]
    source: dict


class ManagerRef(BaseModel):
    cik: str
    name: str
    name_as_filed: str | None = None
    period_end: str | None
    total_value_usd: float | None
    positions: int


class InsiderTx(BaseModel):
    person_name: str
    relationship: str | None
    form: str
    filed_on: str | None
    transaction_date: str | None
    transaction_code: str | None
    code_label: str | None
    security_title: str | None
    shares: float | None
    price: float | None
    value: float | None
    acquired_disposed: str | None
    shares_after: float | None
    is_derivative: bool
    accession: str                         # SEC accession number; for EU rows the notice id or our row key
    filing_url: str                        # SEC filing index; for EU rows the notice on the issuer's site or the AFM register
    regulator: str = "SEC"                 # SEC | MAR
    source: str = "sec_form345"            # sec_form345 | issuer_ir | afm_mar19
    isin: str | None = None
    currency: str | None = None
    venue: str | None = None
    nature: str | None = None              # MAR: nature of the transaction as published


class Insiders(BaseModel):
    items: list[InsiderTx]
    total: int
    source: dict
    note: str
    sources: list[dict] = []


class CalendarItem(BaseModel):
    company_id: str
    company_slug: str
    company_name: str
    country_code: str | None
    report_kind: str
    period_end: str
    expected_date: str
    window_start: str | None
    window_end: str | None
    legal_deadline: str | None
    method: str
    basis: dict


class MacroSeries(BaseModel):
    id: str
    label: str
    unit: str
    frequency: str
    source: str
    source_url: str
    licence: str
    observations: list[tuple[str, float]]


CODES = {"P": ("Open-market purchase", "Kauf am Markt"), "S": ("Open-market sale", "Verkauf am Markt"),
         "A": ("Grant or award", "Zuteilung"), "M": ("Option exercise / conversion", "Optionsausübung / Wandlung"),
         "F": ("Tax withholding", "Einbehalt für Steuern"), "G": ("Gift", "Schenkung"),
         "D": ("Disposition to the issuer", "Abgabe an den Emittenten"), "C": ("Conversion of derivative", "Wandlung eines Derivats"),
         "X": ("Exercise of in-the-money option", "Ausübung einer Option im Geld"), "J": ("Other", "Sonstiges"),
         "W": ("Will or inheritance", "Erbschaft oder Vermächtnis"), "I": ("Discretionary transaction", "Geschäft nach Ermessen")}


MAJOR_NOTE = (" major_holdings: the latest voting-rights notification per holder (EU issuers: holdings reaching, exceeding or "
              "falling below 3, 5, 10, 15, 20, 25, 30, 50 or 75 % in Germany, 3 to 95 % in the Netherlands), from the issuers' "
              "own websites and the AFM register; a holder's share between notifications is not known.",
              " Bedeutende Beteiligungen: die jeweils letzte Stimmrechtsmitteilung je Inhaber (EU-Emittenten: Erreichen, "
              "Über- oder Unterschreiten von 3, 5, 10, 15, 20, 25, 30, 50 oder 75 % in Deutschland, 3 bis 95 % in den "
              "Niederlanden), von den Websites der Emittenten und aus dem AFM-Register; der Anteil eines Inhabers zwischen "
              "zwei Mitteilungen ist nicht bekannt.")


def _f(x):
    return float(x) if x is not None else None


def major_holdings(conn, cid, limit: int = 50) -> list[MajorHolding]:
    """Latest notification per holder (holder names compared without punctuation and case), largest first."""
    if not conn.execute("select to_regclass('major_holdings') is not null as ok").fetchone()["ok"]:
        return []
    rows = conn.execute(
        """select distinct on (lower(regexp_replace(holder_name, '[^[:alnum:]]+', ' ', 'g'))) *
           from major_holdings where company_id = %s
           order by lower(regexp_replace(holder_name, '[^[:alnum:]]+', ' ', 'g')), threshold_date desc nulls last,
                    published_on desc nulls last, retrieved_at desc""", (cid,)).fetchall()
    rows = sorted(rows, key=lambda r: -(r["total_pct"] if r["total_pct"] is not None else r["capital_pct"] or 0))[:limit]
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return [MajorHolding(holder_name=r["holder_name"], holder_seat=r["holder_seat"], voting_rights_pct=_f(r["voting_rights_pct"]),
                         instruments_pct=_f(r["instruments_pct"]), total_pct=_f(r["total_pct"]), capital_pct=_f(r["capital_pct"]),
                         previous_total_pct=_f(r["previous_total_pct"]), threshold_crossed=_f(r["threshold_crossed"]),
                         direction=r["direction"], threshold_date=iso(r["threshold_date"]), published_on=iso(r["published_on"]),
                         regulator=r["regulator"], source=r["source"], source_url=r["source_url"]) for r in rows]


@router.get("/v1/companies/{key}/holders", response_model=Holders)
def holders(key: str, limit: int = Query(25, ge=1, le=50)):
    """Top institutional holders from the latest 13F quarter (long equity positions; puts/calls excluded), plus the
    latest voting-rights notification per major holder for EU issuers (major_holdings)."""
    with connect() as conn:
        cid = _company_id(conn, key)
        majors = major_holdings(conn, cid, limit)
        msources = [_src(HOLDING_SOURCES[k]) for k in dict.fromkeys(m.source for m in majors) if k in HOLDING_SOURCES]
        s = conn.execute("select period_end, holders, value_usd::float8 as value from holdings_13f_summary where company_id = %s order by period_end desc limit 1", (cid,)).fetchone()
        if not s:
            return Holders(period_end=None, holders_total=None, value_total_usd=None, items=[], match_methods={}, source=_src(SEC_13F),
                           note=tl("No 13F positions are mapped to this company (13F covers US-listed securities, incl. ADRs).",
                                   "Diesem Unternehmen sind keine 13F-Positionen zugeordnet (13F umfasst in den USA notierte "
                                   "Wertpapiere, einschließlich ADRs).")
                                + (pick(MAJOR_NOTE) if majors else ""), major_holdings=majors, sources=msources)
        rows = conn.execute(
            """select h.manager_cik, m.name, m.is_curated, sum(h.value_usd)::float8 as value, sum(h.shares)::float8 as shares
               from holdings_13f h join managers_13f m on m.cik = h.manager_cik
               where h.company_id = %s and h.period_end = %s and h.put_call is null
               group by h.manager_cik, m.name, m.is_curated order by value desc limit %s""", (cid, s["period_end"], limit)).fetchall()
        prev = {r["manager_cik"]: r["shares"] for r in conn.execute(
            """select manager_cik, sum(shares)::float8 as shares from holdings_13f where company_id = %s and put_call is null
               and period_end = (select max(period_end) from holdings_13f where company_id = %s and period_end < %s)
               group by manager_cik""", (cid, cid, s["period_end"])).fetchall()}
        methods = {r["match_method"] or "unmapped": r["n"] for r in conn.execute(
            "select match_method, count(*)::int as n from holdings_13f where company_id = %s and period_end = %s group by 1", (cid, s["period_end"])).fetchall()}
        shown = {r["manager_cik"]: _manager_name(conn, r["name"]) for r in rows}
    items = [Holder(manager_cik=r["manager_cik"], manager_name=shown[r["manager_cik"]], is_curated=r["is_curated"], value_usd=r["value"],
                    shares=r["shares"], share_of_13f_value=round(r["value"] / s["value"], 6) if s["value"] else None,
                    change_shares=(r["shares"] - prev[r["manager_cik"]]) if r["manager_cik"] in prev and r["shares"] is not None else None)
             for r in rows]
    return Holders(period_end=s["period_end"].isoformat(), holders_total=s["holders"], value_total_usd=s["value"], items=items,
                   match_methods=methods, source=_src(SEC_13F),
                   note=tl("13F filers report long positions in US-listed securities quarterly, 45 days after quarter end. "
                           "CUSIPs are matched to companies by FIGI or by unique normalised issuer name (see match_methods).",
                           "13F-Melder berichten ihre Long-Positionen in US-notierten Wertpapieren vierteljährlich, 45 Tage nach "
                           "Quartalsende. CUSIPs werden über FIGI oder einen eindeutigen normalisierten Emittentennamen "
                           "Unternehmen zugeordnet (siehe match_methods).")
                        + (pick(MAJOR_NOTE) if majors else ""), major_holdings=majors, sources=[_src(SEC_13F)] + msources)


_FORMS: dict = {}          # {"at": monotonic seconds, "forms": {...}}


def _manager_name(conn, name: str) -> str:
    """A 13F filer name filed in capitals ("CITADEL ADVISORS LLC") in the spelling the other filers use for the same
    words ("Citadel Advisors LLC"): derived from the mixed-case names in managers_13f, no word list (app.funds.names)."""
    from app.funds.names import casing, readable
    if not name:
        return name
    name = re.sub(r"\s*[\\/][A-Z]{2,4}[\\/]?\s*$", "", name) or name     # EDGAR state tag: "BAUPOST GROUP LLC/MA"
    if not name.isupper():
        return name
    if not _FORMS or time.monotonic() - _FORMS["at"] > 3600:
        _FORMS.update(at=time.monotonic(), forms=casing(
            r["name"] for r in conn.execute("select name from managers_13f where name ~ '[a-z]'").fetchall()))
    return readable(name, _FORMS["forms"])


@router.get("/v1/managers", response_model=list[ManagerRef])
def managers(curated: bool = True):
    with connect() as conn:
        rows = conn.execute(
            """select m.cik, m.name, max(h.period_end) as period_end,
                      sum(h.value_usd) filter (where h.period_end = (select max(period_end) from holdings_13f where manager_cik = m.cik))::float8 as total,
                      count(*) filter (where h.period_end = (select max(period_end) from holdings_13f where manager_cik = m.cik))::int as n
               from managers_13f m join holdings_13f h on h.manager_cik = m.cik
               where (%s = false or m.is_curated) group by m.cik, m.name order by total desc nulls last limit 200""", (curated,)).fetchall()
        names = {r["cik"]: _manager_name(conn, r["name"]) for r in rows}
    return [ManagerRef(cik=r["cik"], name=names[r["cik"]], name_as_filed=r["name"], period_end=r["period_end"].isoformat() if r["period_end"] else None,
                       total_value_usd=r["total"], positions=r["n"]) for r in rows]


@router.get("/v1/managers/{cik}", response_model=Manager)
def manager(cik: str, limit: int = Query(200, ge=1, le=20000, description="positions and sold-out lines returned, largest first")):
    cik = cik.zfill(10)
    with connect() as conn:
        m = conn.execute("select cik, name, is_curated from managers_13f where cik = %s", (cik,)).fetchone()
        if not m:
            raise HTTPException(404, tl("Manager not found (only 13F filers holding our companies, or curated managers, are stored)",
                                        "Verwalter nicht gefunden (gespeichert sind nur 13F-Melder mit Positionen in unseren "
                                        "Unternehmen und ausgewählte Verwalter)"))
        periods = [r["period_end"] for r in conn.execute(
            "select distinct period_end from holdings_13f where manager_cik = %s order by period_end desc limit 2", (cik,)).fetchall()]
        cur_p = periods[0] if periods else None
        prev_p = periods[1] if len(periods) > 1 else None

        def load(p):
            if p is None:
                return {}
            return {(r["cusip"], r["put_call"]): r for r in conn.execute(
                """select h.cusip, max(h.issuer_name) as issuer_name, max(h.title_of_class) as title_of_class, h.put_call,
                          sum(h.value_usd)::float8 as value, sum(h.shares)::float8 as shares, max(c.slug) as slug, max(c.name) as cname
                   from holdings_13f h left join companies c on c.id = h.company_id
                   where h.manager_cik = %s and h.period_end = %s group by h.cusip, h.put_call""", (cik, p)).fetchall()}

        cur_rows, prev_rows = load(cur_p), load(prev_p)
        shown = _manager_name(conn, m["name"])
    # options are filed at the value of the shares they cover: listed with a weight, but not part of the portfolio's value
    total = sum(r["value"] for r in cur_rows.values() if not r["put_call"]) or 0.0
    options = sum(r["value"] for r in cur_rows.values() if r["put_call"]) or 0.0

    def pos(r, prev=None, change=None):
        return Position(cusip=r["cusip"], issuer_name=r["issuer_name"], title_of_class=r["title_of_class"], put_call=r["put_call"],
                        value_usd=r["value"], shares=r["shares"], weight=round(r["value"] / total, 6) if total else 0.0,
                        company_slug=r["slug"], company_name=r["cname"], previous_shares=prev, change=change)

    positions = []
    for k, r in sorted(cur_rows.items(), key=lambda kv: -kv[1]["value"]):
        p = prev_rows.get(k)
        change = None
        if prev_p:
            change = "new" if p is None else ("added" if (r["shares"] or 0) > (p["shares"] or 0) else "reduced" if (r["shares"] or 0) < (p["shares"] or 0) else "unchanged")
        positions.append(pos(r, p["shares"] if p else None, change))
    exited = [pos(r, r["shares"], "exited") for k, r in prev_rows.items() if k not in cur_rows]
    return Manager(cik=m["cik"], name=shown, name_as_filed=m["name"], is_curated=m["is_curated"], period_end=cur_p.isoformat() if cur_p else None,
                   previous_period_end=prev_p.isoformat() if prev_p else None, total_value_usd=total, positions=positions[:limit],
                   exited=sorted(exited, key=lambda p: -(p.value_usd or 0))[:limit], positions_total=len(positions), exited_total=len(exited),
                   options_value_usd=options, source=_src(SEC_13F))


INSIDER_NOTE = ("US issuers: SEC Forms 3/4/5 (code: SEC transaction code). EU issuers (regulator MAR): managers' transactions "
                "under MAR Art. 19 from the issuers' own websites and the Dutch AFM register; they are due once a person's "
                "transactions reach EUR 20,000 in a calendar year (EUR 50,000 where the regulator raised it, e.g. Germany). "
                "For EU rows code is mapped from the published nature of the transaction (P purchase, S sale, A grant, "
                "M exercise, G gift, W inheritance, J other), code_label and nature show it as published, value is the "
                "published aggregated volume, and filing_url links to the notice.",
                "US-Emittenten: SEC-Formulare 3/4/5 (Code: SEC-Transaktionscode). EU-Emittenten (Regulierung MAR): "
                "Eigengeschäfte von Führungskräften nach MAR Art. 19 von den Websites der Emittenten und aus dem "
                "niederländischen AFM-Register; meldepflichtig, sobald die Geschäfte einer Person in einem Kalenderjahr "
                "20.000 EUR erreichen (50.000 EUR, wo die Aufsicht die Schwelle angehoben hat, z. B. in Deutschland). "
                "Bei EU-Zeilen wird der Code aus der veröffentlichten Art des Geschäfts abgeleitet (P Kauf, S Verkauf, "
                "A Zuteilung, M Ausübung, G Schenkung, W Erbschaft, J Sonstiges); Code-Bezeichnung und Art zeigen sie wie "
                "veröffentlicht, der Wert ist das veröffentlichte aggregierte Volumen, und der Link führt zur Mitteilung.")


def insider_item(r: dict) -> InsiderTx:
    """One insider_transactions row; SEC rows link to EDGAR by CIK, EU rows to the notice they were read from."""
    eu = (r.get("regulator") or "SEC") != "SEC"
    num = lambda x: float(x) if x is not None else None  # noqa: E731
    if eu:
        acc = r["accession"] or r["source_row"]
        url = r.get("source_url") or INSIDER_SOURCES.get(r.get("source"), {}).get("url") or ""
        value = num(r.get("volume"))
        label = r.get("nature") or pick(CODES.get(r["transaction_code"] or ""))
    else:
        acc = r["accession"]
        cik_int = str(int(r["issuer_cik"]))
        url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc.replace('-', '')}/{acc}-index.htm"
        value = None
        label = pick(CODES.get(r["transaction_code"] or ""))
    if value is None and r["shares"] is not None and r["price"] is not None:
        value = float(r["shares"] * r["price"])
    return InsiderTx(
        person_name=r["person_name"], relationship=r["relationship"], form=r["form"],
        filed_on=r["filed_on"].isoformat() if r["filed_on"] else None,
        transaction_date=r["transaction_date"].isoformat() if r["transaction_date"] else None,
        transaction_code=r["transaction_code"], code_label=label, security_title=r["security_title"],
        shares=num(r["shares"]), price=num(r["price"]), value=value, acquired_disposed=r["acquired_disposed"],
        shares_after=num(r.get("shares_after")), is_derivative=r["is_derivative"], accession=acc, filing_url=url,
        regulator=r.get("regulator") or "SEC", source=r.get("source") or "sec_form345", isin=r.get("isin"),
        currency=r.get("currency"), venue=r.get("venue"), nature=r.get("nature"))


@router.get("/v1/companies/{key}/insiders", response_model=Insiders)
def insiders(key: str, limit: int = Query(100, ge=1, le=500), code: str | None = None, include_derivative: bool = False,
             regulator: str | None = Query(None, pattern="^(SEC|MAR)$")):
    with connect() as conn:
        cid = _company_id(conn, key)
        where = (" where company_id = %(cid)s" + ("" if include_derivative else " and not is_derivative")
                 + (" and transaction_code = %(code)s" if code else "") + (" and regulator = %(reg)s" if regulator else ""))
        args = {"cid": cid, "code": code, "reg": regulator, "limit": limit}
        total = conn.execute("select count(*)::int as n from insider_transactions" + where, args).fetchone()["n"]
        rows = conn.execute(
            "select * from insider_transactions" + where + " order by transaction_date desc nulls last, filed_on desc limit %(limit)s",
            args).fetchall()
    items = [insider_item(r) for r in rows]
    present = list(dict.fromkeys(i.source for i in items)) or ["sec_form345"]
    return Insiders(items=items, total=total, source=_src(INSIDER_SOURCES.get(present[0], SEC_345)), note=pick(INSIDER_NOTE),
                    sources=[_src(INSIDER_SOURCES[s]) for s in present if s in INSIDER_SOURCES])


@router.get("/v1/companies/{key}/dividends-history")
def dividends_history(key: str):
    """Dividends per share by fiscal year from XBRL facts, with payout ratio (vs basic EPS) and per-share CAGR."""
    with connect() as conn:
        cid = _company_id(conn, key)
        out = dividend_history(conn, cid)
    if not out["years"]:
        raise HTTPException(404, tl("No dividend per share in this company's XBRL data, standardised figures or price-provider data",
                                    "Keine Dividende je Aktie in den XBRL-Daten, den standardisierten Kennzahlen oder den Daten "
                                    "des Kursanbieters dieses Unternehmens"))
    return out


@router.get("/v1/calendar", response_model=list[CalendarItem])
def calendar(from_: date | None = Query(None, alias="from"), to: date | None = None, country: str | None = None,
             kind: str | None = Query(None, pattern="^(annual|interim|quarterly)$"), company: str | None = None,
             q: str | None = Query(None, max_length=100, description="part of the company name, or its ticker, ISIN or LEI"),
             limit: int = Query(200, ge=1, le=3000)):
    """Estimated reporting dates (from filing cadence and legal deadlines). Estimates, not announcements.

    Without `to`: the next 60 days, or the next 400 days when one company is asked for (`company`, `q`)."""
    q = (q or "").strip() or None
    f = from_ or date.today()
    t = to or f + timedelta(days=400 if company or q else 60)
    with connect() as conn:
        cid = _company_id(conn, company) if company else None
        rows = conn.execute(
            """select r.*, c.slug, c.name, c.country_code from reporting_calendar r join companies c on c.id = r.company_id
               where r.expected_date between %(f)s and %(t)s and (%(cc)s::text is null or c.country_code = upper(%(cc)s))
                 and (%(kind)s::text is null or r.report_kind = %(kind)s) and (%(cid)s::uuid is null or r.company_id = %(cid)s::uuid)
                 and (%(q)s::text is null or strpos(lower(c.name), lower(%(q)s)) > 0 or c.lei = upper(%(q)s)
                      or exists (select 1 from company_identifiers i where i.company_id = c.id and i.scheme in ('ticker', 'isin')
                                 and i.value = upper(%(q)s)))
               order by r.expected_date, c.name limit %(limit)s""",
            {"f": f, "t": t, "cc": country, "kind": kind, "cid": cid, "q": q, "limit": limit}).fetchall()
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return [CalendarItem(company_id=str(r["company_id"]), company_slug=r["slug"], company_name=r["name"], country_code=r["country_code"],
                         report_kind=r["report_kind"], period_end=iso(r["period_end"]), expected_date=iso(r["expected_date"]),
                         window_start=iso(r["window_start"]), window_end=iso(r["window_end"]), legal_deadline=iso(r["legal_deadline"]),
                         method=r["method"], basis=r["basis"]) for r in rows]


@router.get("/v1/calendar/countries", response_model=dict[str, int])
def calendar_countries():
    """Countries with expected reports from today on, and how many."""
    with connect() as conn:
        rows = conn.execute("""select c.country_code as cc, count(*) as n from reporting_calendar r join companies c on c.id = r.company_id
                               where r.expected_date >= current_date and c.country_code is not null group by 1 order by 1""").fetchall()
    return {r["cc"]: r["n"] for r in rows}


@router.get("/v1/macro/series", response_model=list[MacroSeries])
def macro_series(ids: str | None = None, start: date | None = None):
    """Official macro series (ECB, Eurostat, World Bank, BLS, US Treasury). `ids` comma list; empty = all (metadata + data)."""
    want = [x.strip() for x in ids.split(",")] if ids else None
    with connect() as conn:
        meta = conn.execute("select * from macro_series where (%s::text[] is null or id = any(%s::text[])) order by id", (want, want)).fetchall()
        out = []
        for m in meta:
            obs = conn.execute(
                "select period, value from macro_observations where series_id = %s and (%s::date is null or period >= %s) order by period",
                (m["id"], start, start)).fetchall()
            out.append(MacroSeries(id=m["id"], label=m["label"], unit=m["unit"], frequency=m["frequency"], source=m["source"],
                                   source_url=m["source_url"], licence=m["licence"], observations=[(o["period"].isoformat(), o["value"]) for o in obs]))
    return out
