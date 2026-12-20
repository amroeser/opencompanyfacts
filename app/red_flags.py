"""Red flags: signals for further reading, not accusations.

    .venv/bin/python -m app.red_flags [--company SLUG] [--signals N] [--skip-signals]

Every flag says which rule fired, on which data, and links to the source. Rules:

| flag | rule | severity |
| --- | --- | --- |
| beneish_m | Beneish M-score of the latest fiscal year above -1.78 (Beneish 1999) | medium |
| altman_distress | Altman Z (Z' or Z'') in the distress zone in the latest fiscal year; high when also in the year before | medium/high |
| non_reliance_8k | SEC Form 8-K Item 4.02, non-reliance on previously issued financial statements, in the last three years | high |
| auditor_change_8k | SEC Form 8-K Item 4.01, change in the certifying accountant, in the last three years | medium |
| auditor_change | the auditor named in the latest annual report differs from the one in the report before | medium |
| going_concern | the latest annual report says there is substantial doubt or a material uncertainty about going concern | high |
| amended_annual_report | a 10-K/A or 20-F/A in the last two years | low |
| restated_values | three or more XBRL values of the last three fiscal years replaced by a later filing with a change above 5 % | low |
| qc_flags | stored values fail a quality check (balance sheet does not balance, gross profit above revenue, negative where not expected) | low |
| late_annual_report | the latest SEC annual report was filed after the deadline (10-K 90 days, the longest filer category; 20-F 4 months). Not applied to ESEF: repository dates lag behind publication | medium |
| annual_report_overdue | no annual report for more than 12 months plus the legal deadline after the last fiscal year end | medium |
| sanctions_listed | an exact identifier of the company (LEI, ISIN, UK company number) is on an official sanctions or export-control list (app/sanctions) | high |
| sanctions_subsidiary | the LEI of a subsidiary (GLEIF) is on such a list | high |
| sanctions_partner | an exact identifier of a disclosed supplier or customer is on such a list | medium |

Sanctions flags come only from identifier matches; name matches stay unchecked hints on /v1/companies/{key}/sanctions-screening.

Text signals (auditor named in the report, going-concern wording) are read once per annual-report text and kept in
`filing_signals`.
"""
from __future__ import annotations

import re
import sys
from datetime import date, timedelta

from psycopg.types.json import Jsonb

from app.db import connect
from app.i18n import lang

NOTE = ("Signals for further reading, not accusations. Each flag names its rule and its source; read the filing before drawing conclusions.",
        "Hinweise zum Weiterlesen, keine Vorwürfe. Jeder Hinweis nennt seine Regel und seine Quelle; vor Schlussfolgerungen das "
        "Dokument lesen.")       # (English, German): app.i18n.pick

# ───────────────────────── text signals ─────────────────────────

FIRMS = [  # canonical name, pattern
    ("EY", r"ernst\s*&\s*young|\bEY\s+(?:GmbH|LLP|AG|S\.A\.|Accountants|Wirtschaftsprüfungsgesellschaft)"),
    ("PwC", r"pricewaterhousecoopers|\bPwC\b"),
    ("KPMG", r"\bKPMG\b"),
    ("Deloitte", r"\bDeloitte\b"),
    ("BDO", r"\bBDO\b"),
    ("Forvis Mazars", r"\bmazars\b"),
    ("Grant Thornton", r"grant\s+thornton"),
    ("Baker Tilly", r"baker\s+tilly"),
    ("RSM", r"\bRSM\b"),
    ("Ebner Stolz", r"ebner\s+stolz"),
    ("Moss Adams", r"moss\s+adams"),
    ("Crowe", r"\bCrowe\b"),
    ("Marcum", r"\bMarcum\b"),
]
FIRM_RX = [(name, re.compile(rx, re.I)) for name, rx in FIRMS]
SEC_AUDITOR_RX = re.compile(r"Auditor\s+Name:?\s*([A-Z][^\n|]{2,80}?)\s*(?:\||Auditor\s+Location|\n)", re.I)
GC_RX = re.compile(
    r"(substantial doubt (?:about|regarding|as to) (?:the company[’']s|its|our|the group[’']s) ability to continue as a going concern"
    r"|material uncertaint(?:y|ies) (?:related|relating) to going concern"
    r"|material uncertainty (?:that|which) may cast significant doubt"
    r"|wesentliche unsicherheit im zusammenhang mit der fortführung der unternehmenstätigkeit)", re.I)
