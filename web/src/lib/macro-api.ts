/** Macro API. Server: app/routers/macro.py. Method and sources: */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { currentLang, numLocale, apiFetch } from '#/lib/i18n'

export class MacroApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new MacroApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

const noRetry404 = (n: number, e: unknown) => !(e instanceof MacroApiError && e.status === 404) && n < 2

export interface MacroRef {
  id: string; label: string; unit: string; frequency: string; source: string; source_key: string; source_url: string; licence: string
  country: string | null; indicator: string | null; is_derived: boolean; projection_from: string | null; notes: string | null
  latest_period: string | null; latest_value: number | null; previous_period: string | null; previous_value: number | null
  observations_count: number; updated_at: string | null
}
export interface MacroData extends MacroRef { observations: [string, number][] }
export interface MacroCountry { code: string; name: string; iso3: string | null; region: string; groups: string[]; series: number; indicators: string[]; headline: Record<string, MacroRef> }
export interface MacroIndicator { code: string; label: string; unit: string; category: string; category_label?: string; description: string; source_priority: string[]; countries: string[] }
export interface CountryIndicator { indicator: MacroIndicator; headline: MacroData; inherited_from: string | null; change: number | null; change_kind: 'pp' | 'pct' | null; alternatives: MacroRef[] }
export interface CountryPage { country: MacroCountry; indicators: CountryIndicator[]; other_series: MacroRef[]; sources: { source: string; licence: string; series: number }[] }
export interface Compare { indicator: MacroIndicator; start: string | null; series: MacroData[]; missing: string[] }
export interface MacroSource { key: string; name: string; url: string; licence: string; series: number }

export const compareUrl = (p: { indicator: string; countries: string[]; start?: string; source?: string }, format: 'json' | 'csv' = 'json') => {
  const q = new URLSearchParams({ indicator: p.indicator, countries: p.countries.join(','), format })
  if (p.start) q.set('start', p.start)
  if (p.source) q.set('source', p.source)
  return `/v1/macro/compare?${q}`
}
export const seriesCsvUrl = (id: string, start?: string) => `${API_URL}/v1/macro/series/${encodeURIComponent(id)}?format=csv${start ? `&start=${start}` : ''}`

export const qmc = {
  countries: () => queryOptions({ queryKey: ['macro-countries'], queryFn: () => get<MacroCountry[]>('/v1/macro/countries'), staleTime: 600_000 }),
  indicators: () => queryOptions({ queryKey: ['macro-indicators'], queryFn: () => get<MacroIndicator[]>('/v1/macro/indicators'), staleTime: 600_000 }),
  sources: () => queryOptions({ queryKey: ['macro-sources'], queryFn: () => get<MacroSource[]>('/v1/macro/sources'), staleTime: 600_000 }),
  country: (code: string, start?: string) =>
    queryOptions({ queryKey: ['macro-country', code, start ?? ''], queryFn: () => get<CountryPage>(`/v1/macro/country/${code}${start ? `?start=${start}` : ''}`), retry: noRetry404, staleTime: 600_000 }),
  compare: (p: { indicator: string; countries: string[]; start?: string; source?: string }) =>
    queryOptions({ queryKey: ['macro-compare', compareUrl(p)], queryFn: () => get<Compare>(compareUrl(p)), enabled: p.countries.length > 0, staleTime: 600_000 }),
  series: (id: string, start?: string) =>
    queryOptions({ queryKey: ['macro-series', id, start ?? ''], queryFn: () => get<MacroData>(`/v1/macro/series/${encodeURIComponent(id)}${start ? `?start=${start}` : ''}`), staleTime: 600_000 }),
}

/** Number formatting shared by tiles, tooltips and tables. */
export function fmtValue(v: number | null | undefined, unit: string): string {
  if (v === null || v === undefined) return '—'
  const abs = Math.abs(v)
  const digits = abs >= 1000 ? 0 : abs >= 100 ? 1 : 2
  const n = v.toLocaleString(numLocale(), { maximumFractionDigits: digits, minimumFractionDigits: unit.startsWith('%') ? 1 : 0 })
  if (unit === '%') return `${n}%`
  if (unit === '% of GDP') return `${n}% of GDP`
  return `${n} ${unit}`
}

/** "2026-07-01" + quarterly -> "Q3 2026"; monthly -> "Jul 2026"; annual -> "2025"; daily -> "7 Nov 2026". */
export function fmtPeriod(p: string | null | undefined, frequency: string): string {
  if (!p) return '—'
  const [y, m, d] = p.split('-').map(Number)
  if (frequency === 'annual') return String(y)
  if (frequency === 'quarterly') return `Q${Math.floor((m - 1) / 3) + 1} ${y}`
  const month = new Date(Date.UTC(y, m - 1, 1)).toLocaleString(numLocale(), { month: 'short', timeZone: 'UTC' })
  return frequency === 'monthly' ? `${month} ${y}` : currentLang() === 'de' ? `${d}. ${month} ${y}` : `${d} ${month} ${y}`
}
