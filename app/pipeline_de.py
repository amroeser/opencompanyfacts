"""German issuer pipeline: IR documents -> text -> statement pages -> PDF financials -> embeddings.

    .venv/bin/python -m app.pipeline_de [--sources app/ir_sources_de_index.json]

Statement pages for new annual reports are found automatically with app.financials_pdf.locate and stored
in pages.json with "auto": true. After parsing, auto-located reports are kept only if the balance check
passes; otherwise their page map is marked "rejected" for manual review (never silently kept).
"""
import re
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

from app.db import connect
from app.storage import read_text

OBJECTS = Path(__file__).resolve().parent.parent / "data" / "objects"
PY = sys.executable


def run(*args: str) -> None:
    print(f"\n$ python {' '.join(args)}", flush=True)
    subprocess.run([PY, *args], check=False)


@contextmanager
def job_lock(name: str):
    """The worker's advisory lock for a job (app.worker.run_job), waited for instead of skipped: with two workers
    the scheduled financials_pdf of the ESEF pipeline and this pipeline otherwise wrote the same filing at once
    (UniqueViolation on statement_roles, 2026-11-30)."""
    import psycopg

    from app.db import DSN
    from app.worker import _lock_key
    with psycopg.connect(DSN, autocommit=True) as c:
        c.execute("select pg_advisory_lock(%s)", (_lock_key(name),))
        try:
            yield
        finally:
            c.execute("select pg_advisory_unlock(%s)", (_lock_key(name),))


def map_is_wrong(cfg: dict, text_key: str) -> bool:
    """A statement page of the map that is the parent company's statement, a reconciliation table or the share-of-total
    table of the management report ("in Mio. EUR in %", LPKF)."""
    from app.financials_pdf.locate import split_pages, wrong_page
    try:
        pages = split_pages(read_text(text_key))
    except FileNotFoundError:
        return False
    if cfg.get("halves"):
        return False
    return any(wrong_page(pages.get(n, "")) or re.search(r"(?:mio\.?|million|teur|t€)\D{0,12}in % .{0,12}(?:mio|million|teur|t€|eur)", pages.get(n, "").lower()[:900].replace("\n", " "))
               for st in ("IS", "BS") for n in cfg.get(st, []))