MODAL = re.compile(r"\b(could|may|might|would|if|whether|unless|könnte|könnten|würde|falls|wenn|ob)\b", re.I)
NEGATED = re.compile(r"\b(no|not|without|keine|kein|nicht)\b", re.I)


def auditor_in(text: str, start: int = 0, end: int | None = None) -> tuple[str | None, str | None]:
    """Auditor named in a report text: the SEC 'Auditor Name' line, else the dominant audit firm in the auditor's
    report part. Returns (canonical firm, quote). Pure function (tested)."""
    m = SEC_AUDITOR_RX.search(text)
    if m:
        raw = m.group(1).strip(" .,;")
        for name, rx in FIRM_RX:
            if rx.search(raw):
                return name, raw[:120]
        return raw[:80], raw[:120]
    part = text[start:end] if end else text[start:]
    counts = {name: len(rx.findall(part)) for name, rx in FIRM_RX}
    ranked = sorted(counts.items(), key=lambda kv: -kv[1])
    if ranked and ranked[0][1] >= 2 and ranked[0][1] >= 2 * (ranked[1][1] if len(ranked) > 1 else 0):
        name = ranked[0][0]
        mm = dict(FIRM_RX)[name].search(part)
        quote = part[max(0, mm.start() - 60): mm.end() + 60].replace("\n", " ").strip() if mm else None
        return name, quote
    return None, None


def going_concern_in(text: str) -> tuple[bool, str | None, int | None]:
    """Going-concern doubt stated as a fact (not as a hypothetical risk). Pure function (tested)."""
    for m in GC_RX.finditer(text):
        before = text[max(0, m.start() - 120): m.start()]
        sentence = before[before.rfind(".") + 1:] if "." in before else before
        if MODAL.search(sentence) or NEGATED.search(sentence[-60:]):
            continue
        quote = text[max(0, m.start() - 160): m.end() + 80].replace("\n", " ").strip()
        return True, quote[:400], m.start()
    return False, None, None


def compute_signals(conn, limit: int, company_ids: list[str] | None = None) -> int:
    from app.sections import sections_for, text_of

    rows = conn.execute(
        """select f.id::text as id, ft.id::text as text_id, ft.storage_key from filings f
           join filing_types t on t.id = f.filing_type_id join filing_texts ft on ft.filing_id = f.id and ft.is_current
           left join filing_signals s on s.filing_id = f.id
           where t.code = 'AR' and (s.filing_id is null or s.filing_text_id is distinct from ft.id)
             and (%(ids)s::uuid[] is null or f.company_id = any(%(ids)s::uuid[]))
           order by f.released_at desc limit %(limit)s""", {"ids": company_ids, "limit": limit}).fetchall()
    n = 0
    for r in rows:
        text, complete = text_of({"storage_key": r["storage_key"]}, [])
        if not complete:
            continue
        _, secs = sections_for(conn, r["id"])
        rep = next((s for s in secs if s["std_key"] == "auditor_report"), None)
        auditor, aquote = auditor_in(text, rep["char_start"], rep["char_end"]) if rep else auditor_in(text)
        gc, gquote, gchar = going_concern_in(text)
        conn.execute(
            """insert into filing_signals (filing_id, filing_text_id, auditor, auditor_quote, going_concern, going_concern_quote,
                                           going_concern_char, computed_at)
               values (%s, %s, %s, %s, %s, %s, %s, now())
               on conflict (filing_id) do update set filing_text_id = excluded.filing_text_id, auditor = excluded.auditor,
                 auditor_quote = excluded.auditor_quote, going_concern = excluded.going_concern,
                 going_concern_quote = excluded.going_concern_quote, going_concern_char = excluded.going_concern_char,
                 computed_at = now()""", (r["id"], r["text_id"], auditor, aquote, gc, gquote, gchar))
        conn.commit()
        n += 1
    return n


# ───────────────────────── flags ─────────────────────────

DEADLINE_DAYS = {"10-K": 90, "20-F": 122, "40-F": 122, "EU": 122}
NEWER_REPORT_DAYS = 300  # an annual report released this long after a period end is the next year's report


def is_overdue(period_end: date, deadline_days: int, newest_release: date | None, today: date) -> bool:
    """No annual report for more than 12 months plus the deadline (and 14 days) after the last period end, and no
    later report released either (issuer PDFs often carry no period end; pure)."""
    if newest_release and newest_release > period_end + timedelta(days=NEWER_REPORT_DAYS):
        return False
    return period_end + timedelta(days=365 + deadline_days + 14) < today


