/** Fund look-through API (SEC Form N-PORT). Server: app/routers/k3.py, app/funds/lookthrough.py */
import { keepPreviousData, queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { tr, apiFetch } from '#/lib/i18n'
import { readByok } from '#/lib/valuation-api'

export class FundApiError extends Error {
  constructor(public status: number) { super(`${status}`) }
}

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new FundApiError(res.status)
  return res.json() as Promise<T>
}

export interface FundRef {
  id: string; name: string; registrant: string | null; series_id: string | null; report_date: string | null
  total_net_assets: number | null; is_etf: boolean; positions: number | null; top10_pct: number | null; effective_n: number | null
}
export interface Mix { code: string; label?: string; pct: number }
export interface TopIssuer { name: string; lei: string | null; cusip: string | null; asset: string; country: string; pct: number; value_usd: number; company_id: string | null; slug: string | null }
export interface LookThrough {
  id: string; name: string; registrant: string | null; series_id: string | null; report_date: string | null; total_net_assets: number | null; is_etf: boolean
  positions: number; issuers: number
  concentration: { top10_pct: number | null; hhi: number | null; effective_n: number | null }
  asset_classes: Mix[]; issuer_types: Mix[]; countries: Mix[]
  sectors: { of_equity_pct: number; covered_pct: number; coverage: number | null; rows: { code: string; name: string; pct: number; companies: number }[] }
  top: TopIssuer[]; source: string; note: string
  look_through?: null; why?: string
  /** the newest report of the same series (this one when it is the newest) */
  latest_id?: string
}
export interface Overlap {
  a: { id: string; name: string; known_pct: number }; b: { id: string; name: string; known_pct: number }
  overlap_pct: number; a_in_b_pct: number; common: number; top: { name: string; pct: number }[]; note: string
}

export interface ReturnStats {
  months: number; first?: string; last?: string; r_3m?: number | null; r_6m?: number | null; r_1y?: number | null; r_3y_ann?: number | null; r_5y_ann?: number | null
  r_all_ann?: number | null; vol_ann?: number | null; max_drawdown?: number; drawdown_from?: string | null; drawdown_to?: string | null; sharpe?: number | null
  beta?: number; alpha_ann?: number; r2?: number
}
export interface ShareClass {
  class_id: string; ticker: string | null; name: string | null; expense_ratio: number | null; max_sales_load: number | null; stats: ReturnStats
  series: { month: string; r: number }[]
}
export interface HistoryPoint {
  date: string; fund_id: string; net_assets: number | null; positions: number | null; top10_pct: number | null; effective_n: number | null
  equity_pct: number | null; matched_pct: number | null; asset_mix: Record<string, number>; country_mix: Record<string, number>
  sectors: Record<string, number>; issuer_mix: Record<string, number>; change_pct: number | null
}
export interface Peer { id: string; name: string; is_etf: boolean; total_net_assets: number | null; overlap_pct: number; common: number; r_1y: number | null; r_3y_ann: number | null; vol_ann: number | null }
export interface FundAnalysis {
  fund: { id: string; name: string; registrant: string | null; report_date: string; net_assets: number | null; index: string | null; latest_id: string }
  history: HistoryPoint[]; classes: ShareClass[]; main_class: string | null
  calendar_years: { year: number; return: number; months: number; partial: boolean }[]
  market_years: { year: number; return: number; months: number }[]
  flows: { months: { month: string; net: number }[]; net_12m: number | null; net_12m_pct: number | null }
  fundamentals: { rows: Record<string, { value: number; covered_pct: number; method: string }>; companies: number }
  peers: Peer[]; source: string
  words?: Record<string, Record<string, string>>
}
export interface ReportJob { id: string; status: 'queued' | 'running' | 'done' | 'failed'; error: string | null; result: { pages: number } | null }

