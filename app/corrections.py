"""Public correction log: every relevant change of a published standardised value, and every version change of the
mappings and catalogs that produce the values. Written by the worker job "corrections" (python -m app.corrections),
read by GET /v1/corrections and the web page /corrections. Method: docs/methods/corrections.md.

Values. financial_values keeps its history (point in time): a value that is replaced or withdrawn gets known_to,
its replacement starts a new row. The job reads the superseded rows that are new since its last run (keyset on the
later of known_to and created_at, then id: an update that supersedes a row and a history inserted at once with
publication dates are both seen), looks up the row that followed each one for the same company, line item, year,
period and consolidation (the first row known from the moment the old one ended), and logs the pair when the value
changed by more than CORRECTIONS_MIN_REL_CHANGE (default 0.5 %) or the currency changed. The kind:

  manual          the new value was written by hand (method 'manual')
  restatement     the new value is flagged restated, or comes from a filing released after the old value's filing
                  (the issuer published a different figure for the same year)
  extraction_fix  the same filing read again (a corrected reading: units, scale, sign, mapping)
  source_change   another filing of the same or an earlier date now provides the value (e.g. tagged XBRL instead of PDF)
  withdrawn       no value followed (removed as implausible, duplicate or wrong; the QC flags are in note)

A change is logged only after it has settled for CORRECTIONS_SETTLE_HOURS (default 48): a value removed and read
again the same night is one change, not two. Unchanged re-reads (the vast majority of superseded rows) are not logged.

Methods. Each mapping or catalog writes its version with the value (financial_values.mapping_version,
kpi_values.catalog_version). The job records when each version was first seen (method_versions; from the data, and
from the code for versions without data yet) and logs each change of version per component as method_change.
"""
from __future__ import annotations

import argparse
import logging
import re
import time
from datetime import UTC, datetime, timedelta

from app.core.config import _get
from app.db import connect

log = logging.getLogger("opencompanyfacts.corrections")

BATCH = 5000
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
KINDS = ("restatement", "extraction_fix", "source_change", "withdrawn", "manual", "method_change")


def min_rel_change() -> float:
    return float(_get("CORRECTIONS_MIN_REL_CHANGE", "0.005"))


def settle_hours() -> float:
    return float(_get("CORRECTIONS_SETTLE_HOURS", "48"))


# ───────────── components and their versions ─────────────

VERSION_RE = re.compile(r"^(?P<family>[a-z][a-z-]*?)-?(?P<v>\d{4}\.\d{2}.*)$")
COMPONENTS = {  # family -> (English, German) label
    "ifrs": ("IFRS / ESEF XBRL mapping", "IFRS-/ESEF-XBRL-Zuordnung"),
    "us": ("US-GAAP (SEC) mapping", "US-GAAP-Zuordnung (SEC)"),
    "pdf": ("PDF statement tables", "PDF-Abschlusstabellen"),
    "pdf-text": ("Key figures from report text", "Kennzahlen aus dem Berichtstext"),
    "pdf-shares": ("Share count from the share-capital note", "Aktienzahl aus der Grundkapital-Angabe"),
    "share-units": ("Share counts tagged in millions", "In Millionen getaggte Aktienzahlen"),
    "markets": ("Other markets (EDINET, OpenDART, ...)", "Weitere Märkte (EDINET, OpenDART, ...)"),
    "kpi-catalog": ("KPI catalog (as reported)", "Kennzahlenkatalog (wie berichtet)"),
}


def family(version: str) -> str:
    """Component of a version string: "us-2026.11-0" -> us, "pdf-text-2026.12" -> pdf-text, "2026.11-1" -> ifrs."""
    m = VERSION_RE.match(version or "")
    if m:
        return m.group("family") or "ifrs"
    return "ifrs" if re.match(r"^\d{4}\.\d{2}", version or "") else (version or "other").split("-")[0]