def _flag(company_id, flag, year, severity, title, explanation, rule, evidence) -> tuple:
    return (company_id, flag, year or 0, severity, title, explanation, rule, Jsonb(evidence))


def structured_flags(conn, company_ids: list[str] | None) -> list[tuple]:
    ids = {"ids": company_ids}
    scope = "(%(ids)s::uuid[] is null or company_id = any(%(ids)s::uuid[]))"
    out: list[tuple] = []

    # scores of the latest fiscal year with a value
    for r in conn.execute(
            f"""select distinct on (company_id, score) company_id::text, score, fiscal_year, value, zone, model, details
                from company_scores where score in ('beneish', 'altman') and value is not null and {scope}
                order by company_id, score, fiscal_year desc""", ids).fetchall():
        if r["score"] == "beneish" and r["zone"] == "possible manipulator":
            out.append(_flag(r["company_id"], "beneish_m", r["fiscal_year"], "medium", "Beneish M-score above -1.78",
                             f"The M-score for fiscal year {r['fiscal_year']} is {r['value']:.2f}. Above -1.78, the 1999 model "
                             "classifies a company like the earnings manipulators in its sample. Many legitimate reasons "
                             "(acquisitions, fast growth) raise it.",
                             "M = -4.84 + 0.920 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI - 0.172 SGAI + 4.679 TATA - 0.327 LVGI > -1.78",
                             {"value": r["value"], "fiscal_year": r["fiscal_year"], "model": r["model"],
                              "variables": (r["details"] or {}).get("variables"), "source": "company_scores"}))
        if r["score"] == "altman" and r["zone"] == "distress":
            prev = conn.execute(
                """select zone from company_scores where company_id = %s and score = 'altman' and fiscal_year = %s""",
                (r["company_id"], r["fiscal_year"] - 1)).fetchone()
            two = bool(prev and prev["zone"] == "distress")
            out.append(_flag(r["company_id"], "altman_distress", r["fiscal_year"], "high" if two else "medium",
                             "Altman Z in the distress zone" + (" two years running" if two else ""),
                             f"The Altman Z ({r['model'].replace('altman_', '').replace('_', ' ')}) for fiscal year "
                             f"{r['fiscal_year']} is {r['value']:.2f}, in the model's distress zone. The model was built on "
                             "manufacturing and non-manufacturing firms; banks, insurers and young companies often score low.",
                             "Z' < 1.23 (manufacturing) or Z'' < 1.1 (non-manufacturing)",
                             {"value": r["value"], "fiscal_year": r["fiscal_year"], "model": r["model"], "previous_year_distress": two,
                              "source": "company_scores"}))

    # SEC 8-K items 4.01 and 4.02
    for r in conn.execute(
            f"""select f.company_id::text as company_id, f.id::text as filing_id, f.released_at, m.items, m.accession
                from sec_filing_meta m join filings f on f.id = m.filing_id
                where m.form = '8-K' and (m.items like '%%4.01%%' or m.items like '%%4.02%%')
                  and f.released_at > now() - interval '3 years' and {scope.replace('company_id', 'f.company_id')}
                order by f.released_at desc""", ids).fetchall():
        when = r["released_at"].date().isoformat()
        if "4.02" in (r["items"] or ""):
            out.append(_flag(r["company_id"], "non_reliance_8k", r["released_at"].year, "high",
                             "Earlier financial statements should no longer be relied upon (8-K Item 4.02)",
                             f"On {when} the company filed a Form 8-K under Item 4.02: previously issued financial statements "
                             "should no longer be relied upon, usually because of a restatement.",
                             "SEC Form 8-K Item 4.02 filed in the last three years",
                             {"filing_id": r["filing_id"], "accession": r["accession"], "filed": when, "items": r["items"]}))
        if "4.01" in (r["items"] or ""):
            out.append(_flag(r["company_id"], "auditor_change_8k", r["released_at"].year, "medium",
                             "Change of auditor (8-K Item 4.01)",
                             f"On {when} the company reported a change in its certifying accountant under Form 8-K Item 4.01. "
                             "The filing says whether there were disagreements with the former auditor.",
                             "SEC Form 8-K Item 4.01 filed in the last three years",
                             {"filing_id": r["filing_id"], "accession": r["accession"], "filed": when, "items": r["items"]}))

    # amended annual reports
    for r in conn.execute(
            f"""select distinct on (company_id) company_id::text, id::text as filing_id, source_form, released_at from filings
                where source_form in ('10-K/A', '20-F/A') and released_at > now() - interval '2 years' and {scope}
                order by company_id, released_at desc""", ids).fetchall():
        out.append(_flag(r["company_id"], "amended_annual_report", r["released_at"].year, "low",
                         f"Amended annual report ({r['source_form']})",
                         f"A {r['source_form']} was filed on {r['released_at'].date().isoformat()}. Many amendments only add "
                         "Part III information or exhibits; some correct figures.",
                         "10-K/A or 20-F/A filed in the last two years",
                         {"filing_id": r["filing_id"], "form": r["source_form"], "filed": r["released_at"].date().isoformat()}))

    # XBRL values replaced by a later filing with a material change
    for r in conn.execute(
            f"""select o.company_id::text, count(*) as n, max(o.fiscal_year) as year,
                       (array_agg(json_build_object('item', o.line_item_code, 'fiscal_year', o.fiscal_year, 'old', o.value,
                                                    'new', n.value, 'old_filing', o.source_filing_id, 'new_filing', n.source_filing_id)
                                  order by abs(n.value - o.value) / nullif(abs(o.value), 0) desc))[1:5] as examples
                from financial_values o
                join financial_values n on n.company_id = o.company_id and n.line_item_code = o.line_item_code
                  and n.fiscal_year = o.fiscal_year and n.fiscal_period = o.fiscal_period and n.known_to is null
                  and n.source_filing_id is distinct from o.source_filing_id
                where o.known_to is not null and o.method = 'xbrl' and n.method = 'xbrl' and o.value <> 0
                  and abs(n.value - o.value) / abs(o.value) > 0.05
                  and o.fiscal_year >= extract(year from now())::int - 3 and {scope.replace('company_id', 'o.company_id')}
                group by o.company_id having count(*) >= 3""", ids).fetchall():
        out.append(_flag(r["company_id"], "restated_values", r["year"], "low",
                         f"{r['n']} reported values changed in a later filing",
                         f"{r['n']} XBRL values of recent fiscal years were replaced by a later filing with a change above 5 %. "
                         "Reclassifications and new accounting standards cause most of these; restatements of errors are rarer.",
                         "XBRL value superseded (known_to set) by a value from a later filing, |change| > 5 %, at least three values",
                         {"count": r["n"], "examples": r["examples"]}))

    # stored values failing a quality check
    for r in conn.execute(
            f"""select company_id::text, max(fiscal_year) as year, count(*) as n,
                       array_agg(distinct f) as flags, (array_agg(distinct source_filing_id::text))[1:3] as filings
                from financial_values, unnest(qc_flags) as f
                where known_to is null and f in ('bs_not_balanced', 'gross_gt_revenue', 'negative_not_expected')
                  and fiscal_year >= extract(year from now())::int - 3 and {scope}
                group by company_id""", ids).fetchall():
        out.append(_flag(r["company_id"], "qc_flags", r["year"], "low", "Figures fail a consistency check",
                         f"{r['n']} stored values fail a check ({', '.join(r['flags'])}). This is often an extraction or "
                         "mapping issue on our side; the source filing shows the reported figures.",
                         "qc_flags contains bs_not_balanced, gross_gt_revenue or negative_not_expected (last three fiscal years)",
                         {"count": r["n"], "checks": r["flags"], "filings": r["filings"]}))

    # filing deadlines
    today = date.today()
    # the latest annual report of any kind: issuer PDFs often carry no period end, but their release shows a newer report
    newest = {r["company_id"]: r["released"] for r in conn.execute(
        f"""select f.company_id::text as company_id, max(f.released_at)::date as released from filings f
            join filing_types t on t.id = f.filing_type_id
            where t.code = 'AR' and f.withdrawn_at is null and {scope.replace('company_id', 'f.company_id')}
            group by f.company_id""", ids).fetchall()}
    for r in conn.execute(
            f"""select distinct on (f.company_id) f.company_id::text as company_id, f.id::text as filing_id, f.period_end,
                       f.released_at, f.source_form, s.key as source, c.listing_status
                from filings f join filing_types t on t.id = f.filing_type_id join sources s on s.id = f.source_id
                join companies c on c.id = f.company_id
                where t.code = 'AR' and f.period_end is not null and f.withdrawn_at is null
                  and coalesce(f.source_form, '') not like '%%/A' and {scope.replace('company_id', 'f.company_id')}
                order by f.company_id, f.period_end desc, f.released_at asc""", ids).fetchall():
        form = (r["source_form"] or "").upper()
        kind = form if form in DEADLINE_DAYS else ("EU" if r["source"] != "sec_edgar" else None)
        if not kind:
            continue
        days = DEADLINE_DAYS[kind]
        lag = (r["released_at"].date() - r["period_end"]).days
        # only SEC filing dates are publication dates; repository dates (filings.xbrl.org) lag behind publication
        if kind != "EU" and lag > days + 3:
            out.append(_flag(r["company_id"], "late_annual_report", r["period_end"].year, "medium",
                             "Annual report published after the legal deadline",
                             f"The annual report for the period ended {r['period_end'].isoformat()} came out after {lag} days; "
                             f"the deadline is {days} days ({'EU Transparency Directive' if kind == 'EU' else 'SEC ' + kind}). "
                             "Exemptions and extensions (e.g. SEC Form NT) exist.",
                             f"released_at - period_end > {days} days (+3 days grace)",
                             {"filing_id": r["filing_id"], "period_end": r["period_end"].isoformat(),
                              "released": r["released_at"].date().isoformat(), "lag_days": lag, "deadline_days": days}))
        if is_overdue(r["period_end"], days, newest.get(r["company_id"]), today) and r["listing_status"] == "listed":
            out.append(_flag(r["company_id"], "annual_report_overdue", 0, "medium", "Annual report overdue",
                             f"The latest annual report in this instance is for the period ended {r['period_end'].isoformat()}. "
                             f"The next one was due by about {(r['period_end'] + timedelta(days=365 + days)).isoformat()}. "
                             "This instance may not have ingested it yet; check the source register.",
                             f"last annual period end + 12 months + {days} days < today, listed companies only",
                             {"filing_id": r["filing_id"], "period_end": r["period_end"].isoformat(), "deadline_days": days}))
    return out