export async function startFundReport(id: string, language: 'de' | 'en', ai = false): Promise<{ id: string }> {
  const res = await apiFetch(`${API_URL}/v1/funds/${id}/report-pdf`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ language, ai }) })
  if (!res.ok) throw new FundApiError(res.status)
  return res.json() as Promise<{ id: string }>
}
export interface FundAssessment {
  fund_id: string; language: 'de' | 'en'; text: string; as_of: string; created_at: string
  facts: { label: string; text: string }[]
  check: { removed_sentences?: string[]; unverified_numbers: string[]; has_citations: boolean }
  ai: { provider: string; model: string; byok: boolean }
}

/** The stored assessment, or null when none was written for this language. */
export async function getAssessment(id: string, language: 'de' | 'en'): Promise<FundAssessment | null> {
  const res = await apiFetch(`${API_URL}/v1/funds/${id}/ai-assessment?language=${language}`)
  if (res.status === 404) return null
  if (!res.ok) throw new FundApiError(res.status)
  return res.json() as Promise<FundAssessment>
}

/** Let the model write it: the instance's model, or the visitor's own key from Settings → AI (sent per request, never stored). */
export async function writeAssessment(id: string, language: 'de' | 'en'): Promise<FundAssessment> {
  const b = readByok()
  const headers: Record<string, string> = { 'content-type': 'application/json' }
  if (b.key) Object.assign(headers, { 'X-AI-Key': b.key, 'X-AI-Provider': b.provider }, b.model ? { 'X-AI-Model': b.model } : {}, b.base_url ? { 'X-AI-Base-URL': b.base_url } : {})
  const res = await apiFetch(`${API_URL}/v1/funds/${id}/ai-assessment`, { method: 'POST', headers, body: JSON.stringify({ language }) })
  if (!res.ok) {
    const d = await res.json().catch(() => null) as { detail?: { message?: string } | string } | null
    throw new Error(typeof d?.detail === 'string' ? d.detail : d?.detail?.message ?? tr(`The assessment could not be written (${res.status}).`, `Die Einschätzung konnte nicht erstellt werden (${res.status}).`))
  }
  return res.json() as Promise<FundAssessment>
}

export const reportJob = (id: string) => get<ReportJob>(`/v1/report-pdf/${id}`)
export const reportUrl = (id: string) => `${API_URL}/v1/report-pdf/${id}/download`

const noRetry404 = (n: number, e: unknown) => !(e instanceof FundApiError && e.status === 404) && n < 2

export const qf = {
  search: (q: string, etf: boolean | null) => queryOptions({
    queryKey: ['funds', q, etf],
    queryFn: () => get<{ funds: FundRef[]; source: string }>(`/v1/funds?limit=50${q.length >= 2 ? `&q=${encodeURIComponent(q)}` : ''}${etf === null ? '' : `&etf=${etf}`}`),
    staleTime: 300_000,
    placeholderData: keepPreviousData,                  // typing keeps the last list instead of flashing the skeleton
  }),
  lookThrough: (id: string) => queryOptions({ queryKey: ['fund-look-through', id], queryFn: () => get<LookThrough>(`/v1/funds/${id}/look-through`), retry: noRetry404, staleTime: 300_000 }),
  analysis: (id: string) => queryOptions({ queryKey: ['fund-analysis', id], queryFn: () => get<FundAnalysis>(`/v1/funds/${id}/analysis`), retry: noRetry404, staleTime: 300_000 }),
  assessment: (id: string, language: 'de' | 'en') => queryOptions({ queryKey: ['fund-assessment', id, language], queryFn: () => getAssessment(id, language), staleTime: 300_000 }),
  overlap: (a: string, b: string) => queryOptions({ queryKey: ['fund-overlap', a, b], queryFn: () => get<Overlap>(`/v1/funds/overlap?a=${a}&b=${b}`), enabled: !!a && !!b, staleTime: 300_000 }),
}

export { frac, pct } from '#/lib/format'