def code_versions() -> list[tuple[str, str]]:
    """(component, version) of the mappings and catalogs in this build, so a new version is seen before it has data."""
    out = []
    for mod, attr in (("app.financials.template", "MAPPING_VERSION"), ("app.financials_us.mapping", "US_MAPPING_VERSION"),
                      ("app.financials_pdf.run", "MAPPING_VERSION"), ("app.financials_pdf.textread", "MAPPING_VERSION"),
                      ("app.financials_pdf.shares", "MAPPING_VERSION"), ("app.share_units", "MAPPING_VERSION"),
                      ("app.markets", "MAPPING_VERSION")):
        try:
            v = getattr(__import__(mod, fromlist=[attr]), attr)
        except Exception as e:  # noqa: BLE001 - an optional reader that cannot be imported has no version to record
            log.warning("version of %s not read: %s", mod, e)
            continue
        out.append((family(v), v))
    from app.kpis.match import catalog
    out.append(("kpi-catalog", catalog()[0]))
    return out


def record_versions(conn) -> int:
    """Upserts first-seen times of every version (data first, code for versions without data). Returns new versions."""
    before = conn.execute("select count(*) as n from method_versions").fetchone()["n"]
    # created_at, not known_from: known_from of filing values is their publication date, often years before a version existed
    rows = conn.execute("""select mapping_version as v, min(created_at) as first from financial_values group by 1""").fetchall()
    for r in rows:
        conn.execute("""insert into method_versions (component, version, first_seen, source) values (%s, %s, %s, 'data')
                        on conflict (component, version) do update set first_seen = least(method_versions.first_seen, excluded.first_seen),
                                                                     source = 'data'""", (family(r["v"]), r["v"], r["first"]))
    for r in conn.execute("select catalog_version as v, min(created_at) as first from kpi_values group by 1").fetchall():
        conn.execute("""insert into method_versions (component, version, first_seen, source) values ('kpi-catalog', %s, %s, 'data')
                        on conflict (component, version) do update set first_seen = least(method_versions.first_seen, excluded.first_seen),
                                                                     source = 'data'""", (r["v"], r["first"]))
    for comp, v in code_versions():
        conn.execute("""insert into method_versions (component, version, first_seen, source) values (%s, %s, now(), 'code')
                        on conflict do nothing""", (comp, v))
    return conn.execute("select count(*) as n from method_versions").fetchone()["n"] - before


def log_method_changes(conn) -> int:
    """One method_change per component and new version (version_from = the version seen before it)."""
    counts = {r["v"]: r["n"] for r in conn.execute(
        "select mapping_version as v, count(*) as n from financial_values where known_to is null group by 1").fetchall()}
    counts.update({r["v"]: r["n"] for r in conn.execute("select catalog_version as v, count(*) as n from kpi_values group by 1").fetchall()})
    n = 0
    comps: dict[str, list[dict]] = {}
    for r in conn.execute("select component, version, first_seen from method_versions order by component, first_seen, version").fetchall():
        comps.setdefault(r["component"], []).append(r)
    for comp, vs in comps.items():
        for prev, cur in zip(vs, vs[1:]):
            n += conn.execute(
                """insert into value_corrections (kind, component, version_from, version_to, values_affected, effective_at)
                   values ('method_change', %s, %s, %s, %s, %s)
                   on conflict (component, version_to) where kind = 'method_change'
                   do update set values_affected = excluded.values_affected, version_from = excluded.version_from,
                                 effective_at = excluded.effective_at""",
                (comp, prev["version"], cur["version"], counts.get(cur["version"], 0), cur["first_seen"])).rowcount
    return n


# ───────────── value changes ─────────────