def text_flags(conn, company_ids: list[str] | None) -> list[tuple]:
    out: list[tuple] = []
    rows = conn.execute(
        """select f.company_id::text as company_id, f.id::text as filing_id, f.period_end, f.released_at, f.title,
                  s.auditor, s.auditor_quote, s.going_concern, s.going_concern_quote, s.going_concern_char,
                  row_number() over (partition by f.company_id order by coalesce(f.period_end, f.released_at::date) desc, f.released_at desc) as rn
           from filing_signals s join filings f on f.id = s.filing_id
           where (%(ids)s::uuid[] is null or f.company_id = any(%(ids)s::uuid[]))""", {"ids": company_ids}).fetchall()
    by_company: dict[str, list[dict]] = {}
    for r in rows:
        by_company.setdefault(r["company_id"], []).append(r)
    for cid, reps in by_company.items():
        reps.sort(key=lambda r: r["rn"])
        latest = reps[0]
        year = latest["period_end"].year if latest["period_end"] else 0
        if latest["going_concern"]:
            out.append(_flag(cid, "going_concern", year, "high", "Going-concern doubt in the annual report",
                             "The latest annual report states a substantial doubt or a material uncertainty about the "
                             "company's ability to continue as a going concern.",
                             "phrase 'substantial doubt … ability to continue as a going concern' / 'material uncertainty related to "
                             "going concern' / 'wesentliche Unsicherheit … Fortführung' stated as a fact, not as a hypothetical",
                             {"filing_id": latest["filing_id"], "filing_title": latest["title"], "offset": latest["going_concern_char"],
                              "quote": latest["going_concern_quote"]}))
        named = [r for r in reps if r["auditor"]][:2]
        if len(named) == 2 and named[0]["auditor"] != named[1]["auditor"]:
            out.append(_flag(cid, "auditor_change", year, "medium",
                             f"Auditor changed from {named[1]['auditor']} to {named[0]['auditor']}",
                             "The audit firm named in the latest annual report differs from the one in the report before. "
                             "In the EU, auditor rotation is mandatory after at most 10 to 24 years, so a change is often routine.",
                             "auditor named in the latest annual report ≠ auditor in the previous one",
                             {"latest": {"filing_id": named[0]["filing_id"], "auditor": named[0]["auditor"], "quote": named[0]["auditor_quote"]},
                              "previous": {"filing_id": named[1]["filing_id"], "auditor": named[1]["auditor"],
                                           "quote": named[1]["auditor_quote"]}}))
    return out