def auto_locate(slug: str | None = None) -> list[str]:
    """Find statement pages for annual-report PDFs without an accepted page map.

    Locator v2 reads the stored page-marked text (the PDF text layer only when that finds nothing). A map that was
    rejected earlier, automatically or by hand, is retried once per locator version; accepted and manual maps stay.
    """
    from app.financials_pdf import pagemaps
    from app.financials_pdf.locate import LOCATOR_VERSION, locate_halves, locate_markdown, locate_pdf

    pages = pagemaps.load()
    added = []
    with connect() as conn:
        rows = conn.execute(
            """select d.storage_key, c.name, ft.storage_key as text_key from filings f
               join filing_documents d on d.filing_id = f.id and d.role = 'main'
               join filing_types t on t.id = f.filing_type_id
               join companies c on c.id = f.company_id
               left join filing_texts ft on ft.filing_id = f.id and ft.is_current
               where d.mime_type = 'application/pdf' and t.code = 'AR' and (%s::text is null or c.slug = %s)""", (slug, slug)).fetchall()
    for r in rows:
        key = Path(r["storage_key"]).name[:12]
        old = pages.get(key)
        # a curated rejection (TAG Immobilien, PNE) is retried too: pagemaps.load lets a map that passes the gate replace it
        retry = old and old.get("rejected") and old.get("locator") != LOCATOR_VERSION
        # accepted maps of the first locator (no "locator" key) are challenged once: the gate decides, and
        # reject_failed restores the old map with its values when the new one fails
        challenge = old and old.get("auto") and not old.get("rejected") and "locator" not in old
        # an accepted automatic map whose pages are no consolidated statements (parent company, reconciliation) is located
        # anew once per locator version; the old map is not restored, its figures were wrong
        relocate = False
        if old and old.get("auto") and not old.get("rejected") and not challenge and old.get("locator") != LOCATOR_VERSION and r["text_key"]:
            relocate = map_is_wrong(old, r["text_key"])
        if old and not (retry or challenge or relocate):
            continue
        if not r["text_key"]:
            print(f"  {r['name']}: no text yet (run app.convert_pdf), skipped")
            continue
        try:
            md = read_text(r["text_key"])  # plain or gzip-compressed markdown (app.storage)
        except FileNotFoundError:
            print(f"  {r['name']}: text object missing ({r['text_key']}), skipped")
            continue
        found = locate_markdown(md)
        if not {"IS", "BS"} <= set(found) and (OBJECTS / r["storage_key"]).exists():
            found = locate_pdf(OBJECTS / r["storage_key"])  # the PDF text layer keeps numbers the Markdown lost
        if not {"IS", "BS"} <= set(found) and (OBJECTS / r["storage_key"]).exists():
            found = locate_halves(OBJECTS / r["storage_key"])  # two report pages per PDF page (Hypoport)
        if not {"IS", "BS"} <= set(found):
            print(f"  {r['name']}: statements not found in the text or the PDF")
            if relocate:
                pages[key] = {**old, "rejected": "pages are not the consolidated statements", "locator": LOCATOR_VERSION}
                added.append(key)
            elif old:
                old["locator"] = LOCATOR_VERSION  # tried; keep the rejection
            continue
        if challenge and all(old.get(s) == found.get(s) for s in ("IS", "BS", "CF")):
            old["locator"] = LOCATOR_VERSION  # same pages: nothing to challenge
            continue
        # a rejected map is retried even with the same pages: the extraction may have improved since
        pages[key] = {**found, "auto": True, "locator": LOCATOR_VERSION, "company": r["name"], "pending": True}
        if challenge:
            pages[key]["previous"] = {k: v for k, v in old.items() if k != "previous"}
        added.append(key)
        print(f"  {r['name']}: auto pages {found}")
    pagemaps.save(pages)
    return added


def restore(conn, filing_id, cfg: dict) -> None:
    """Re-extract a filing with its earlier accepted page map (used when a challenger map fails the gate)."""
    from app.financials_pdf.run import store_filing

    f = conn.execute(
        """select f.id, f.company_id, f.fiscal_year, f.period_end::text, d.storage_key, c.name
           from filings f join filing_documents d on d.filing_id = f.id and d.role = 'main'
           join companies c on c.id = f.company_id where f.id = %s and d.mime_type = 'application/pdf'""",
        (filing_id,)).fetchone()
    codes = {r["code"] for r in conn.execute("select code from line_item_definitions").fetchall()}
    store_filing(conn, f, cfg, codes)


MIN_ASSETS_TO_REVENUE = 0.05  # total assets below 5 % of revenue points to a scale error (thousands vs millions)
MAX_ABS_EUR = 3e12 # the largest German balance sheets are about 1.3 trillion; more means a scale error (IONOS, )


MAX_SHARES = 1e10   # net income / EPS above 10 billion shares (Deutsche Telekom has 5): thousands read as millions (Elmos 2025: 17 billion)
MIN_SHARES = 1e5    # below 100,000 shares: millions read as thousands
MAX_YEAR_RATIO = 20  # revenue or total assets of two columns of one statement 20 times apart: one column misread
GATE_CODES = ("total_assets", "total_equity", "revenue", "operating_income", "net_income", "net_income_parent", "eps_basic")


def implausible(conn, filing_id) -> str | None:
    """Plausibility rules on top of the balance check: a balanced pair of wrong numbers must not pass."""
    rows = conn.execute(
        """select fiscal_year, line_item_code, value from financial_values
           where source_filing_id = %s and known_to is null and line_item_code = any(%s)""",
        (filing_id, list(GATE_CODES))).fetchall()
    by_year: dict[int, dict[str, float]] = {}
    for r in rows:
        by_year.setdefault(r["fiscal_year"], {})[r["line_item_code"]] = float(r["value"])
    return implausible_values(by_year)


