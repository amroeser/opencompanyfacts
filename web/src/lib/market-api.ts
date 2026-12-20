/** Market-data API (13F holders, managers, insiders, dividends, calendar, macro). Server: app/routers/market.py */
import { keepPreviousData, queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export class MarketApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new MarketApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

const noRetry404 = (n: number, e: unknown) => !(e instanceof MarketApiError && e.status === 404) && n < 2

export interface SourceRef { name: string; url: string; licence: string }
export interface Holder { manager_cik: string; manager_name: string; is_curated: boolean; value_usd: number; shares: number | null; share_of_13f_value: number | null; change_shares: number | null }
export interface Holders { period_end: string | null; holders_total: number | null; value_total_usd: number | null; items: Holder[]; match_methods: Record<string, number>; source: SourceRef; note: string }
export interface Position { cusip: string; issuer_name: string; title_of_class: string | null; put_call: string | null; value_usd: number; shares: number | null; weight: number; company_slug: string | null; company_name: string | null; previous_shares: number | null; change: string | null }
export interface Manager { cik: string; name: string; name_as_filed?: string | null; is_curated: boolean; period_end: string | null; previous_period_end: string | null; total_value_usd: number; positions: Position[]; exited: Position[]; positions_total?: number; exited_total?: number; options_value_usd?: number; source: SourceRef }
export interface ManagerRef { cik: string; name: string; name_as_filed?: string | null; period_end: string | null; total_value_usd: number | null; positions: number }
export interface InsiderTx { person_name: string; relationship: string | null; form: string; filed_on: string | null; transaction_date: string | null; transaction_code: string | null; code_label: string | null; security_title: string | null; shares: number | null; price: number | null; value: number | null; acquired_disposed: string | null; shares_after: number | null; is_derivative: boolean; accession: string; filing_url: string }
export interface Insiders { items: InsiderTx[]; total: number; source: SourceRef; note: string }
export interface DivPoint { value: number; currency: string | null; source_filing_id: string; concept: string; period_end: string; method?: string }
export interface DivYear { fiscal_year: number; dividend_for_year: DivPoint | null; dividend_paid_in_year: DivPoint | null; eps_basic: number | null; payout_ratio: number | null }
export interface Dividends { years: DivYear[]; dividend_cagr: number | null; cagr_span: [number, number] | null; possible_split_year: number | null; note: string }
export interface CalendarItem { company_id: string; company_slug: string; company_name: string; country_code: string | null; report_kind: string; period_end: string; expected_date: string; window_start: string | null; window_end: string | null; legal_deadline: string | null; method: string; basis: { lags_days?: number[]; median_lag_days?: number | null; n?: number; deadline_rule?: string } }
export interface MacroSeries { id: string; label: string; unit: string; frequency: string; source: string; source_url: string; licence: string; observations: [string, number][] }

export const qm = {
  holders: (id: string) => queryOptions({ queryKey: ['holders', id], queryFn: () => get<Holders>(`/v1/companies/${id}/holders?limit=25`), retry: noRetry404 }),
  insiders: (id: string, code?: string) =>
    queryOptions({ queryKey: ['insiders', id, code ?? ''], queryFn: () => get<Insiders>(`/v1/companies/${id}/insiders?limit=100${code ? `&code=${code}` : ''}`), retry: noRetry404 }),
  dividends: (id: string) => queryOptions({ queryKey: ['dividends', id], queryFn: () => get<Dividends>(`/v1/companies/${id}/dividends-history`), retry: noRetry404 }),
  manager: (cik: string, limit = 200) => queryOptions({ queryKey: ['manager', cik, limit], queryFn: () => get<Manager>(`/v1/managers/${cik}?limit=${limit}`), retry: noRetry404, placeholderData: keepPreviousData }),
  managers: () => queryOptions({ queryKey: ['managers'], queryFn: () => get<ManagerRef[]>('/v1/managers'), staleTime: 300_000 }),
  calendar: (p: { from?: string; to?: string; country?: string; kind?: string; q?: string }, limit = 500) => {
    const qs = new URLSearchParams(Object.entries(p).filter(([, v]) => v) as [string, string][]).toString()
    return queryOptions({ queryKey: ['calendar', limit, qs], queryFn: () => get<CalendarItem[]>(`/v1/calendar?limit=${limit}${qs ? `&${qs}` : ''}`) })
  },
  calendarCountries: () => queryOptions({ queryKey: ['calendar-countries'], queryFn: () => get<Record<string, number>>('/v1/calendar/countries'), staleTime: 600_000 }),
  macro: (start?: string) => queryOptions({ queryKey: ['macro', start ?? ''], queryFn: () => get<MacroSeries[]>(`/v1/macro/series${start ? `?start=${start}` : ''}`), staleTime: 600_000 }),
}

export { num, usd } from '#/lib/format'