SANCTION_FLAGS = {"company": ("sanctions_listed", "high"), "subsidiary": ("sanctions_subsidiary", "high"),
                  "supplier": ("sanctions_partner", "medium"), "customer": ("sanctions_partner", "medium")}


def sanctions_flags(conn, company_ids: list[str] | None) -> list[tuple]:
    """Open identifier matches of app.sanctions (exact LEI, ISIN or company number on a list); one flag per kind."""
    out: list[tuple] = []
    rows = conn.execute(
        """select m.company_id::text, m.subject_kind, m.subject_name, m.identifier, e.list_key, e.source_id, e.name as entry_name,
                  e.programs, e.listed_on, e.source_url, l.authority
           from sanctions_matches m join sanctions_entries e on e.id = m.entry_id join sanctions_lists l on l.list_key = e.list_key
           where m.status = 'open' and m.match_kind = 'identifier' and m.subject_kind = any(%(kinds)s) and e.removed_on is null
             and (%(ids)s::uuid[] is null or m.company_id = any(%(ids)s::uuid[]))
           order by m.company_id, l.authority, e.list_key""", {"ids": company_ids, "kinds": list(SANCTION_FLAGS)}).fetchall()
    grouped: dict[tuple, list[dict]] = {}
    for r in rows:
        grouped.setdefault((r["company_id"], *SANCTION_FLAGS[r["subject_kind"]]), []).append(r)
    for (cid, flag, severity), rs in grouped.items():
        first = rs[0]
        lists = sorted({f"{r['authority']} ({r['list_key']})" for r in rs})
        who = {"sanctions_listed": "The company", "sanctions_subsidiary": f"Subsidiary {first['subject_name']}",
               "sanctions_partner": f"Supply-chain partner {first['subject_name']}"}[flag]
        out.append(_flag(cid, flag, 0, severity, f"{who} on an official sanctions or export-control list",
                         f"{who} is listed by {', '.join(lists)} as '{first['entry_name']}' (identifier {first['identifier']}). "
                         "Automatic screening, not legal advice: check the official list and the programme before drawing conclusions.",
                         "exact identifier (LEI, ISIN or company number) equal to an identifier on the list entry",
                         {"subject_name": first["subject_name"], "identifier": first["identifier"], "lists": lists,
                          "entries": [{"list": r["list_key"], "source_id": r["source_id"], "name": r["entry_name"],
                                       "programs": r["programs"], "listed_on": r["listed_on"].isoformat() if r["listed_on"] else None,
                                       "source_url": r["source_url"]} for r in rs[:10]]}))
    return out


