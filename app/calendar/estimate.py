"""Expected next reporting dates per company: filing cadence + legal deadlines (estimates, never facts).

    .venv/bin/python -m app.calendar

Method per company and report kind (annual = type AR; interim = type IR):
  1. lag_i = release date − period end for the company's past reports of that kind (last 6)
  2. next period end = last period end + 12 months (annual) or + the median gap between interim period ends
  3. expected date = next period end + median lag; window = ± max(7 days, half the lag range)
  4. legal deadline:
       EU/EEA issuers (Transparency Directive): annual 4 months, half-year 3 months after period end
       US filers: 10-K 60 / 75 / 90 days and 10-Q 40 / 45 days by filer status; we do not store the status,
       so the top-500 by revenue are treated as large accelerated filers (60 / 40) and the rest as 90 / 45 (stated in `basis`)
     the expected date is capped at the legal deadline
Companies with fewer than 2 past reports of a kind get only the legal deadline (method 'legal-deadline').
"""
import statistics
from datetime import date, timedelta

from app.db import connect

EEA = set("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IS IT LI LT LU LV MT NL NO PL PT RO SE SI SK".split())


def add_months(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 + months, 12)
    y += d.year
    m += 1
    for day in (d.day, 30, 29, 28):
        try:
            return date(y, m, day)
        except ValueError:
            continue
    return date(y, m, 28)


def deadline(country: str | None, is_us: bool, large: bool, kind: str, period_end: date) -> tuple[date | None, str]:
    if is_us:
        days = (60 if large else 90) if kind == "annual" else (40 if large else 45)
        return period_end + timedelta(days=days), f"US SEC: {'10-K' if kind == 'annual' else '10-Q'} {days} days ({'large accelerated' if large else 'other'} filer assumed)"
    if country in EEA:
        months = 4 if kind == "annual" else 3
        return add_months(period_end, months), f"EU Transparency Directive: {months} months after period end"
    return None, "no deadline rule for this jurisdiction"


def year_end(pe: date, annual: date | None) -> bool:
    """Is this interim period the one that closes the fiscal year? Its figures come in the annual report (no 10-Q for Q4)."""
    if annual is None:
        return False
    return any(abs((pe - add_months(annual, 12 * k)).days) <= 20 for k in range(-1, 5))


def main() -> None:
    today = date.today()
    with connect() as conn:
        rows = conn.execute(
            """select f.company_id::text, t.code, f.period_end, f.released_at::date as released, c.country_code,
                      (c.cik is not null) as is_us, coalesce(m.revenue_rank <= 500, false) as large
               from filings f join filing_types t on t.id = f.filing_type_id join companies c on c.id = f.company_id
               left join sec_company_meta m on m.company_id = c.id
               where t.code in ('AR', 'IR') and f.period_end is not null and f.withdrawn_at is null and c.merged_into_id is null
                 and f.released_at::date >= f.period_end and f.released_at::date <= f.period_end + 400
               order by f.company_id, t.code, f.period_end""").fetchall()
        by: dict[tuple, list] = {}
        meta: dict[str, tuple] = {}
        for r in rows:
            by.setdefault((r["company_id"], "annual" if r["code"] == "AR" else "interim"), []).append((r["period_end"], r["released"]))
            # US rules only for US issuers (merged EU issuers also carry a CIK for their 20-F)
            meta[r["company_id"]] = (r["country_code"], r["is_us"] and r["country_code"] in (None, "US"), r["large"])
        out = []
        for (cid, kind), items in by.items():
            items = sorted(set(items))[-6:]
            country, is_us, large = meta[cid]
            last_pe = items[-1][0]
            if kind == "annual":
                step = 12
            else:
                gaps = [(b[0] - a[0]).days for a, b in zip(items, items[1:]) if (b[0] - a[0]).days > 60]
                step = 3 if gaps and statistics.median(gaps) < 135 else 6
            lags = [(rel - pe).days for pe, rel in items]
            next_pe = add_months(last_pe, step)
            annual = max((pe for pe, _ in by.get((cid, "annual"), [])), default=None) if kind == "interim" else None
            for _ in range(24):  # roll forward until the expected date is not in the past
                legal, rule = deadline(country, is_us, large, kind, next_pe)
                if len(lags) >= 2:
                    med = int(statistics.median(lags))
                    spread = max(7, (max(lags) - min(lags)) // 2)
                    expected = next_pe + timedelta(days=med)
                    method = "cadence-median"
                elif legal:
                    med, spread, expected, method = None, 14, legal, "legal-deadline"
                else:
                    expected = None
                    break
                if legal and expected > legal:
                    expected = legal
                if expected >= today and not year_end(next_pe, annual):
                    break
                next_pe = add_months(next_pe, step)
            if expected is None or expected < today or year_end(next_pe, annual):
                continue
            out.append((cid, "quarterly" if kind == "interim" and is_us else kind, next_pe, expected,
                        expected - timedelta(days=spread), min(expected + timedelta(days=spread), legal) if legal else expected + timedelta(days=spread),
                        legal, method, {"lags_days": lags, "median_lag_days": med, "n": len(lags), "deadline_rule": rule}))
        from psycopg.types.json import Jsonb
        with conn.cursor() as cur:
            cur.execute("delete from reporting_calendar")
            cur.executemany(
                """insert into reporting_calendar (company_id, report_kind, period_end, expected_date, window_start, window_end,
                       legal_deadline, method, basis) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   on conflict (company_id, report_kind, period_end) do nothing""",
                [(*o[:8], Jsonb(o[8])) for o in out])
        conn.commit()
    print(f"calendar estimates: {len(out)} (cadence {sum(1 for o in out if o[7] == 'cadence-median')}, deadline only {sum(1 for o in out if o[7] == 'legal-deadline')})")


if __name__ == "__main__":
    main()
