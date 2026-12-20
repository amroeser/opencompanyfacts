/* Scores, screener, industry peers and KPI history. Backend: app/routers/screener.py, app/routers/kpis.py */
import { queryOptions } from '@tanstack/react-query'

import { API_URL, ApiError, type SourceCell, type SourceFiling } from '#/lib/api'
import { fixed } from '#/lib/format'
import { numLocale, scale, tr, apiFetch } from '#/lib/i18n'

export interface Metric { code: string; label: string; kind: 'line_item' | 'ratio' | 'score'; unit: string | null; statement?: string | null; description?: string | null }
export interface ScreenRow { company_id: string; slug: string; name: string; country_code: string | null; industry: string | null; fiscal_year: number; currency: string | null; values: Record<string, number | null> }
export interface ScreenResult { total: number; columns: Metric[]; items: ScreenRow[]; notes: string[] }
export interface ScoreSignal { code: string; label: string; pass: boolean | null; inputs: Record<string, number | null> }
export interface ScoreOut { score: 'piotroski' | 'altman' | 'quality' | 'beneish'; value: number | null; zone: string | null; zone_label?: string | null; model: string | null; n_inputs: number | null; applicable: boolean; details: Record<string, unknown> }
export interface CompanyScores { fiscal_year: number | null; scores: ScoreOut[]; history: Record<string, Record<string, number | null>>; sources?: Record<string, Record<string, SourceCell>>; filings?: Record<string, SourceFiling> }
export interface PeerRow { company_id: string; slug: string; name: string; country_code: string | null; industry: string | null; fiscal_year: number | null; currency: string | null; is_self: boolean; values: Record<string, number | null> }
export interface PeerResult { basis: 'sic2' | 'industry' | 'country'; basis_label: string; columns: Metric[]; items: PeerRow[] }
export interface KpiPoint { fiscal_year: number; value: number; yoy: number | null; source_filing_id?: string | null; page?: number | null }
export interface Cagr { years: number; value: number | null; from_year: number | null; to_year: number | null; null_reason?: string | null }
export interface KpiHistory { metric: Metric; currency: string | null; points: KpiPoint[]; cagr: Cagr[] }

export interface Condition { code: string; op: 'gt' | 'gte' | 'lt' | 'lte' | 'eq' | 'neq'; value: number }

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

const no404 = (n: number, e: unknown) => !(e instanceof ApiError && (e.status === 404 || e.status === 422)) && n < 1

export function screenerQuery(p: { conds: Condition[]; country?: string[]; industry?: string; index?: string; sort: string; order: 'asc' | 'desc'; offset: number; limit?: number }) {
  const qs = new URLSearchParams()
  for (const c of p.conds) qs.append('f', `${c.code}:${c.op}:${c.value}`)
  for (const c of p.country ?? []) qs.append('country', c)
  if (p.industry) qs.set('industry', p.industry)
  if (p.index) qs.set('index', p.index)
  qs.set('sort', p.sort)
  qs.set('order', p.order)
  qs.set('limit', String(p.limit ?? 50))
  qs.set('offset', String(p.offset))
  return queryOptions({ queryKey: ['screener', qs.toString()], queryFn: () => get<ScreenResult>(`/v1/screener?${qs}`), retry: no404, placeholderData: (prev) => prev })
}

export const qk = {
  metrics: () => queryOptions({ queryKey: ['screener-metrics'], queryFn: () => get<Metric[]>('/v1/screener/metrics'), staleTime: 600_000, retry: no404 }),
  scores: (companyId: string) => queryOptions({ queryKey: ['scores', companyId], queryFn: () => get<CompanyScores>(`/v1/companies/${companyId}/scores`), enabled: !!companyId, retry: no404 }),
  peers: (companyId: string, basis: 'auto' | 'country') =>
    queryOptions({ queryKey: ['peers-industry', companyId, basis], queryFn: () => get<PeerResult>(`/v1/companies/${companyId}/peers/industry?basis=${basis}&limit=25`), enabled: !!companyId, retry: no404 }),
  kpi: (companyId: string, code: string) =>
    queryOptions({ queryKey: ['kpi', companyId, code], queryFn: () => get<KpiHistory>(`/v1/companies/${companyId}/kpis/${encodeURIComponent(code)}`), enabled: !!companyId, retry: no404 }),
}

/** Formats a metric value by its unit: currency in millions, percent, multiple, score. */
export function fmtMetric(v: number | null | undefined, m?: Pick<Metric, 'unit' | 'code'> | null, currency?: string | null): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const unit = m?.unit ?? ''
  if (unit === 'percent') return `${fixed(v * 100, 1)}%`
  if (unit === 'x' || unit === 'times') return `${fixed(v, 2)}×`
  if (unit === 'days') return `${fixed(v, 0)} ${tr('d', 'T')}`
  if (unit === 'score') return m?.code === 'quality_score' ? fixed(v, 0) : fixed(v, m?.code === 'piotroski_f' ? 0 : 2)
  if (unit === 'per_share') return fixed(v, 2)
  if (unit === 'currency') {
    const mm = v / 1_000_000
    const s = Math.abs(mm).toLocaleString(numLocale(), { maximumFractionDigits: Math.abs(mm) < 10 ? 1 : 0 })
    const u = scale('m')
    return `${mm < 0 ? '−' : ''}${s}${u === 'm' ? u : ` ${u}`}${currency ? ` ${currency}` : ''}`
  }
  return v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })
}