def run(company_ids: list[str] | None = None, signals: int = 300, skip_signals: bool = False) -> dict:
    with connect() as conn:
        n_sig = 0 if skip_signals else compute_signals(conn, signals, company_ids)
        flags = structured_flags(conn, company_ids) + text_flags(conn, company_ids) + sanctions_flags(conn, company_ids)
        if company_ids is None:
            conn.execute("delete from red_flags")
        else:
            conn.execute("delete from red_flags where company_id = any(%s::uuid[])", (company_ids,))
        # one row per company, flag and year: keep the first (most specific) when a rule fires twice
        seen: set[tuple] = set()
        rows = []
        for f in flags:
            if f[:3] not in seen:
                seen.add(f[:3])
                rows.append(f)
        conn.cursor().executemany(
            """insert into red_flags (company_id, flag, fiscal_year, severity, title, explanation, rule, evidence)
               values (%s, %s, %s, %s, %s, %s, %s, %s)""", rows)
        conn.commit()
    return {"signals": n_sig, "flags": len(rows), "companies": len({r[0] for r in rows})}


SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


def _dn(x, digits: int = 2) -> str:
    """A number in German notation (decimal comma, minus sign kept)."""
    return f"{float(x):,.{digits}f}".replace(",", "\u2009").replace(".", ",").replace("\u2009", ".")


