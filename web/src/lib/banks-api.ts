/* Bank supervision metrics (EBA transparency exercise, FDIC call reports) and disclosed customers/suppliers. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { fixed } from '#/lib/format'
import { currentLang, numLocale, scale, type T, tr, apiFetch } from '#/lib/i18n'

export interface BankMetric { metric: string; label: string; value: number; unit: 'ratio' | 'eur_m' | 'usd_k'; ref_date: string }
export interface BankEntity {
  source: 'eba' | 'fdic'; entity_id: string; entity_name: string; lei: string | null; holding_name: string | null
  match_method: string | null; source_url: string; licence: string; ref_date: string; metrics: BankMetric[]
  history: Record<string, [string, number][]>
}
export interface Prudential { company: { id: string; slug: string; name: string }; entities: BankEntity[]; note: string }
export interface BankRow {
  source: 'eba' | 'fdic'; entity_id: string; entity_name: string; lei: string | null
  company: { id: string; slug: string; name: string } | null; ref_date: string
  metrics: Record<string, number>; units: Record<string, string>
}
export interface BankList { total: number; items: BankRow[]; note: string; licences: Record<string, string> }

export interface SupplyEdge {
  relation: 'customer' | 'supplier'; direction: 'disclosed' | 'named_by'; counterparty_name: string | null
  counterparty: { id: string; slug: string; name: string } | null; match_confidence: number | null
  share: number | null; share_basis: string | null; fiscal_year: number | null
  filing: { id: string; title: string | null; released_at: string | null }; page: number | null; char_offset: number | null
  sentence: string; method: string
}
export interface SupplyChain { company: { id: string; slug: string; name: string }; years: number[]; edges: SupplyEdge[]; note: string }

export class HttpError extends Error { constructor(public status: number) { super(String(status)) } }

async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new HttpError(res.status)
  return res.json() as Promise<T>
}
const noRetry404 = (n: number, e: unknown) => !(e instanceof HttpError && e.status === 404) && n < 2

export const qBanks = {
  prudential: (key: string) => queryOptions({
    queryKey: ['prudential', key], queryFn: () => getJson<Prudential>(`/v1/companies/${encodeURIComponent(key)}/prudential`),
    retry: noRetry404, staleTime: 300_000, enabled: !!key,
  }),
  list: (q = '', source = '', offset = 0) => queryOptions({
    queryKey: ['banks', q, source, offset],
    queryFn: () => getJson<BankList>(`/v1/banks?limit=50&offset=${offset}${q ? `&q=${encodeURIComponent(q)}` : ''}${source ? `&source=${source}` : ''}`),
    staleTime: 300_000,
  }),
  compare: (companies: string[]) => queryOptions({
    queryKey: ['banks-compare', companies.join(',')],
    queryFn: () => getJson<BankList>(`/v1/banks/compare?${companies.map((c) => `company=${encodeURIComponent(c)}`).join('&')}`),
    enabled: companies.length > 0, retry: noRetry404,
  }),
  supplyChain: (key: string) => queryOptions({
    queryKey: ['supply-chain', key], queryFn: () => getJson<SupplyChain>(`/v1/companies/${encodeURIComponent(key)}/supply-chain`),
    retry: noRetry404, staleTime: 300_000, enabled: !!key,
  }),
}

export const pct = (v: number | null | undefined, d = 1) => (v == null ? '–' : `${fixed(v * 100, d)}%`)

/** EUR million or USD thousand as a short amount ("€1.29 tn", "$4.09 tn"; German "1,29 Bio. €"). */
export function amount(v: number | null | undefined, unit: string | undefined): string {
  if (v == null || !unit) return '–'
  const base = unit === 'eur_m' ? v * 1e6 : unit === 'usd_k' ? v * 1e3 : v
  const sym = unit === 'eur_m' ? '€' : unit === 'usd_k' ? '$' : ''
  const abs = Math.abs(base)
  const [div, suf] = abs >= 1e12 ? [1e12, scale('tn')] : abs >= 1e9 ? [1e9, scale('bn')] : [1e6, scale('m')]
  const n = (base / div).toLocaleString(numLocale(), { maximumFractionDigits: 2 })
  return currentLang() === 'de' ? `${n}\u00a0${suf}${sym ? `\u00a0${sym}` : ''}` : `${sym}${n} ${suf}`
}

/** Name of a supervisory source in the site language (t from useT in a component). */
export const sourceLabel = (t: T): Record<string, string> => ({
  eba: t('EBA transparency exercise', 'EBA-Transparenzübung'), fdic: t('FDIC call report', 'FDIC Call Report'),
})
/** The same, in this tab's language at the moment it is read (for code without t). */
export const SOURCE_LABEL: Record<string, string> = {
  get eba() { return sourceLabel(tr).eba },
  get fdic() { return sourceLabel(tr).fdic },
}
