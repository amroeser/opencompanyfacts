/* Market overview: breadth, sector returns and the reporting week per index. Backend: app/routers/market_overview.py */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export interface BreadthDay {
  date: string; members: number; with_price: number; advancers: number; decliners: number; unchanged: number
  advancers_share: number | null; decliners_share: number | null; above_50: number; with_50: number; above_50_share: number | null
  above_200: number; with_200: number; above_200_share: number | null; new_highs: number; new_lows: number; with_52w: number
}
export interface BreadthIndex extends BreadthDay { index: string; name: string; region: string }
export interface BreadthAll { indices: BreadthIndex[]; method: string }
export interface Breadth { index: string; name: string; latest: BreadthDay | null; history: BreadthDay[] | null; method: string }

export type Period = '1d' | '1w' | '1m' | 'ytd' | '1y'
export const PERIODS: Period[] = ['1d', '1w', '1m', 'ytd', '1y']
export interface SectorCompany { company_id: string; slug: string; name: string; return: number | null; cap_eur: number | null }
export interface SectorReturn {
  code: string; name: string; members: number; with_return: number; return_equal: number | null; return_cap: number | null
  cap_members: number; cap_eur: number | null; advancers: number; decliners: number
}
export interface Sectors {
  index: string | null; name: string | null; period: Period; period_label?: string; as_of: string | null; base_date: string | null
  total: SectorReturn | null; sectors: (SectorReturn & { companies: SectorCompany[] })[]; periods: Period[]; method: string
}

export interface ReportItem {
  company_id: string; slug: string; name: string; country_code: string | null; indices: string[]; date: string
  status: 'reported' | 'expected'; report_kind: string; label: string; filing_id: string | null; title: string | null
  period_end: string | null; window_start: string | null; window_end: string | null; method: string | null
  move: { date: string; return: number | null; excess_return: number | null; benchmark: string | null } | null
}
export interface Reports { index: string | null; from: string; to: string; items: ReportItem[]; total: number; note: string }

class NotFound extends Error {}

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (r.status === 404) throw new NotFound('404')
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}
const retry = (n: number, e: unknown) => !(e instanceof NotFound) && n < 2

export const qmo = {
  breadthAll: () => queryOptions({ queryKey: ['market-breadth'], queryFn: () => get<BreadthAll>('/v1/market/breadth'), retry, staleTime: 300_000 }),
  breadth: (index: string) =>
    queryOptions({ queryKey: ['market-breadth', index], queryFn: () => get<Breadth>(`/v1/market/breadth?index=${encodeURIComponent(index)}&history=1&days=365`), retry, staleTime: 300_000 }),
  sectors: (index: string, period: Period) =>
    queryOptions({ queryKey: ['market-sectors', index, period], queryFn: () => get<Sectors>(`/v1/market/sectors?index=${encodeURIComponent(index)}&period=${period}`), retry, staleTime: 300_000,
      placeholderData: (p) => p }),   // the previous period stays until the next one is there (no flicker)
  reports: (index?: string) =>
    queryOptions({ queryKey: ['market-reports', index], queryFn: () => get<Reports>(`/v1/market/reports${index ? `?index=${encodeURIComponent(index)}` : ''}`), retry, staleTime: 300_000 }),
}