def implausible_values(by_year: dict[int, dict[str, float]]) -> str | None:
    """The rules of implausible() on {year: {code: value}} (values in EUR, EPS in EUR per share)."""
    for code in ("revenue", "total_assets"):
        vals = [abs(v[code]) for v in by_year.values() if v.get(code)]
        if len(vals) >= 2 and max(vals) > MAX_YEAR_RATIO * min(vals):
            return f"{code} of the years {MAX_YEAR_RATIO} times apart (one column misread?)"
    for year, v in sorted(by_year.items()):
        rev, op, ni = v.get("revenue"), v.get("operating_income"), v.get("net_income")
        ta = v.get("total_assets")
        # a holding's operating result can exceed its small revenue; an operating company's cannot
        # ... nor can a property company's, unless revaluation gains carry both its operating result and its net income
        # (Grand City 2025: operating profit 603 on revenue 601, net income 588); a misread total of income lines
        # stands far above the net income (Nemetschek: 1,204 against 221)
        if rev and rev > 0 and op is not None and op > rev and (ta is None or rev >= 0.02 * ta) and not (ni is not None and ni >= 0.5 * op):
            return f"operating income above revenue in {year} (a total of income lines read as the operating result?)"
        if ta and ta > 0 and ni is not None and abs(ni) > ta:
            return f"net income above total assets in {year}"
        eps, earn = v.get("eps_basic"), v.get("net_income_parent", ni)
        if eps and abs(eps) >= 0.05 and earn and (earn > 0) == (eps > 0):
            shares = earn / eps
            if shares > MAX_SHARES or shares < MIN_SHARES:
                return f"net income / EPS implies {shares:,.0f} shares in {year} (unit of the statement misread?)"
    for year, v in sorted(by_year.items()):
        ta, eq, rev = v.get("total_assets"), v.get("total_equity"), v.get("revenue")
        if ta is not None and eq is not None and ta > 0 and eq > ta:
            return f"equity > total assets in {year}"
        if ta is not None and rev and rev > 0 and ta < MIN_ASSETS_TO_REVENUE * rev:
            return f"total assets < {MIN_ASSETS_TO_REVENUE:.0%} of revenue in {year} (scale?)"
        if max(abs(ta or 0), abs(rev or 0)) > MAX_ABS_EUR:
            return f"total assets or revenue above {MAX_ABS_EUR:.0e} in {year} (thousands read as millions?)"
    # Few mapped balance-sheet lines is not a rejection reason: insurers and banks (Allianz, Munich Re) balance
    # correctly but map only a handful of lines to the industrial schema. Coverage is reported, not gated.
    return None


STATEMENT_KEYS = ("IS", "CI", "BS", "CF", "fiscal_year_end", "template", "halves", "single_entity")


def variants(cfg: dict) -> list[dict]:
    """Other readings of the same pages, tried before a map is rejected: the position-based column parser
    (side-by-side balance sheets, navigation sidebars, note columns), the line parser, and the balance sheet
    continued on the next page. These are the variants that rescued E.ON, RWE and Porsche SE (2026-11-30)."""
    base = {k: v for k, v in cfg.items() if k in STATEMENT_KEYS}
    taken = {p for k in ("IS", "CI", "CF") for p in base.get(k, [])}
    out: list[dict] = []
    for parser in ("columns", "lines", "auto"):
        for extend in (False, True):
            v = {**base, "parser": parser}
            if extend:
                nxt = base["BS"][-1] + 1
                if nxt in taken or nxt in base["BS"]:
                    continue
                v["BS"] = base["BS"] + [nxt]
            same = parser == cfg.get("parser", "auto") and v["BS"] == cfg.get("BS")
            if not same and v not in out:
                out.append(v)
    return out


