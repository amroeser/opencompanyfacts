/* Stock market indices. Backend: app/routers/indices.py */
import { currentLang, numLocale, scale, apiFetch } from '#/lib/i18n'
import { queryOptions } from '@tanstack/react-query'

import { API_URL, ApiError } from '#/lib/api'

export interface IndexLevel { date: string; close: number; change_1d_pct: number | null; change_ytd_pct: number | null; change_1y_pct: number | null }
export interface IndexSummary {
  code: string; name: string; region: string; currency: string | null; members: number; members_expected: number | null
  with_financials: number; source_name: string | null; source_url: string | null; source_licence: string | null
  members_as_of: string | null; level: IndexLevel | null
}
export interface Share { code: string | null; label: string; companies: number }
export interface CurrencyAggregate { currency: string; companies: number; revenue: number | null; net_income: number | null }
export interface IndexDetail extends IndexSummary {
  sectors: Share[]; countries: Share[]; aggregates: CurrencyAggregate[]; medians: Record<string, number | null>
  match_methods: Record<string, number>; notes: string[]
}
export interface IndexCompany {
  company_id: string; slug: string; name: string; name_as_listed: string; ticker: string | null; isin: string | null
  country_code: string | null; industry: string | null; oics_sector: string | null; logo_url: string | null
  match_method: string; match_confidence: number; fiscal_year: number | null; currency: string | null
  values: Record<string, number | null>
}
export interface IndexBar { date: string; open: number | null; high: number | null; low: number | null; close: number }
export interface IndexLevels { code: string; currency: string | null; provider: string | null; attribution: string | null; bars: IndexBar[] }

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

// an unknown index code answers 404: show "Index not found" at once instead of three retries behind skeletons
const retry = (n: number, e: unknown) => !(e instanceof ApiError && e.status === 404) && n < 2

export const qIdx = {
  list: () => queryOptions({ queryKey: ['indices'], queryFn: () => get<IndexSummary[]>('/v1/indices'), staleTime: 300_000, retry }),
  detail: (code: string) => queryOptions({ queryKey: ['index', code], queryFn: () => get<IndexDetail>(`/v1/indices/${code}`), staleTime: 300_000, retry }),
  companies: (code: string, sort: string, order: 'asc' | 'desc', q?: string) => {
    const qs = new URLSearchParams({ sort, order, limit: '600' })
    if (q) qs.set('q', q)
    return queryOptions({ queryKey: ['index-companies', code, qs.toString()], queryFn: () => get<{ total: number; items: IndexCompany[] }>(`/v1/indices/${code}/companies?${qs}`), placeholderData: (p) => p, retry })
  },
  levels: (code: string, from: string) => queryOptions({ queryKey: ['index-levels', code, from], queryFn: () => get<IndexLevels>(`/v1/indices/${code}/levels?from=${from}`), staleTime: 600_000, retry }),
}

/** Compact amount: 1.2T, 345B, 12M (no currency conversion). */
export function compact(v: number | null | undefined): string {
  if (v == null) return '—'
  const a = Math.abs(v)
  const [d, s]: [number, 'tn' | 'bn' | 'm' | 'k' | ''] = a >= 1e12 ? [1e12, 'tn'] : a >= 1e9 ? [1e9, 'bn'] : a >= 1e6 ? [1e6, 'm'] : a >= 1e3 ? [1e3, 'k'] : [1, '']
  const u = s === '' ? '' : currentLang() === 'de' ? `\u00a0${scale(s)}` : { tn: 'T', bn: 'B', m: 'M', k: 'K' }[s]
  return `${(v / d).toLocaleString(numLocale(), { maximumFractionDigits: a / d >= 100 ? 0 : 1 })}${u}`
}
export const pct = (v: number | null | undefined, digits = 1) => (v == null ? '—' : `${(v * 100).toLocaleString(numLocale(), { maximumFractionDigits: digits })} %`)
export const signedPct = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })} %`)
