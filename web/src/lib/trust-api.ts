/* Freshness, multiples history and index bulk downloads ( fix:* rows).
 * Backend: app/routers/trust.py, app/routers/bulk.py. Kept apart from lib/api.ts so parallel work does not collide. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export interface Freshness {
  company_id: string
  checked_at: string
  figures: {
    fiscal_year: number; period_end: string; filing_id: string; filing_title: string; source: string | null
    published: string; report_lag_days: number | null; age_days: number | null
  } | null
  latest_filing: {
    filing_id: string; title: string; type_code: string | null; source: string | null
    published: string; ingest_lag_days: number | null; age_days: number | null
  } | null
  prices_as_of: string | null
  stale: boolean
  notes: string[]
  /** prices in trading days of the company's exchange (app/freshness.py); null without stored prices */
  prices_freshness?: { as_of: string; mic: string | null; trading_days_behind: number; holiday_tolerance?: number; status: string; stale: boolean; max_trading_days?: number; expected: string } | null
  /** news against the company's reading rotation */
  news_freshness?: { last_run_at: string | null; newest: string | null; expected_hours?: number; status: string; stale: boolean } | null
}

export type DataHealthStatus = 'OK' | 'AGING' | 'FUTURE_DATED' | 'STALE' | 'CRITICAL' | 'EMPTY' | 'NOT_YET_RUN' | 'DISABLED'
export interface DataHealth {
  checked_at: string
  status: DataHealthStatus
  alarm: string[]
  notes: string[]
  datasets: {
    key: string; label: string; status: DataHealthStatus; status_text: string; note?: string
    fetch: { last_run_at: string | null; age_hours: number | null; expected_hours: number; ratio: number | null; status: string | null }
    content: {
      newest: string | null; age?: number; unit?: 'days' | 'trading_days'; max?: number; ratio: number | null; status: string | null
      /** rows dated after now (counted up to 1000), left out of newest */
      future?: number
      /** sessions forgiven for a holiday the exchange calendar cannot know yet (0 or 1) */
      holiday_tolerance?: number
    }
  }[]
  news_feeds: {
    available: boolean; counts: Record<string, number>; reasons?: Record<string, number>
    problems: { channel: string; kind: string | null; status: string; reason: string | null; slug: string; name: string; status_since: string | null }[]
  }
}

export interface MultiplePoint { date: string; price: number; fiscal_year: number; pe: number | null; pb: number | null; ev_ebitda: number | null }
export type MultiplesReason = 'no_prices' | 'no_figures' | 'missing_inputs' | 'implausible' | 'no_overlap' | null
export interface MultiplesHistory {
  currency: string | null; points: MultiplePoint[]; fiscal_years: number[]; exported: false; basis: string
  formulas: Record<'pe' | 'pb' | 'ev_ebitda', string>; notes: string[]; reason: MultiplesReason; skipped_weeks?: number
}

export interface BulkYear { fiscal_year: number; companies: number; reports: number; with_text: number; with_financials: number; redistributable: number }
export interface BulkSummary { index: string; name: string; members: number; years: BulkYear[]; local_research: boolean; max_zip_members: number; excluded: string[] }

class NotFound extends Error {}

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (r.status === 404) throw new NotFound('404')
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}
const retry = (n: number, e: unknown) => !(e instanceof NotFound) && n < 2

export const qt = {
  freshness: (id: string) =>
    queryOptions({ queryKey: ['freshness', id], queryFn: () => get<Freshness>(`/v1/companies/${id}/freshness`), retry, enabled: !!id, staleTime: 300_000 }),
  multiples: (id: string) =>
    queryOptions({ queryKey: ['multiples-history', id], queryFn: () => get<MultiplesHistory>(`/v1/companies/${id}/multiples-history`), retry, enabled: !!id, staleTime: 300_000 }),
  dataHealth: () =>
    queryOptions({ queryKey: ['data-health'], queryFn: () => get<DataHealth>('/v1/health/data'), retry, staleTime: 120_000 }),
  bulkSummary: (code: string) =>
    queryOptions({ queryKey: ['bulk-summary', code], queryFn: () => get<BulkSummary>(`/v1/indices/${encodeURIComponent(code)}/reports/summary`), retry, enabled: !!code, staleTime: 300_000 }),
}

export function bulkUrl(code: string, year: number, opts: { content?: 'manifest' | 'financials' | 'markdown' | 'all'; format?: 'zip' | 'csv'; issuerText?: boolean } = {}) {
  const p = new URLSearchParams({ fiscal_year: String(year), content: opts.content ?? 'all', format: opts.format ?? 'zip' })
  if (opts.issuerText) p.set('include_issuer_text', 'true')
  return `${API_URL}/v1/indices/${encodeURIComponent(code)}/reports?${p.toString()}`
}