def pdf_alternative(storage_key: str, cfg: dict) -> dict | None:
    """The PDF text layer's reading of the statement pages, when it differs from the map's. The Markdown can score
    management-report tables highest (Aroundtown 2025: EPRA tables on pages 185 and 187; the PDF text layer puts the
    statements on pages 206 to 212). Tried before a map is rejected."""
    from app.financials_pdf.locate import locate_pdf

    path = OBJECTS / storage_key
    if not path.exists():
        return None
    try:
        found = locate_pdf(path)
    except Exception:  # an unreadable PDF has no alternative reading
        return None
    if not {"IS", "BS"} <= set(found) or all(found.get(s) == cfg.get(s) for s in ("IS", "BS")):
        return None
    return {**{k: v for k, v in found.items() if k in STATEMENT_KEYS}, "parser": "auto"}


def halves_alternative(storage_key: str, cfg: dict) -> dict | None:
    """The half-page reading of a report printed as spreads (Hypoport 2025: income statement and balance sheet side
    by side on one PDF page, read as one page they mix). Tried before a map is rejected."""
    from app.financials_pdf.locate import locate_halves

    path = OBJECTS / storage_key
    if cfg.get("halves") or not path.exists():
        return None
    try:
        found = locate_halves(path)
    except Exception:  # an unreadable PDF has no alternative reading
        return None
    if not {"IS", "BS"} <= set(found):
        return None
    return {**{k: v for k, v in found.items() if k in STATEMENT_KEYS}, "parser": "auto"}


def gate_reason(conn, filing_id) -> str | None:
    """Acceptance gate: None if the filing's current values pass, else the reason."""
    def n(sql: str) -> int:
        return conn.execute(sql, (filing_id,)).fetchone()["n"]
    total = n("select count(*) as n from financial_values where source_filing_id = %s and known_to is null")
    bad = n("""select count(*) as n from financial_values where source_filing_id = %s and known_to is null
               and 'bs_not_balanced' = any(qc_flags)""")
    is_vals = n("""select count(*) as n from financial_values where source_filing_id = %s and known_to is null
                   and line_item_code in (select code from line_item_definitions where statement = 'IS')""")
    # balance check run and passed: total assets without bs_not_balanced and a counterpart to compare with (app.qc;
    # not qc_status, which another step's flag, e.g. yoy_jump, may set to 'flagged')
    bs_ok = n("""select count(*) as n from financial_values a where a.source_filing_id = %s and a.known_to is null
                 and a.line_item_code = 'total_assets' and not ('bs_not_balanced' = any(a.qc_flags))
                 and (select count(distinct t.line_item_code) filter (where t.line_item_code = 'total_equity_and_liabilities') * 2
                             + count(distinct t.line_item_code) filter (where t.line_item_code in ('total_liabilities', 'total_equity'))
                      from financial_values t
                      where t.company_id = a.company_id and t.fiscal_year = a.fiscal_year and t.fiscal_period = a.fiscal_period
                        and t.consolidation = a.consolidation and t.known_to is null) >= 2""")
    if total == 0:
        return "no values"
    if bad > 0:
        return "balance check failed"
    if is_vals == 0:
        return "no income-statement values"
    if bs_ok == 0:
        return "balance check not run (no total assets or equity and liabilities)"
    odd = implausible(conn, filing_id) or repeated_year(conn, filing_id) or other_unit(conn, filing_id)
    if odd:
        return f"implausible: {odd}"
    from app.financials_pdf.textread import columns_swapped, parent_accounts
    if why := half_year(conn, filing_id):
        return why
    if parent_accounts(conn, filing_id):
        return "the parent company's own accounts, not the group's"
    if old := no_own_year(conn, filing_id):
        return old
    return columns_swapped(conn, filing_id)


def half_year(conn, filing_id) -> str | None:
    """A half-year report filed as an annual one (KWS 2021)."""
    from app.financials_pdf.report_year import interim
    t = conn.execute("select storage_key from filing_texts where filing_id = %s and is_current limit 1", (filing_id,)).fetchone()
    try:
        why = interim(read_text(t["storage_key"])) if t else None
    except OSError:
        why = None
    return f"no annual report ({why})" if why else None