PAIRS = """
with o as (select * from financial_values where id = any(%(ids)s::uuid[])),
p as (
  select o.*, n.id as n_id, n.value as n_value, n.currency as n_currency, n.source_filing_id as n_filing, n.method as n_method,
         n.mapping_version as n_mapping, n.is_restated as n_restated, n.known_from as n_known_from,
         fo.released_at as o_released, fn.released_at as n_released
  from o
  left join lateral (
    select n.* from financial_values n
    where n.company_id = any(array[o.company_id] || array(select c.id from companies c where c.merged_into_id = o.company_id))
      and n.line_item_code = o.line_item_code and n.fiscal_year = o.fiscal_year and n.fiscal_period = o.fiscal_period
      and n.consolidation = o.consolidation and n.id <> o.id
      -- the row written when o was replaced; known_from of SEC values is the publication date of their filing
      -- (app.sec_known_from), which can lie before the replacement, so the time the row was written counts as well
      and greatest(n.known_from, n.created_at) >= o.known_to - interval '1 second'
    order by greatest(n.known_from, n.created_at), n.id limit 1) n on true
  left join filings fo on fo.id = o.source_filing_id
  left join filings fn on fn.id = n.source_filing_id
)
insert into value_corrections (company_id, kind, line_item_code, fiscal_year, fiscal_period, consolidation, old_value, new_value,
                               old_currency, new_currency, rel_change, old_value_id, new_value_id, old_filing_id, new_filing_id,
                               old_method, new_method, old_mapping_version, new_mapping_version, note, effective_at)
select company_id,
       case when n_id is null then 'withdrawn'
            when n_method = 'manual' then 'manual'
            when n_restated or (n_filing <> source_filing_id and n_released > o_released) then 'restatement'
            when n_filing = source_filing_id then 'extraction_fix'
            else 'source_change' end,
       line_item_code, fiscal_year, fiscal_period, consolidation, value, n_value, currency, n_currency,
       case when n_id is not null and value <> 0 then ((n_value - value) / abs(value))::real end,
       id, n_id, source_filing_id, n_filing, method, n_method, mapping_version, n_mapping,
       nullif(array_to_string(qc_flags, ', '), ''),
       greatest(n_known_from, known_to)  -- never before the old value was replaced (a backdated known_from)
from p
where n_id is null
   or n_currency <> currency
   or abs(n_value - value) > %(rel)s * greatest(abs(value), abs(n_value))
on conflict (old_value_id) where old_value_id is not null do nothing
"""

# A superseded row is new to the job when it was superseded (known_to set by an update) or written (a whole history
# inserted at once, as the ESEF reader does with publication dates) after the last run: keyset on the later of both.
BATCH_SQL = """
select v.id, greatest(v.known_to, v.created_at) as seen from financial_values v join companies c on c.id = v.company_id
where v.known_to is not null and (greatest(v.known_to, v.created_at), v.id) > (%(t)s, %(id)s::uuid)
  and greatest(v.known_to, v.created_at) <= %(until)s and c.merged_into_id is null
order by greatest(v.known_to, v.created_at), v.id limit %(n)s"""


def scan(conn, *, max_minutes: float = 30, until: datetime | None = None) -> dict:
    """Logs the value changes settled since the last run. Commits per batch; stops after max_minutes (next run goes on)."""
    st = conn.execute("select scanned_to, last_id from correction_scan_state").fetchone()
    t, last = (st["scanned_to"], st["last_id"]) if st else (EPOCH, None)
    until = until or datetime.now(UTC) - timedelta(hours=settle_hours())
    rel, t0 = min_rel_change(), time.monotonic()
    seen = logged = 0
    while time.monotonic() - t0 < max_minutes * 60:
        rows = conn.execute(BATCH_SQL, {"t": t, "id": str(last or "00000000-0000-0000-0000-000000000000"), "until": until, "n": BATCH}).fetchall()
        if not rows:
            break
        logged += conn.execute(PAIRS, {"ids": [str(r["id"]) for r in rows], "rel": rel}).rowcount
        seen += len(rows)
        t, last = rows[-1]["seen"], rows[-1]["id"]
        conn.execute("""insert into correction_scan_state (id, scanned_to, last_id, updated_at) values (true, %s, %s, now())
                        on conflict (id) do update set scanned_to = excluded.scanned_to, last_id = excluded.last_id, updated_at = now()""",
                     (t, last))
        conn.commit()
    return {"superseded_read": seen, "logged": logged, "scanned_to": t.isoformat() if t else None}


def run(max_minutes: float = 30) -> dict:
    with connect() as conn:
        new_versions = record_versions(conn)
        methods = log_method_changes(conn)
        conn.commit()
        out = scan(conn, max_minutes=max_minutes)
    out.update({"new_versions": new_versions, "method_changes": methods})
    log.info("corrections: %s", out)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Public correction log from the history of the standardised values")
    ap.add_argument("--max-minutes", type=float, default=30)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    print(run(a.max_minutes))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
