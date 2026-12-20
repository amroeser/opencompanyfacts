/* Track record: consensus surprises, guidance outcomes and own signals. Backend: app/routers/accuracy.py,
 * method: docs/methods/accuracy.md. Shares come with a 95 % Wilson interval and only from `min_n` resolved cases on. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch, numLocale } from '#/lib/i18n'

export interface Share { k: number; n: number; rate: number | null; ci_low: number | null; ci_high: number | null; enough: boolean }

export interface ConsensusStats {
  n: number; void: number; pending: number
  counts: { beat: number; miss: number; inline: number; above: number; below: number }
  above_consensus: Share; below_consensus: Share; void_share: Share
  median_surprise_pct: number | null; mean_abs_pct_error: number | null
}

export interface GuidanceStats {
  checked: number; met: number; beat: number; missed: number; above: number; below: number
  pending: number; not_checkable: number; void: number; met_share: Share; met_or_beat_share: Share
}

export interface SignalStats {
  yes: number; no: number; void: number; open: number; hit_rate: Share; void_share: Share
  mean_excess_return: number | null; median_excess_return: number | null
}

export interface SignalRow extends SignalStats {
  signal: string; label: string; horizon_months: number; origin: 'live' | 'reconstructed'; expectation: 'outperform' | 'underperform' | null
}

export interface Rule { signal: string; label: string; expectation: string; text: string; horizons: { months: number; text: string }[] }

export interface Method { min_n: number; rule_version: string; doc: string; consensus: string; guidance: string; signals: string; share: string; rules: Rule[] }

export interface AccuracySummary {
  filters: { origin: string; index: string | null; sector: string | null }
  consensus: { overall: ConsensusStats; by_metric: (ConsensusStats & { metric: string; label: string; more_is_better: boolean })[] }
  guidance: { overall: GuidanceStats; by_metric: (GuidanceStats & { metric: string })[] }
  signals: SignalRow[]
  method: Method
  disclaimer: string
}

export interface Surprise {
  metric: string; metric_label: string; label: string; fiscal_year: number; period: string; as_of: string | null
  n_analysts: number | null; currency: string | null; reported_on: string | null; report_filing_id: string | null
  direction: 'beat' | 'miss' | 'inline' | 'above' | 'below'; recorded_before_report: boolean | null
  consensus: number | null; actual: number | null; surprise_pct: number | null; abs_pct_error: number | null
}

export interface CompanySignal {
  signal: string; label: string; origin: 'live' | 'reconstructed'; issued_on: string; horizon_months: number
  expectation: 'outperform' | 'underperform'; rule_text: string; due_on: string; benchmark_code: string | null
  excess_return: number | null; stock_return: number | null; benchmark_return: number | null
  status: 'open' | 'yes' | 'no' | 'void'; void_reason: string | null
}

export interface CompanyAccuracy {
  company_id: string
  consensus: {
    surprises: Surprise[]
    pending: { metric: string; metric_label: string; label: string; fiscal_year: number; period: string; as_of: string | null; consensus: number | null }[]
    void: { metric: string; label: string; fiscal_year: number; period: string; reason: string | null }[]
    summary: ConsensusStats
  }
  guidance: GuidanceStats
  signals: { items: CompanySignal[]; summary: SignalStats }
  min_n: number; share_rule: string; disclaimer: string; note: string
}

export interface BreakdownRow { key: string | null; label: string | null; [k: string]: unknown }

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}

const qs = (p: Record<string, string | number | undefined | null>) => {
  const s = new URLSearchParams()
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== '') s.set(k, String(v))
  const t = s.toString()
  return t ? `?${t}` : ''
}

export const qa = {
  summary: (p: { origin?: string; index?: string; sector?: string }) =>
    queryOptions({ queryKey: ['accuracy', p], queryFn: () => get<AccuracySummary>(`/v1/accuracy${qs(p)}`), staleTime: 300_000 }),
  breakdown: (p: { kind: string; by: string; origin?: string; signal?: string; horizon?: number; index?: string; sector?: string }) =>
    queryOptions({ queryKey: ['accuracy-breakdown', p], queryFn: () => get<{ items: BreakdownRow[]; total: number; min_n: number }>(`/v1/accuracy/breakdown${qs(p)}`), staleTime: 300_000 }),
  company: (id: string) =>
    queryOptions({ queryKey: ['accuracy-company', id], queryFn: () => get<CompanyAccuracy>(`/v1/companies/${id}/accuracy`), enabled: !!id, staleTime: 300_000 }),
}

/** "62 % (51–72 %)" from a share with enough cases, else null (the caller shows the counts). */
export function fmtShare(s: Share | null | undefined): string | null {
  if (!s || s.rate == null || s.ci_low == null || s.ci_high == null) return null
  const p = (x: number) => (x * 100).toLocaleString(numLocale(), { maximumFractionDigits: 0 })
  return `${p(s.rate)} % (${p(s.ci_low)}–${p(s.ci_high)} %)`
}

/** A signed percentage: "+5.0 %". */
export function fmtSigned(v: number | null | undefined, digits = 1): string {
  if (v == null || !Number.isFinite(v)) return '—'
  const s = v.toLocaleString(numLocale(), { minimumFractionDigits: digits, maximumFractionDigits: digits })
  return `${v > 0 ? '+' : ''}${s} %`
}