def no_own_year(conn, filing_id) -> str | None:
    """A statement of the report has columns, but none of the report's own year or later: the start of a period was read as
    its year (Deutsche Beteiligungs AG 2022: "1 Oct 2021 to 30 Sep 2022")."""
    rows = conn.execute(
        """select r.statement, max(left(k, 4)::int) as last, f.fiscal_year as fy from statement_roles r join filings f on f.id = r.filing_id
           join statement_lines l on l.role_id = r.id, jsonb_object_keys(l."values") k
           where r.filing_id = %s and r.source = 'pdf' and r.statement in ('IS', 'BS') and f.fiscal_year is not null
           group by r.statement, f.fiscal_year""", (filing_id,)).fetchall()
    bad = [r["statement"] for r in rows if r["last"] < r["fy"]]
    return f"no column of the report's own year in {', '.join(sorted(bad))}" if bad else None


UNIT_JUMP = 100


def other_unit(conn, filing_id) -> str | None:
    """Revenue or total assets 100 times or more above or below the company's other reports: the unit was misread (OHB 2024 and
    2025, "EUR 000": thousands read as millions). Only against two or more values of reports that agree with each other."""
    for code in ("revenue", "total_assets"):
        rows = conn.execute(
            """select v.value::float8 as value, v.source_filing_id = %s as own from financial_values v
               where v.company_id = (select company_id from filings where id = %s) and v.line_item_code = %s and v.fiscal_period = 'FY'
                 and v.consolidation = 'consolidated' and v.known_to is null and v.value > 0""", (filing_id, filing_id, code)).fetchall()
        own, others = [r["value"] for r in rows if r["own"]], sorted(r["value"] for r in rows if not r["own"])
        # the years of other reports that lie together; a second misread report does not count
        base = [x for x in others if x < UNIT_JUMP * others[0]]
        if own and len(base) >= 2 and (min(own) > UNIT_JUMP * max(base) or max(own) * UNIT_JUMP < min(base)):
            return f"{code} {UNIT_JUMP} times or more from the company's other reports (unit misread?)"
    return None


def repeated_year(conn, filing_id) -> str | None:
    """Two key figures or more of the report's own year are the figures another report gives for the year before: the prior
    year's column was read (adidas 2023, CTS Eventim 2023, thyssenkrupp 2022: a change or footnote column took its place)."""
    rows = conn.execute(
        """select v.line_item_code as code, v.fiscal_year as fy from financial_values v join filings f on f.id = v.source_filing_id and f.fiscal_year = v.fiscal_year
           join financial_values p on p.company_id = v.company_id and p.line_item_code = v.line_item_code and p.fiscal_year = v.fiscal_year - 1
             and p.fiscal_period = 'FY' and p.consolidation = v.consolidation and p.known_to is null and p.source_filing_id <> v.source_filing_id
             and p.source_filing_id in (select id from filings where fiscal_year = p.fiscal_year)
           where v.source_filing_id = %s and v.known_to is null and v.fiscal_period = 'FY' and v.line_item_code = any(%s)
             and abs(v.value) > 1e6 and abs(v.value - p.value) <= 1e-4 * abs(v.value)""",
        (filing_id, ["revenue", "gross_profit", "operating_income", "profit_before_tax", "net_income", "total_assets", "total_equity"])).fetchall()
    return f"{', '.join(sorted(r['code'] for r in rows))} of {rows[0]['fy']} repeat the year before" if len(rows) >= 2 else None


def auto_keys() -> list[str]:
    """Every automatic page map that is not rejected. The gate is applied to all of them after each extraction, so a
    rule added later also reaches maps accepted before it (E.ON, Elmos and Nemetschek, 2026-12-01)."""
    from app.financials_pdf import pagemaps
    return [k for k, v in pagemaps.load().items() if isinstance(v, dict) and v.get("auto") and not v.get("rejected")]


def second_look(conn, pages: dict, failed: list[tuple]) -> None:
    """A report stored twice (PATRIZIA 2025): each copy was judged while the other held part of its values, and both failed.
    Now that their values are gone, every map rejected in this run is read once more with its own pages."""
    for key, row in failed:
        reason = pages[key].pop("rejected")
        try:
            restore(conn, row["id"], pages[key])
            ok = gate_reason(conn, row["id"]) is None
        except Exception:
            ok = False
        if ok:
            conn.commit()
            print(f"  {row['name']}: auto page map accepted on the second look")
        else:
            conn.rollback()
            pages[key]["rejected"] = reason


