"""What goes into a digest: rows of the source tables that are new since the last digest, for the companies (and saved
searches) a subscription follows. Fixed rules, no AI; each event carries the keys that mark it as sent (dedupe).

collect() returns a Digest; app.digest.render turns it into e-mail, Slack, Discord or Telegram text.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable

log = logging.getLogger("opencompanyfacts.digest")

# display order; the weight orders sections when the size limit has to leave items out
SECTIONS: dict[str, tuple[str, str, float]] = {
    "restatements": ("Restatements and amended reports", "Restatements und geänderte Berichte", 1.0),
    "guidance": ("Guidance changes", "Prognoseänderungen", 0.95),
    "filings": ("New filings and reports", "Neue Veröffentlichungen und Berichte", 0.9),
    "insiders": ("Insider transactions", "Eigengeschäfte von Führungskräften", 0.8),
    "holdings": ("Changes in holdings", "Veränderungen bei Beteiligungen", 0.75),
    "consensus": ("Consensus revisions", "Revisionen des Analystenkonsenses", 0.7),
    "price_moves": ("Price moves without news", "Kursbewegungen ohne Nachricht", 0.65),
    "stories": ("Important news stories", "Wichtige Nachrichten", 0.6),
    "regulation": ("Regulation that applies", "Zutreffende Regulierung", 0.5),
    "searches": ("Saved searches", "Gespeicherte Suchen", 0.55),
}
MAX_COMPANIES = 600          # per subscription (an index such as the S&P 500 fits)
PER_COMPANY = 5              # lines per company and section
PER_SECTION = 40             # events per section before the size limit
REG_MIN_SCORE = 1.0
NEWS_INSIDER_CODES = ("P", "S")  # open-market purchases and sales; awards, exercises and tax withholding are left out
TYPE_DE = {"AR": "Jahresbericht", "IR": "Zwischenbericht", "ER": "Ergebnisveröffentlichung", "CR": "Aktuelle Mitteilung",
           "MAJ": "Beteiligungsmeldung", "DIRS": "Eigengeschäfte von Führungskräften", "REM": "Vergütungsbericht",
           "CGS": "Erklärung zur Unternehmensführung", "SR": "Nachhaltigkeitsbericht", "IP": "Investorenpräsentation",
           "AGM-INV": "Einladung zur Hauptversammlung", "AGM-RES": "Abstimmungsergebnisse der Hauptversammlung"}
TYPE_RANK = {"AR": 90, "ER": 88, "IR": 80, "SR": 60, "REM": 50, "AGM-INV": 55, "AGM-RES": 55, "CGS": 45, "IP": 50, "CR": 40}
AMENDED_FORMS = ("10-K/A", "10-Q/A", "20-F/A", "40-F/A", "10-KT/A")
CORE_FIRST = ("revenue", "net_income", "operating_income", "ebit", "total_assets", "total_equity", "operating_cash_flow", "eps_diluted")


@dataclass
class Event:
    section: str
    keys: list[str]
    headline: str
    lines: list[str] = field(default_factory=list)
    url: str | None = None
    company_id: str | None = None
    company: str | None = None
    rank: float = 50.0
    at: datetime | None = None
    any_key: bool = False   # sent when any of its keys was sent (a merged story under a former id), not only all


@dataclass
class Digest:
    lang: str
    since: datetime
    until: datetime
    companies: dict[str, dict]
    events: list[Event]
    notes: list[str] = field(default_factory=list)
    baseline_keys: list[str] = field(default_factory=list)  # seen, not shown (first digest of undated sources)

    def by_section(self) -> list[tuple[str, list[Event]]]:
        out = []
        for s in SECTIONS:
            evs = [e for e in self.events if e.section == s]
            if evs:
                out.append((s, evs))
        return out

    @property
    def empty(self) -> bool:
        return not self.events


def L(lang: str, en: str, de: str) -> str:
    return de if lang == "de" else en


def num(v: float | int | None, lang: str, digits: int = 0) -> str:
    if v is None:
        return "–"
    s = f"{float(v):,.{digits}f}"
    return s.translate(str.maketrans(",.", ".,")) if lang == "de" else s


def amount(v: float | None, lang: str, currency: str | None = None) -> str:
    """12.3 bn / 12,3 Mrd. with the currency."""
    if v is None:
        return "–"
    a = abs(float(v))
    units = ((1e12, "tn", "Bio."), (1e9, "bn", "Mrd."), (1e6, "m", "Mio."), (1e3, "k", "Tsd."))
    for size, en, de in units:
        if a >= size:
            s = f"{num(float(v) / size, lang, 1)} {L(lang, en, de)}"
            break
    else:
        s = num(v, lang, 2 if a < 100 else 0)
    return f"{s} {currency}".strip() if currency else s


def pct(v: float | None, lang: str, digits: int = 1, sign: bool = True) -> str:
    if v is None:
        return "–"
    s = f"{v * 100:+.{digits}f}" if sign else f"{v * 100:.{digits}f}"
    s = s.replace("-", "−")
    return (s.replace(".", ",") if lang == "de" else s) + " %"


def _iso(d) -> str:
    return d.isoformat()[:10] if d else ""


# ───────────────────────── what a subscription follows ─────────────────────────

def _internal(app):
    """The app with every request marked as internal (scope state, which no HTTP client can set): the gateway does not
    rate-limit or meter it as an anonymous visitor (app.core.middleware)."""
    async def asgi(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["ocf_internal"] = "digest"
        await app(scope, receive, send)
    return asgi


class Resolver:
    """Re-runs saved searches through the API in this process (the same answer the user saw when saving), so a saved
    screener or filing filter means today what it meant then. The calls are internal: no rate limit of anonymous
    visitors, no metering (a digest with many saved searches must not run into 429). Loaded on first use (imports the app)."""

    def __init__(self) -> None:
        self._client = None

    def _get(self, path: str) -> Any:
        if self._client is None:
            from fastapi.testclient import TestClient

            from app.main import app

            self._client = TestClient(_internal(app), raise_server_exceptions=False)
        r = self._client.get(path, headers={"accept-language": "en"})
        if r.status_code != 200:
            raise RuntimeError(f"{path.split('?')[0]} answered {r.status_code}")
        return r.json()

    def companies(self, kind: str, params: dict) -> list[str]:
        from urllib.parse import urlencode

        p = {k: v for k, v in params.items() if k not in ("limit", "offset", "cursor")}
        p["limit"] = 200 if kind == "companies" else 500
        data = self._get(("/v1/companies?" if kind == "companies" else "/v1/screener?") + urlencode(p, doseq=True))
        rows = data.get("items", data.get("rows", [])) if isinstance(data, dict) else data
        return [str(r.get("company_id") or r.get("id")) for r in rows if isinstance(r, dict) and (r.get("company_id") or r.get("id"))]

    def filings(self, kind: str, params: dict, since: datetime) -> list[str]:
        from urllib.parse import urlencode

        if kind == "filings":
            p = {k: v for k, v in params.items() if k not in ("limit", "offset", "cursor", "from", "to")}
            p.update({"from": _iso(since - timedelta(days=3)), "limit": 100})
            data = self._get("/v1/filings?" + urlencode(p, doseq=True))
            return [str(r["id"]) for r in (data.get("items") or [])]
        p = {k: v for k, v in params.items() if k not in ("k", "limit")}
        p["k"] = 50
        data = self._get("/v1/search?" + urlencode(p, doseq=True))
        hits = data if isinstance(data, list) else data.get("items", data.get("hits", []))
        return list(dict.fromkeys(str(h["filing_id"]) for h in hits if isinstance(h, dict) and h.get("filing_id")))


def resolve(conn, sub: dict, items: list[dict], since: datetime, resolver: Resolver | None, notes: list[str]
            ) -> tuple[dict[str, dict], list[tuple[dict, list[str]]]]:
    """Followed companies {id: {name, slug}} and saved filing searches [(saved search, filing ids)]."""
    lang = sub["lang"]
    ids: list[str] = []
    searches: list[tuple[dict, list[str]]] = []
    for it in items:
        if it["kind"] == "company":
            ids.append(it["ref"])
        elif it["kind"] == "index":
            ids += [r["company_id"] for r in conn.execute(
                "select company_id::text from index_members where index_code = %s", (it["ref"],)).fetchall()]
        elif it["kind"] == "saved_search":
            s = conn.execute("select id::text, name, query from saved_searches where id::text = %s and user_id = %s",
                             (it["ref"], sub.get("user_id"))).fetchone() if sub.get("user_id") else None
            if not s:
                notes.append(L(lang, f"Saved search {it.get('label') or it['ref']} no longer exists.",
                                     f"Die gespeicherte Suche {it.get('label') or it['ref']} gibt es nicht mehr."))
                continue
            q = s["query"] if isinstance(s["query"], dict) else json.loads(s["query"])
            kind, params = q.get("kind", "passages"), q.get("params") or {}
            try:
                resolver = resolver or Resolver()
                if kind in ("companies", "screener"):
                    ids += resolver.companies(kind, params)
                else:
                    searches.append((s, resolver.filings(kind, params, since)))
            except Exception as e:  # noqa: BLE001 - one broken saved search must not stop the digest
                log.warning("saved search %s: %s", s["id"], e)
                notes.append(L(lang, f"Saved search “{s['name']}” could not be run ({e}).",
                                     f"Die gespeicherte Suche „{s['name']}“ ließ sich nicht ausführen ({e})."))
    ids = list(dict.fromkeys(ids))
    if len(ids) > MAX_COMPANIES:
        notes.append(L(lang, f"Following {len(ids)} companies; this digest covers the first {MAX_COMPANIES}.",
                             f"{len(ids)} Unternehmen gefolgt; dieser Digest deckt die ersten {MAX_COMPANIES} ab."))
        ids = ids[:MAX_COMPANIES]
    rows = conn.execute(
        """select c.id::text, coalesce(m.id, c.id)::text as current_id, coalesce(m.name, c.name) as name,
                  coalesce(m.slug, c.slug) as slug
           from companies c left join companies m on m.id = c.merged_into_id where c.id = any(%s::uuid[])""",
        (ids,)).fetchall() if ids else []
    companies = {r["current_id"]: {"name": r["name"], "slug": r["slug"]} for r in rows}
    return companies, searches


# ───────────────────────── sections ─────────────────────────

def _filing_event(r: dict, lang: str, web: str, section: str | None = None) -> Event:
    code = r.get("type_code")
    tname = (TYPE_DE.get(code) if lang == "de" else None) or r.get("type_name") or r.get("source_form") or L(lang, "Filing", "Veröffentlichung")
    period = f" · {r['fiscal_period'] or ''} {r['fiscal_year']}".rstrip() if r.get("fiscal_year") else ""
    return Event(section=section or "filings", keys=[f"filing:{r['id']}"], headline=f"{tname}{period}: {r['title']}",
                 url=f"{web}/filings/{r['id']}", company_id=r["company_id"], rank=TYPE_RANK.get(code or "", 45), at=r["released_at"],
                 lines=[L(lang, f"released {_iso(r['released_at'])}", f"veröffentlicht am {_iso(r['released_at'])}")
                        + (f" · {r['source_form']}" if r.get("source_form") and r["source_form"] != code else "")])


FILING_SQL = """select f.id::text, f.company_id::text, f.title, f.released_at, f.source_form, f.fiscal_year, f.fiscal_period,
                       f.amends_filing_id is not null as amended, t.code as type_code, t.name as type_name
                from filings f left join filing_types t on t.id = f.filing_type_id
                where {where} and f.created_at > %(since)s and f.created_at <= %(until)s
                  and f.released_at > %(since)s - interval '3 days' and f.withdrawn_at is null and f.status <> 'failed'
                order by f.released_at desc limit 3000"""


def filings(conn, ids, since, until, lang, web) -> list[Event]:
    out = []
    for r in conn.execute(FILING_SQL.format(where="f.company_id = any(%(ids)s::uuid[])"),
                          {"ids": ids, "since": since, "until": until}).fetchall():
        form = (r["source_form"] or "").upper()
        if r["type_code"] == "MAJ":
            out.append(_filing_event(r, lang, web, "holdings"))
        elif r["type_code"] == "DIRS":
            out.append(_filing_event(r, lang, web, "insiders"))
        elif form in AMENDED_FORMS or (r["amended"] and r["type_code"] in ("AR", "IR", "ER")):
            e = _filing_event(r, lang, web, "restatements")
            e.lines.insert(0, L(lang, "amended report: replaces an earlier filing", "geänderter Bericht: ersetzt eine frühere Veröffentlichung"))
            e.rank = 85
            out.append(e)
        else:
            out.append(_filing_event(r, lang, web))
    return out


RESTATE_SQL = """
select n.company_id::text, n.source_filing_id::text as filing_id, n.line_item_code, n.fiscal_year, n.fiscal_period, n.currency,
       n.value::float8 as new_value, o.value::float8 as old_value, n.is_restated, d.name as item_name, coalesce(d.is_core, false) as is_core,
       nf.title as filing_title, nf.released_at