def _dd(iso: str | None) -> str:
    """An ISO date as 31.12.2024 (unchanged when it is not one)."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{m[3]}.{m[2]}.{m[1]}" if m else str(iso or "")


def german(flag: str, ev: dict, fiscal_year: int | None, explanation_en: str = "") -> tuple[str, str, str] | None:
    """(title, explanation, rule) of a stored flag in German, written again from the flag's evidence (the stored texts are
    English); None when the evidence lacks what the text needs. Pure (tested)."""
    ev = ev or {}
    fy = ev.get("fiscal_year") or fiscal_year
    try:
        if flag == "beneish_m":
            return ("Beneish-M-Score über -1,78",
                    f"Der M-Score für das Geschäftsjahr {fy} beträgt {_dn(ev['value'])}. Oberhalb von -1,78 ordnet das Modell von 1999 "
                    "ein Unternehmen den Bilanzmanipulatoren seiner Stichprobe zu. Viele legitime Gründe (Übernahmen, starkes Wachstum) "
                    "erhöhen den Wert.",
                    "M = -4,84 + 0,920 DSRI + 0,528 GMI + 0,404 AQI + 0,892 SGI + 0,115 DEPI - 0,172 SGAI + 4,679 TATA - 0,327 LVGI > -1,78")
        if flag == "altman_distress":
            two = bool(ev.get("previous_year_distress"))
            model = str(ev.get("model") or "").replace("altman_", "").replace("_", " ")
            return ("Altman-Z in der Gefahrenzone" + (" im zweiten Jahr in Folge" if two else ""),
                    f"Der Altman-Z ({model}) für das Geschäftsjahr {fy} beträgt {_dn(ev['value'])} und liegt in der Gefahrenzone des "
                    "Modells. Das Modell wurde an Industrie- und Nicht-Industrieunternehmen entwickelt; Banken, Versicherer und junge "
                    "Unternehmen erreichen oft niedrige Werte.",
                    "Z' < 1,23 (Industrie) oder Z'' < 1,1 (Nicht-Industrie)")
        if flag == "non_reliance_8k":
            return ("Frühere Abschlüsse sollen nicht mehr herangezogen werden (8-K Item 4.02)",
                    f"Am {_dd(ev['filed'])} reichte das Unternehmen ein Form 8-K unter Item 4.02 ein: Auf bereits veröffentlichte "
                    "Abschlüsse soll man sich nicht mehr verlassen, meist wegen einer Korrektur (Restatement).",
                    "SEC Form 8-K Item 4.02 in den letzten drei Jahren eingereicht")
        if flag == "auditor_change_8k":
            return ("Wechsel des Abschlussprüfers (8-K Item 4.01)",
                    f"Am {_dd(ev['filed'])} meldete das Unternehmen unter Form 8-K Item 4.01 einen Wechsel des Abschlussprüfers. "
                    "Die Meldung sagt, ob es Meinungsverschiedenheiten mit dem bisherigen Prüfer gab.",
                    "SEC Form 8-K Item 4.01 in den letzten drei Jahren eingereicht")
        if flag == "amended_annual_report":
            return (f"Geänderter Jahresbericht ({ev['form']})",
                    f"Am {_dd(ev['filed'])} wurde ein {ev['form']} eingereicht. Viele Änderungen ergänzen nur Angaben nach Part III "
                    "oder Anlagen; manche korrigieren Zahlen.",
                    "10-K/A oder 20-F/A in den letzten zwei Jahren eingereicht")
        if flag == "restated_values":
            n = ev["count"]
            return (f"{n} berichtete Werte in einer späteren Einreichung geändert",
                    f"{n} XBRL-Werte der letzten Geschäftsjahre wurden durch eine spätere Einreichung mit einer Änderung von über 5 % "
                    "ersetzt. Meist sind Umgliederungen und neue Rechnungslegungsstandards die Ursache; Korrekturen von Fehlern sind seltener.",
                    "XBRL-Wert durch einen Wert aus einer späteren Einreichung ersetzt (known_to gesetzt), |Änderung| > 5 %, mindestens drei Werte")
        if flag == "qc_flags":
            return ("Zahlen bestehen eine Plausibilitätsprüfung nicht",
                    f"{ev['count']} gespeicherte Werte bestehen eine Prüfung nicht ({', '.join(ev.get('checks') or [])}). Oft liegt das "
                    "an der Extraktion oder Zuordnung auf unserer Seite; das Quelldokument zeigt die berichteten Zahlen.",
                    "qc_flags enthält bs_not_balanced, gross_gt_revenue oder negative_not_expected (letzte drei Geschäftsjahre)")
        if flag == "late_annual_report":
            days = ev["deadline_days"]
            m = re.search(r"\((SEC [^)]+|EU Transparency Directive)\)", explanation_en or "")
            basis = (m[1].replace("EU Transparency Directive", "EU-Transparenzrichtlinie") if m else "")
            return ("Jahresbericht nach der gesetzlichen Frist veröffentlicht",
                    f"Der Jahresbericht für den Zeitraum bis {_dd(ev['period_end'])} erschien nach {ev['lag_days']} Tagen; die Frist "
                    f"beträgt {days} Tage{f' ({basis})' if basis else ''}. Es gibt Befreiungen und Fristverlängerungen (z. B. SEC Form NT).",
                    f"released_at - period_end > {days} Tage (+3 Tage Karenz)")
        if flag == "annual_report_overdue":
            days = ev["deadline_days"]
            due = (date.fromisoformat(ev["period_end"]) + timedelta(days=365 + days)).isoformat()
            return ("Jahresbericht überfällig",
                    f"Der neueste Jahresbericht in dieser Instanz betrifft den Zeitraum bis {_dd(ev['period_end'])}. Der nächste war etwa "
                    f"bis {_dd(due)} fällig. Möglicherweise hat diese Instanz ihn noch nicht geladen; das Register der Quelle prüfen.",
                    f"letztes Geschäftsjahresende + 12 Monate + {days} Tage < heute, nur börsennotierte Unternehmen")
        if flag == "going_concern":
            return ("Zweifel an der Unternehmensfortführung im Jahresbericht",
                    "Der neueste Jahresbericht nennt erhebliche Zweifel oder eine wesentliche Unsicherheit an der Fähigkeit des "
                    "Unternehmens zur Fortführung der Unternehmenstätigkeit.",
                    "Formulierung 'substantial doubt … ability to continue as a going concern' / 'material uncertainty related to "
                    "going concern' / 'wesentliche Unsicherheit … Fortführung' als Tatsache, nicht als Möglichkeit")
        if flag in ("sanctions_listed", "sanctions_subsidiary", "sanctions_partner"):
            who = {"sanctions_listed": "Das Unternehmen", "sanctions_subsidiary": f"Die Tochtergesellschaft {ev['subject_name']}",
                   "sanctions_partner": f"Der Lieferkettenpartner {ev['subject_name']}"}[flag]
            return (f"{who} steht auf einer amtlichen Sanktions- oder Exportkontrollliste",
                    f"{who} ist bei {', '.join(ev['lists'])} als '{ev['entries'][0]['name']}' gelistet (Kennung {ev['identifier']}). "
                    "Automatischer Abgleich, keine Rechtsberatung: vor Schlussfolgerungen die amtliche Liste und das Programm prüfen.",
                    "exakte Kennung (LEI, ISIN oder Registernummer) gleich einer Kennung des Listeneintrags")
        if flag == "auditor_change":
            return (f"Abschlussprüfer gewechselt von {ev['previous']['auditor']} zu {ev['latest']['auditor']}",
                    "Die im neuesten Jahresbericht genannte Prüfungsgesellschaft unterscheidet sich von der im Bericht davor. In der EU "
                    "ist die Prüferrotation nach spätestens 10 bis 24 Jahren Pflicht, ein Wechsel ist daher oft Routine.",
                    "Abschlussprüfer im neuesten Jahresbericht ≠ Abschlussprüfer im vorherigen")
    except (KeyError, TypeError, ValueError):
        return None
    return None


def localized(row: dict) -> dict:
    """A stored flag (title, explanation, rule, evidence) in the request's language: the stored English, or German written
    from the evidence."""
    if lang() != "de":
        return row
    de = german(row["flag"], row.get("evidence") or {}, row.get("fiscal_year"), row.get("explanation") or "")
    if not de:
        return row
    out = {**row, "title": de[0]}
    if "explanation" in row:
        out["explanation"] = de[1]
    if "rule" in row:
        out["rule"] = de[2]
    return out


def flags_of(conn, company_id: str) -> list[dict]:
    rows = conn.execute(
        """select flag, fiscal_year, severity, title, explanation, rule, evidence, computed_at from red_flags
           where company_id = %s""", (company_id,)).fetchall()
    out = [localized({**r, "fiscal_year": r["fiscal_year"] or None, "computed_at": r["computed_at"].isoformat(timespec="seconds")}) for r in rows]
    return sorted(out, key=lambda r: (SEVERITY_RANK[r["severity"]], -(r["fiscal_year"] or 0)))


def main() -> None:
    slug = sys.argv[sys.argv.index("--company") + 1] if "--company" in sys.argv else None
    signals = int(sys.argv[sys.argv.index("--signals") + 1]) if "--signals" in sys.argv else 300
    ids = None
    if slug:
        with connect() as conn:
            ids = [r["id"] for r in conn.execute("select id::text from companies where slug = any(%s)", (slug.split(","),)).fetchall()]
    print(run(ids, signals, "--skip-signals" in sys.argv))


if __name__ == "__main__":
    main()