def reject_failed(added: list[str], recheck: list[str] = (), company_id=None) -> None:
    """Acceptance gate for auto page maps: the balance check must run and pass (total assets = total equity and
    liabilities, ±0.5 %), the income statement must give values and the plausibility rules must hold. A map that
    fails is re-read with the variants above before it is rejected and its values removed."""
    keys = list(dict.fromkeys([*added, *recheck]))  # new maps first, then the maps accepted on earlier runs
    if not keys:
        return
    from app.financials_pdf import pagemaps
    pages = pagemaps.load()
    failed: list[tuple] = []
    with connect() as conn:
        for n_done, key in enumerate(keys):
            if n_done and n_done % 10 == 0:
                pagemaps.save(pages)  # progress survives a job timeout: the next run does not start over
            row = conn.execute(
                """select f.id, f.status_detail, c.name, d.storage_key from filings f join filing_documents d on d.filing_id = f.id
                   join filing_types t on t.id = f.filing_type_id join companies c on c.id = f.company_id
                   where d.storage_key like %s and t.code = 'AR' limit 1""",
                (f"%/{key}%",)).fetchone()
            if not row:
                continue
            is_new = bool(pages[key].pop("pending", None))
            if is_new:  # a new map is read here: its values become visible only if they pass
                try:
                    restore(conn, row["id"], pages[key])
                except Exception as e:
                    conn.rollback()
                    print(f"  {row['name']}: new page map failed to read ({e.__class__.__name__})")
            reason = gate_reason(conn, row["id"])
            if reason and not is_new:
                # the report may be stored twice: values of this copy were replaced by the other copy's, which failed
                # (PATRIZIA 2025); the map is judged on its own reading, not on what was left of it
                try:
                    restore(conn, row["id"], pages[key])
                    reason = gate_reason(conn, row["id"])
                except Exception as e:
                    conn.rollback()
                    print(f"  {row['name']}: page map failed to read ({e.__class__.__name__})")
            if reason:
                # nothing of a failed reading is kept, and no row stays locked while the PDF is searched for other pages
                # (minutes per report): each reading below is a short transaction of its own
                conn.rollback()
                readings = variants(pages[key])
                if alt := pdf_alternative(row["storage_key"], pages[key]):
                    readings += [alt] + [v for v in variants(alt) if v not in readings]
                if half := halves_alternative(row["storage_key"], pages[key]):
                    readings += [half] + [v for v in variants(half) if v not in readings]
                for v in readings:
                    try:
                        restore(conn, row["id"], v)
                    except Exception as e:  # a variant that cannot be read is just not the answer
                        conn.rollback()
                        print(f"  {row['name']}: variant {v.get('parser')} IS {v.get('IS')} BS {v.get('BS')} failed to read ({e.__class__.__name__})")
                        continue
                    if gate_reason(conn, row["id"]) is None:
                        meta = {k: pages[key][k] for k in ("auto", "locator", "company", "previous") if k in pages[key]}
                        pages[key] = {**v, **meta, "variant": f"parser={v['parser']}, IS={v['IS']}, BS={v['BS']} (first reading: {reason})"}
                        reason = None
                        print(f"  {row['name']}: accepted with parser={v['parser']}, IS={v['IS']}, BS={v['BS']}")
                        break
                    conn.rollback()
            if reason:
                conn.execute("update financial_values set known_to = now() where source_filing_id = %s and known_to is null", (row["id"],))
                prev = pages[key].pop("previous", None)
                if prev:  # a challenged map keeps its accepted predecessor
                    restore(conn, row["id"], prev)
                    pages[key] = {**prev, "locator": pages[key]["locator"],
                                  "challenge": f"{ {s: pages[key].get(s) for s in ('IS', 'BS', 'CF')} } rejected: {reason}"}
                    print(f"  {row['name']}: challenger rejected ({reason}), previous page map restored")
                    conn.commit()
                    continue
                pages[key]["rejected"] = reason
                failed.append((key, row))
                # its statements are no as-reported view, nor evidence of earlier versions (app.analysis.fair_value)
                conn.execute("delete from statement_roles where filing_id = %s and source = 'pdf'", (row["id"],))
                print(f"  {row['name']}: auto page map rejected ({pages[key]['rejected']})")
            else:
                if "previous" in pages[key]:
                    pages[key]["replaced"] = pages[key].pop("previous")  # kept for the audit trail
                total = conn.execute("select count(*) as n from financial_values where source_filing_id = %s and known_to is null",
                                     (row["id"],)).fetchone()["n"]
                if key in added:  # maps accepted on an earlier run pass quietly
                    print(f"  {row['name']}: auto page map accepted ({total} values)")
            conn.commit()
        second_look(conn, pages, failed)
        from app import plausible
        for r in plausible.apply(conn, company_id):
            print(f"  withheld: {r['slug']} {r['fy']} {r['code']} {r['value']:,.0f} ({r['why']}; the report does not confirm it)")
        conn.commit()
    pagemaps.save(pages)