from financial_values n
join filings nf on nf.id = n.source_filing_id
left join lateral (
    select o.value, o.currency, of.released_at
    from financial_values o join filings of on of.id = o.source_filing_id
    where o.company_id = n.company_id and o.line_item_code = n.line_item_code and o.fiscal_year = n.fiscal_year
      and o.fiscal_period = n.fiscal_period and o.consolidation = n.consolidation and o.known_to is not null
      and o.known_from < n.known_from and o.source_filing_id <> n.source_filing_id
    order by o.known_to desc limit 1) o on true
left join line_item_definitions d on d.code = n.line_item_code
where n.company_id = any(%(ids)s::uuid[]) and n.known_from > %(since)s and n.known_from <= %(until)s and n.known_to is null
  and (n.is_restated
       or (o.value is not null and o.value <> 0 and o.currency = n.currency and o.released_at < nf.released_at
           and abs(n.value - o.value) / abs(o.value) >= 0.005))
limit 5000"""


def restatements(conn, ids, since, until, lang, web) -> list[Event]:
    """A later report that changes figures an earlier report gave for the same period (point-in-time history: the
    replaced value came from another, earlier filing). Re-reading the same filing (a new mapping) is no restatement."""
    groups: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in conn.execute(RESTATE_SQL, {"ids": ids, "since": since, "until": until}).fetchall():
        groups[(r["company_id"], r["filing_id"])].append(r)
    out = []
    for (cid, fid), rows in groups.items():
        rows.sort(key=lambda r: (not r["is_core"], r["line_item_code"] not in CORE_FIRST,
                                 -abs((r["new_value"] - r["old_value"]) / r["old_value"]) if r["old_value"] else 0))
        lines = []
        for r in rows[:3]:
            label = (r["item_name"] or r["line_item_code"]).replace("_", " ")
            if r["old_value"]:
                ch = (r["new_value"] - r["old_value"]) / abs(r["old_value"])
                lines.append(f"{label} {r['fiscal_period']} {r['fiscal_year']}: {amount(r['old_value'], lang, r['currency'])} → "
                             f"{amount(r['new_value'], lang, r['currency'])} ({pct(ch, lang)})")
            else:
                lines.append(f"{label} {r['fiscal_period']} {r['fiscal_year']}: {amount(r['new_value'], lang, r['currency'])} "
                             + L(lang, "(marked as restated)", "(als angepasst gekennzeichnet)"))
        if len(rows) > 3:
            lines.append(L(lang, f"and {len(rows) - 3} more figures", f"und {len(rows) - 3} weitere Werte"))
        out.append(Event("restatements", [f"restate:{cid}:{fid}"],
                         L(lang, f"{rows[0]['filing_title']} changes {len(rows)} earlier figure{'s' if len(rows) > 1 else ''}",
                              f"{rows[0]['filing_title']} ändert {len(rows)} frühere{'n Wert' if len(rows) == 1 else ' Werte'}"),
                         lines, f"{web}/filings/{fid}", cid, rank=80 + min(len(rows), 10), at=rows[0]["released_at"]))
    return out


def insiders(conn, ids, since, until, lang, web, slugs, sent: frozenset[str] = frozenset()) -> list[Event]:
    rows = conn.execute(
        """select i.id::text, i.company_id::text, i.person_name, i.relationship, i.transaction_date, i.filed_on,
                  i.transaction_code, i.shares::float8 as shares, i.price::float8 as price, i.currency, i.acquired_disposed,
                  i.volume::float8 as volume, i.source_url
           from insider_transactions i
           where i.company_id = any(%(ids)s::uuid[]) and not i.is_derivative
             and i.filed_on >= (%(since)s at time zone 'UTC')::date - 7 and i.filed_on <= (%(until)s at time zone 'UTC')::date
             and coalesce(i.transaction_code, 'P') = any(%(codes)s)
           order by coalesce(i.volume, i.shares * i.price) desc nulls last limit 1000""",
        {"ids": ids, "since": since, "until": until, "codes": list(NEWS_INSIDER_CODES)}).fetchall()
    per: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if f"insider:{r['id']}" not in sent:  # a transaction sent before is not listed again
            per[r["company_id"]].append(r)
    out = []
    for cid, rs in per.items():
        lines, total = [], 0.0
        for r in rs[:PER_COMPANY]:
            buy = r["transaction_code"] == "P" or (r["transaction_code"] is None and r["acquired_disposed"] == "A")
            value = r["volume"] or ((r["shares"] or 0) * (r["price"] or 0)) or None
            total += value or 0
            what = L(lang, "bought" if buy else "sold", "kaufte" if buy else "verkaufte")
            shares = f" {num(r['shares'], lang)} " + L(lang, "shares", "Aktien") if r["shares"] else ""
            price = f" {L(lang, 'at', 'zu')} {num(r['price'], lang, 2)} {r['currency'] or ''}".rstrip() if r["price"] else ""
            val = f" ({amount(value, lang, r['currency'])})" if value else ""
            rel = f" ({r['relationship']})" if r["relationship"] else ""
            lines.append(f"{r['person_name']}{rel} {what}{shares}{price}{val}, {_iso(r['transaction_date'] or r['filed_on'])}")
        if len(rs) > PER_COMPANY:
            lines.append(L(lang, f"and {len(rs) - PER_COMPANY} more transactions", f"und {len(rs) - PER_COMPANY} weitere Geschäfte"))
        out.append(Event("insiders", [f"insider:{r['id']}" for r in rs],
                         L(lang, f"{len(rs)} insider transaction{'s' if len(rs) > 1 else ''}",
                              f"{len(rs)} Eigengeschäft{'e' if len(rs) > 1 else ''} von Führungskräften"),
                         lines, f"{web}/companies/{slugs.get(cid, cid)}/ownership", cid, rank=60 + min(total / 1e6, 30),
                         at=rs[0]["filed_on"]))
    return out


def holdings(conn, ids, since, until, lang, web, slugs, first: bool, sent: frozenset[str] = frozenset()) -> tuple[list[Event], list[str]]:
    out, baseline = [], []
    for r in conn.execute(
            """select h.id::text, h.company_id::text, h.holder_name, h.published_on, h.threshold_date,
                      h.total_pct::float8 as total_pct, h.previous_total_pct::float8 as prev_pct, h.voting_rights_pct::float8 as vr_pct,
                      h.threshold_crossed::float8 as threshold, h.direction, h.is_correction, h.source_url
               from major_holdings h
               where h.company_id = any(%(ids)s::uuid[]) and h.retrieved_at > %(since)s and h.retrieved_at <= %(until)s
                 and (h.published_on is null or h.published_on >= (%(since)s at time zone 'UTC')::date - 14)
               order by h.published_on desc nulls last limit 500""", {"ids": ids, "since": since, "until": until}).fetchall():
        now_pct = r["total_pct"] if r["total_pct"] is not None else r["vr_pct"]
        change = (f"{pct((r['prev_pct'] or 0) / 100, lang, 2, sign=False)} → " if r["prev_pct"] is not None else "") + pct((now_pct or 0) / 100, lang, 2, sign=False)
        thr = L(lang, f", threshold {num(r['threshold'], lang)} %", f", Schwelle {num(r['threshold'], lang)} %") if r["threshold"] else ""
        corr = L(lang, " (correction)", " (Korrektur)") if r["is_correction"] else ""
        out.append(Event("holdings", [f"major:{r['id']}"],
                         L(lang, f"Voting rights: {r['holder_name']}", f"Stimmrechte: {r['holder_name']}"),
                         [f"{change}{thr}{corr}, {_iso(r['published_on'] or r['threshold_date'])}"],
                         r["source_url"] or f"{web}/companies/{slugs.get(r['company_id'], r['company_id'])}/ownership",
                         r["company_id"], rank=55 + (10 if r["threshold"] and r["threshold"] >= 5 else 0), at=r["published_on"]))
    # 13F: a new quarter in the summary (no load time: undated, so the first digest only marks what is there)
    for r in conn.execute(
            """select s.company_id::text, s.period_end, s.holders, s.value_usd::float8 as value_usd,
                      p.holders as prev_holders, p.value_usd::float8 as prev_value
               from holdings_13f_summary s
               left join lateral (select holders, value_usd from holdings_13f_summary p
                                  where p.company_id = s.company_id and p.period_end < s.period_end
                                  order by p.period_end desc limit 1) p on true
               where s.company_id = any(%(ids)s::uuid[]) and s.period_end >= current_date - 200
                 and s.period_end = (select max(period_end) from holdings_13f_summary x where x.company_id = s.company_id)""",
            {"ids": ids}).fetchall():
        key = f"13f:{r['company_id']}:{r['period_end']}"
        if first:
            baseline.append(key)
            continue
        delta_h = f" ({'+' if r['holders'] >= (r['prev_holders'] or 0) else '−'}{abs(r['holders'] - (r['prev_holders'] or 0))})" if r["prev_holders"] else ""
        delta_v = f" ({pct(r['value_usd'] / r['prev_value'] - 1, lang)})" if r["prev_value"] else ""
        out.append(Event("holdings", [key], L(lang, f"13F holders, quarter ending {_iso(r['period_end'])}",
                                              f"13F-Halter, Quartal bis {_iso(r['period_end'])}"),
                         [L(lang, f"{num(r['holders'], lang)} institutions{delta_h}, value {amount(r['value_usd'], lang, 'USD')}{delta_v}",
                                  f"{num(r['holders'], lang)} Institutionen{delta_h}, Wert {amount(r['value_usd'], lang, 'USD')}{delta_v}")],
                         f"{web}/companies/{slugs.get(r['company_id'], r['company_id'])}/ownership", r["company_id"], rank=50))
    # N-PORT: fund reports loaded in the window that hold a followed company
    for r in conn.execute(
            """select h.company_id::text, array_agg(f.id::text) as fund_ids, array_agg(coalesce(h.value_usd, 0)) as values,
                      max(f.report_date) as report_date
               from funds f join fund_holdings h on h.fund_id = f.id
               where f.created_at > %(since)s and f.created_at <= %(until)s and h.company_id = any(%(ids)s::uuid[])
               group by h.company_id""", {"ids": ids, "since": since, "until": until}).fetchall():
        fresh = [(f"nport:{r['company_id']}:{fid}", v) for fid, v in zip(r["fund_ids"], r["values"], strict=True)
                 if f"nport:{r['company_id']}:{fid}" not in sent]
        if not fresh:
            continue
        n, value = len(fresh), sum(v for _, v in fresh)
        out.append(Event("holdings", [k for k, _ in fresh],
                         L(lang, f"{n} new N-PORT fund report{'s' if n > 1 else ''} hold the share",
                              f"{n} neue N-PORT-Fondsbericht{'e' if n > 1 else ''} halten die Aktie"),
                         [L(lang, f"value {amount(value, lang, 'USD')}, report date up to {_iso(r['report_date'])}",
                                  f"Wert {amount(value, lang, 'USD')}, Stichtag bis {_iso(r['report_date'])}")],
                         f"{web}/companies/{slugs.get(r['company_id'], r['company_id'])}/ownership", r["company_id"], rank=40))
    return out, baseline


def _mid(low, high):
    vals = [float(v) for v in (low, high) if v is not None]
    return sum(vals) / len(vals) if vals else None


def guidance(conn, ids, since, until, lang, web, slugs, sent: frozenset[str] = frozenset()) -> list[Event]:
    rows = conn.execute(
        """select g.id::text, g.company_id::text, g.metric, g.fiscal_year, g.fiscal_period, g.kind, g.low::float8 as low,
                  g.high::float8 as high, g.unit, g.currency, g.direction, g.sentence, g.confidence::float8 as confidence,
                  coalesce(g.published_at, g.created_at) as at, g.filing_id::text,
                  p.low as prev_low, p.high as prev_high
           from guidance_statements g
           left join lateral (
               select p.low::float8 as low, p.high::float8 as high from guidance_statements p
               where p.company_id = g.company_id and p.metric = g.metric and p.fiscal_year is not distinct from g.fiscal_year
                 and p.fiscal_period = g.fiscal_period and p.scope = g.scope and p.kind in ('range', 'point')
                 and p.filing_id <> g.filing_id and coalesce(p.published_at, p.created_at) < coalesce(g.published_at, g.created_at)
               order by coalesce(p.published_at, p.created_at) desc limit 1) p on g.kind in ('range', 'point')
           where g.company_id = any(%(ids)s::uuid[]) and g.created_at > %(since)s and g.created_at <= %(until)s
             and g.confidence >= 0.6 and coalesce(g.published_at, g.created_at) > %(since)s - interval '30 days'
           order by g.confidence desc limit 1000""", {"ids": ids, "since": since, "until": until}).fetchall()
    per: dict[str, list[tuple[float, str, dict]]] = defaultdict(list)
    for r in rows:
        if f"guidance:{r['id']}" in sent:
            continue
        metric = r["metric"].replace("_", " ")
        fy = f" {r['fiscal_period'] if r['fiscal_period'] != 'FY' else ''}{r['fiscal_year'] or ''}".rstrip()
        unit = r["currency"] or ("%" if r["unit"] in ("percent", "%", "pct") else (r["unit"] or ""))

        def val(lo, hi, u=unit):
            if lo is not None and hi is not None and lo != hi:
                return f"{num(lo, lang, 2).rstrip('0').rstrip('.,')}–{num(hi, lang, 2).rstrip('0').rstrip('.,')} {u}".strip()
            v = lo if lo is not None else hi
            return f"{num(v, lang, 2).rstrip('0').rstrip('.,')} {u}".strip() if v is not None else "–"

        if r["kind"] in ("range", "point"):
            new_mid, old_mid = _mid(r["low"], r["high"]), _mid(r["prev_low"], r["prev_high"])
            if old_mid is not None and new_mid is not None and old_mid != 0 and abs(new_mid - old_mid) / abs(old_mid) >= 0.005:
                up = new_mid > old_mid
                word = L(lang, "raised" if up else "lowered", "angehoben" if up else "gesenkt")
                per[r["company_id"]].append((90, f"{metric}{fy} {word}: {val(r['prev_low'], r['prev_high'])} → {val(r['low'], r['high'])}", r))
            elif old_mid is not None:
                per[r["company_id"]].append((35, f"{metric}{fy} {L(lang, 'confirmed', 'bestätigt')}: {val(r['low'], r['high'])}", r))
            else:
                per[r["company_id"]].append((60, f"{metric}{fy} {L(lang, 'new outlook', 'neue Prognose')}: {val(r['low'], r['high'])}", r))
        elif r["direction"]:
            d = {"up": L(lang, "expected to rise", "soll steigen"), "down": L(lang, "expected to fall", "soll sinken"),
                 "stable": L(lang, "expected to stay stable", "soll stabil bleiben")}.get(r["direction"], r["direction"])
            per[r["company_id"]].append((50, f"{metric}{fy} {d}", r))
    out = []
    for cid, xs in per.items():
        xs.sort(key=lambda x: -x[0])
        seen, lines = set(), []
        for _, line, _r in xs:
            if line not in seen and len(lines) < PER_COMPANY:
                seen.add(line)
                lines.append(line)
        top = xs[0][0]
        head = (L(lang, "Guidance changed", "Prognose geändert") if top >= 90 else
                L(lang, "New guidance", "Neue Prognose") if top >= 50 else L(lang, "Guidance confirmed", "Prognose bestätigt"))
        out.append(Event("guidance", [f"guidance:{x[2]['id']}" for x in xs], head, lines,
                         f"{web}/filings/{xs[0][2]['filing_id']}", cid, rank=top, at=xs[0][2]["at"]))
    return out


def consensus(conn, ids, since, until, lang, web, slugs) -> list[Event]:
    out = []
    for s in conn.execute(
            """select s.id::text, s.company_id::text, s.as_of, s.retrieved_at, s.n_analysts, coalesce(s.page_url, s.source_url) as url,
                      (select p.id::text from consensus_snapshots p where p.company_id = s.company_id and p.retrieved_at < s.retrieved_at
                        and p.sha256 is distinct from s.sha256 order by p.retrieved_at desc limit 1) as prev_id
               from consensus_snapshots s
               where s.company_id = any(%(ids)s::uuid[]) and s.retrieved_at > %(since)s and s.retrieved_at <= %(until)s""",
            {"ids": ids, "since": since, "until": until}).fetchall():
        if not s["prev_id"]:
            continue
        vals = conn.execute(
            """select snapshot_id::text, metric, label, fiscal_year, period, unit, coalesce(mean, median) as v
               from consensus_values where snapshot_id = any(%s::uuid[])""", ([s["id"], s["prev_id"]],)).fetchall()
        old = {(v["metric"], v["fiscal_year"], v["period"]): v for v in vals if v["snapshot_id"] == s["prev_id"]}
        changes = []
        for v in vals:
            if v["snapshot_id"] != s["id"]:
                continue
            o = old.get((v["metric"], v["fiscal_year"], v["period"]))
            if o and o["v"] and v["v"] is not None and abs(v["v"] - o["v"]) / abs(o["v"]) >= 0.01:
                ch = (v["v"] - o["v"]) / abs(o["v"])
                changes.append((abs(ch), f"{v['label']} {v['fiscal_year']}: {num(o['v'], lang, 2)} → {num(v['v'], lang, 2)} {v['unit'] or ''}".rstrip()
                                + f" ({pct(ch, lang)})"))
        if not changes:
            continue
        changes.sort(key=lambda x: -x[0])
        lines = [c[1] for c in changes[:PER_COMPANY]]
        n = f", {s['n_analysts']} " + L(lang, "analysts", "Analysten") if s["n_analysts"] else ""
        out.append(Event("consensus", [f"consensus:{s['id']}"],
                         L(lang, f"Consensus revised ({len(changes)} estimate{'s' if len(changes) > 1 else ''}{n})",
                              f"Konsens revidiert ({len(changes)} Schätzung{'en' if len(changes) > 1 else ''}{n})"),
                         lines, s["url"], s["company_id"], rank=50 + min(changes[0][0] * 200, 40), at=s["retrieved_at"]))
    return out


def _story_aliases(conn, story_ids: list[str]) -> dict[str, list[str]]:
    """Former ids of stories that absorbed others (app.news_cluster keeps them in news_story_aliases)."""
    out: dict[str, list[str]] = {}
    if not story_ids or not conn.execute("select to_regclass('news_story_aliases') is not null as x").fetchone()["x"]:
        return out
    for a in conn.execute("select old_id::text as old, story_id::text as sid from news_story_aliases where story_id = any(%s::uuid[])",
                          (story_ids,)):
        out.setdefault(a["sid"], []).append(a["old"])
    return out


def stories(conn, ids, since, until, lang, web, min_importance: int) -> list[Event]:
    """Important stories first seen in the period. Look-backs and lifestyle pieces are left out (as for the webhook
    news.story.important); a story that absorbed others carries their former ids as keys, so a story that was sent under
    one of them is not sent again. Order: importance, then the stored rank (rank_score, newer first)."""
    from app.webhooks import STORY_EXCLUDED
    out = []
    rows = conn.execute(
            """select s.id::text, s.title, s.first_seen, s.importance, s.credibility, s.publisher_count, s.event_type, s.phase,
                      li.url, li.source_name, array_agg(distinct i.company_id::text) as company_ids
               from news_stories s join news_items i on i.story_id = s.id
               left join news_items li on li.id = s.lead_item_id
               where i.company_id = any(%(ids)s::uuid[]) and s.updated_at > %(since)s and s.first_seen <= %(until)s
                 and s.first_seen > %(since)s - interval '2 days' and coalesce(s.importance, 0) >= %(imp)s
                 and coalesce(s.event_type, '') <> all(%(excluded)s)
               group by s.id, li.url, li.source_name
               order by s.importance desc nulls last, s.rank_score desc nulls last, s.first_seen desc limit 200""",
            {"ids": ids, "since": since, "until": until, "imp": min_importance, "excluded": list(STORY_EXCLUDED)}).fetchall()
    aliases = _story_aliases(conn, [r["id"] for r in rows])
    for r in rows:
        src = r["source_name"] or ""
        more = L(lang, f" and {r['publisher_count'] - 1} more outlets", f" und {r['publisher_count'] - 1} weitere Medien") if r["publisher_count"] > 1 else ""
        out.append(Event("stories", [f"story:{r['id']}", *(f"story:{a}" for a in aliases.get(r["id"], ()))], r["title"],
                         [L(lang, f"{src}{more} · importance {r['importance']}/100", f"{src}{more} · Bedeutung {r['importance']}/100").lstrip(" ·")],
                         r["url"], r["company_ids"][0], rank=float(r["importance"] or 0), at=r["first_seen"], any_key=True))
    return out


def price_moves(conn, ids, since, until, lang, web, slugs) -> list[Event]:
    """Abnormal moves without news (app.price_moves kind silent_divergence) that still have none when the digest is
    built. Moves around a company's own report (kind earnings_move: the report is the news) and moves with a headline
    (explained) are never listed here; a move whose first headline came later (later_news_id) is left out too."""
    out = []
    for r in conn.execute(
            """select e.id, e.company_id::text, e.date, e.ret, e.excess_ret, e.benchmark_code, e.benchmark_ret, e.threshold
               from price_move_events e
               where e.company_id = any(%(ids)s::uuid[]) and e.kind = 'silent_divergence'
                 and e.detected_at > %(since)s and e.detected_at <= %(until)s and e.later_news_id is null
               order by abs(coalesce(e.excess_ret, e.ret)) desc nulls last limit 300""",
            {"ids": ids, "since": since, "until": until}).fetchall():
        bench = f"{r['benchmark_code']} {pct(r['benchmark_ret'], lang)}, " if r["benchmark_code"] and r["benchmark_ret"] is not None else ""
        out.append(Event("price_moves", [f"pricemove:{r['id']}"],
                         L(lang, f"{pct(r['ret'], lang)} on {_iso(r['date'])}, no news found", f"{pct(r['ret'], lang)} am {_iso(r['date'])}, keine Nachricht gefunden"),
                         [L(lang, f"{bench}excess {pct(r['excess_ret'], lang)}, threshold {pct(r['threshold'], lang, sign=False)}",
                                  f"{bench}Überrendite {pct(r['excess_ret'], lang)}, Schwelle {pct(r['threshold'], lang, sign=False)}")],
                         f"{web}/companies/{slugs.get(r['company_id'], r['company_id'])}/market", r["company_id"],
                         rank=50 + min(abs(r["excess_ret"] or r["ret"] or 0) * 300, 40), at=r["date"]))
    return out


_PROFILE_CACHE: dict[str, tuple[datetime, list[dict]]] = {}


def _applicable(conn, cid: str, now: datetime) -> list[dict]:
    from app.regulation.applicability import applicable, profile

    hit = _PROFILE_CACHE.get(cid)
    if hit and now - hit[0] < timedelta(hours=12):
        return hit[1]
    topics = applicable(profile(conn, cid))
    _PROFILE_CACHE[cid] = (now, topics)
    return topics


def regulation(conn, companies, since, until, lang, web) -> list[Event]:
    items = conn.execute(
        """select r.id::text, r.title, r.url, r.published_at, r.jurisdiction, max(t.score) as score,
                  array_agg(distinct t.topic_key) as topics
           from reg_items r join reg_item_topics t on t.item_id = r.id
           where r.fetched_at > %(since)s and r.fetched_at <= %(until)s and r.hidden_reason is null
             and r.published_at > %(since)s - interval '14 days' and t.score >= %(min)s
           group by r.id order by max(t.score) desc, r.published_at desc limit 300""",
        {"since": since, "until": until, "min": REG_MIN_SCORE}).fetchall()
    if not items:
        return []
    applies: dict[str, list[str]] = defaultdict(list)  # topic:jurisdiction -> company ids
    for cid in companies:
        for t in _applicable(conn, cid, until):
            for j in t["jurisdictions"]:
                applies[f"{t['topic']}:{j}"].append(cid)
    out = []
    for r in items:
        hit = list(dict.fromkeys(c for t in r["topics"] for c in applies.get(f"{t}:{r['jurisdiction']}", [])))
        if not hit:
            continue
        names = ", ".join(companies[c]["name"] for c in hit[:5]) + (L(lang, f" and {len(hit) - 5} more", f" und {len(hit) - 5} weitere") if len(hit) > 5 else "")
        out.append(Event("regulation", [f"reg:{r['id']}"], r["title"],
                         [L(lang, f"{r['jurisdiction']} · {', '.join(sorted(r['topics']))} · applies to {names}",
                                  f"{r['jurisdiction']} · {', '.join(sorted(r['topics']))} · betrifft {names}")],
                         r["url"], hit[0] if len(hit) == 1 else None, rank=40 + float(r["score"]) * 5 + min(len(hit), 10),
                         at=r["published_at"]))
    return out


def searches(conn, found: list[tuple[dict, list[str]]], since, until, lang, web) -> list[Event]:
    out = []
    for s, fids in found:
        if not fids:
            continue
        for r in conn.execute(FILING_SQL.format(where="f.id = any(%(fids)s::uuid[])"),
                              {"fids": fids, "since": since, "until": until}).fetchall():
            e = _filing_event(r, lang, web, "searches")
            e.lines.insert(0, L(lang, f"matches your saved search “{s['name']}”", f"passt zu Ihrer gespeicherten Suche „{s['name']}“"))
            out.append(e)
    return out


# ───────────────────────── collect ─────────────────────────

Section = Callable[..., list[Event]]


def collect(conn, sub: dict, items: list[dict], since: datetime, until: datetime, *, web_url: str,
            resolver: Resolver | None = None, record: bool = True) -> Digest:
    """Everything new in (since, until] for this subscription, without the events it was already sent.
    record=False (preview) leaves the dedupe table alone either way: this function never writes."""
    lang = sub.get("lang") or "en"
    want = set(sub.get("sections") or SECTIONS)
    notes: list[str] = []
    companies, found = resolve(conn, sub, items, since, resolver, notes)
    ids = list(companies)
    slugs = {k: v["slug"] for k, v in companies.items()}
    first = sub.get("last_attempt_at") is None  # no run yet: undated sources (13F quarters) only mark what is there
    sent = sent_keys(conn, sub.get("id"))
    events: list[Event] = []
    baseline: list[str] = []
    if "searches" in want and found:
        events += searches(conn, found, since, until, lang, web_url)
    if ids:
        if want & {"filings", "holdings", "insiders", "restatements"}:
            events += [e for e in filings(conn, ids, since, until, lang, web_url) if e.section in want]
        if "restatements" in want:
            events += restatements(conn, ids, since, until, lang, web_url)
        if "guidance" in want:
            events += guidance(conn, ids, since, until, lang, web_url, slugs, sent)
        if "insiders" in want:
            events += insiders(conn, ids, since, until, lang, web_url, slugs, sent)
        if "holdings" in want:
            evs, baseline = holdings(conn, ids, since, until, lang, web_url, slugs, first, sent)
            events += evs
        if "consensus" in want:
            events += consensus(conn, ids, since, until, lang, web_url, slugs)
        if "price_moves" in want:
            events += price_moves(conn, ids, since, until, lang, web_url, slugs)
        if "stories" in want:
            events += stories(conn, ids, since, until, lang, web_url, int(sub.get("min_importance") or 0))
        if "regulation" in want:
            events += regulation(conn, companies, since, until, lang, web_url)
    events = dedupe(sent, events)
    for e in events:
        if e.company_id and e.company_id in companies:
            e.company = companies[e.company_id]["name"]
    # per section: most important first, then newest; at most PER_SECTION
    kept: list[Event] = []
    for s in SECTIONS:
        evs = sorted((e for e in events if e.section == s), key=lambda e: (-e.rank, -(_ts(e.at))))
        if len(evs) > PER_SECTION:
            notes.append(L(lang, f"{SECTIONS[s][0]}: {len(evs) - PER_SECTION} more not listed.",
                                 f"{SECTIONS[s][1]}: {len(evs) - PER_SECTION} weitere nicht aufgeführt."))
            baseline += [k for e in evs[PER_SECTION:] for k in e.keys]
        kept += evs[:PER_SECTION]
    return Digest(lang, since, until, companies, kept, notes, baseline)


def _ts(at) -> float:
    if at is None:
        return 0.0
    if isinstance(at, datetime):
        return at.timestamp()
    return datetime(at.year, at.month, at.day).timestamp()


def sent_keys(conn, subscription_id: str | None) -> frozenset[str]:
    """Keys of every event this subscription was sent (kept 180 days, app.digest.run prunes older ones)."""
    if not subscription_id:
        return frozenset()
    return frozenset(r["event_key"] for r in conn.execute(
        "select event_key from digest_sent_events where subscription_id = %s", (subscription_id,)).fetchall())


def dedupe(sent: frozenset[str], events: list[Event]) -> list[Event]:
    """Drop events whose keys were all sent before, and repeats within this digest (the first section wins)."""
    out, taken = [], set(sent)
    for e in events:
        fresh = [k for k in e.keys if k not in taken]
        if not fresh or (e.any_key and len(fresh) < len(e.keys)):
            continue
        taken.update(e.keys)
        out.append(e)
    return out