def company_keys(slug: str) -> tuple[str | None, str | None, list[str]]:
    """(id, LEI, page-map keys of its annual reports) of one company."""
    with connect() as conn:
        c = conn.execute("select id::text, lei from companies where slug = %s and merged_into_id is null", (slug,)).fetchone()
        if not c:
            return None, None, []
        keys = [Path(r["k"]).name[:12] for r in conn.execute(
            """select d.storage_key as k from filings f join filing_documents d on d.filing_id = f.id and d.role = 'main'
               join filing_types t on t.id = f.filing_type_id and t.code = 'AR' where f.company_id = %s""", (c["id"],)).fetchall()]
    return c["id"], c["lei"], keys


def one_company(slug: str, src: str) -> int:
    """The same steps for one company (app.company_load): minutes instead of an hour. The page maps are shared, so the reading
    waits for a full run that holds them; download and text conversion do not."""
    cid, lei, _ = company_keys(slug)
    if not cid:
        print(f"no company {slug}")
        return 1
    if lei:
        run("-m", "app.ingest_ir", "--sources", src, "--lei", lei)
    run("-m", "app.convert_pdf", "--company", slug)
    with job_lock("financials_pdf"):
        added = auto_locate(slug)
        run("-m", "app.financials_pdf.run", "--company", slug)
        run("-m", "app.financials_pdf.report_year", "--apply", "--company", slug)
        run("-m", "app.financials_pdf.run", "--company", slug)
        mine = set(company_keys(slug)[2])
        reject_failed(added, recheck=[k for k in auto_keys() if k in mine], company_id=cid)
        run("-m", "app.financials_pdf.textread", "--apply", "--slug", slug)
    with connect() as conn:
        n = conn.execute("select count(*) as n, max(fiscal_year) as y from financial_values where company_id = %s and known_to is null", (cid,)).fetchone()
    print(f"{n['n']} figures, newest year {n['y']}")
    return 0


def main() -> None:
    src = sys.argv[sys.argv.index("--sources") + 1] if "--sources" in sys.argv else "app/ir_sources_de_index.json"
    if "--company" in sys.argv:
        sys.exit(one_company(sys.argv[sys.argv.index("--company") + 1], src))
    with job_lock("ir"):
        run("-m", "app.ingest_ir", "--sources", src)
    with job_lock("pdf"):
        run("-m", "app.convert_pdf")
    with job_lock("financials_pdf"):  # page maps, extraction and the acceptance gate as one step
        added = auto_locate()
        run("-m", "app.financials_pdf.run")
        run("-m", "app.financials_pdf.report_year", "--apply")  # reports without a fiscal year, or under a wrong one
        run("-m", "app.financials_pdf.run")  # reads only those again
        reject_failed(added, recheck=auto_keys())
        run("-m", "app.financials_pdf.textread", "--apply")  # figures the table reading missed, from the report text
    with job_lock("embed"):
        run("-m", "app.embed")


if __name__ == "__main__":
    main()
