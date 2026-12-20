/* Method pages and the correction log. Backend: app/routers/methods.py (notes from app/methodology.py, log from
 * app/corrections.py). Kept apart from lib/api.ts so parallel work does not collide. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch, currentLang, type T } from '#/lib/i18n'

export type MethodKind = 'line_item' | 'ratio' | 'score' | 'market' | 'reported'
export const METHOD_KINDS: MethodKind[] = ['line_item', 'ratio', 'score', 'market', 'reported']

export const KIND_LABEL = (t: T): Record<MethodKind, string> => ({
  line_item: t('Standardised line items', 'Standardisierte Posten'),
  ratio: t('Ratios', 'Kennzahlen (Quoten)'),
  score: t('Scores', 'Scores'),
  market: t('Market metrics', 'Marktkennzahlen'),
  reported: t('KPIs as reported', 'Kennzahlen wie berichtet'),
})

export interface MethodSummary {
  code: string; kind: MethodKind; label: string; category: string | null; unit: string | null
  page: string; also: MethodKind[]; summary: string; limitations: number
}
export interface MethodIndex { total: number; kinds: Record<MethodKind, number>; items: MethodSummary[] }

export interface Method {
  code: string; kind: MethodKind; label: string; category: string | null; unit: string | null
  definition: string | null; formula: string | null; inputs: string[]; parent?: string | null; derived?: boolean
  sources: string[]; point_in_time: string | null; limitations: string[]
  known_limitations: { id: string; title: string }[]
  matching?: { patterns_en: string[]; patterns_de: string[]; exclude: string[]; context: string[]; plausible_range: [number | null, number | null] | null; esg_datapoint: string | null; matched: boolean }
  version: string | null; docs: string[]; api: string[]; related: string[]; also: MethodKind[]; page: string
}

export interface KnownLimitation {
  id: string; title: string; affects: string[]; cause: string; signature: string | null; handling: string | null
  status: 'documented' | 'by-design' | 'open' | string; since: string | null; docs: string[]
}

export type CorrectionKind = 'restatement' | 'extraction_fix' | 'source_change' | 'withdrawn' | 'manual' | 'method_change'
export const CORRECTION_KINDS: CorrectionKind[] = ['restatement', 'extraction_fix', 'source_change', 'withdrawn', 'manual', 'method_change']

export interface FilingRef { id: string; title: string | null; released: string | null }
export interface Correction {
  id: number; kind: CorrectionKind; kind_label: string; effective_at: string
  company: { slug: string; name: string } | null
  line_item_code: string | null; line_item_label: string | null; fiscal_year: number | null; fiscal_period: string | null; consolidation: string | null
  old_value: number | null; new_value: number | null; old_currency: string | null; new_currency: string | null; rel_change: number | null
  old_filing: FilingRef | null; new_filing: FilingRef | null
  old_method: string | null; new_method: string | null; old_mapping_version: string | null; new_mapping_version: string | null
  component: string | null; component_label: string | null; version_from: string | null; version_to: string | null; values_affected: number | null
  note: string | null; method_page: string | null
}
export interface Corrections {
  total: number; counts: Record<CorrectionKind, number>; kinds: { kind: CorrectionKind; label: string; explanation: string }[]
  scanned_to: string | null; updated_at: string | null; items: Correction[]; next_offset: number | null
}
export interface CorrectionFilter { company?: string; kind?: CorrectionKind; line_item?: string; offset?: number; global?: boolean }

class NotFound extends Error {}

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (r.status === 404) throw new NotFound('404')
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}
const retry = (n: number, e: unknown) => !(e instanceof NotFound) && n < 2
export const isNotFound = (e: unknown) => e instanceof NotFound

/** Codes the score widgets use (app/scores) mapped to the metric codes of the method notes. */
const SCORE_CODES: Record<string, string> = { piotroski: 'piotroski_f', altman: 'altman_z', beneish: 'beneish_m', quality: 'quality_score' }
export function methodCode(code: string): string {
  return SCORE_CODES[code] ?? code
}

export const qm = {
  index: () => queryOptions({ queryKey: ['methods', currentLang()], queryFn: () => get<MethodIndex>('/v1/methods'), retry, staleTime: 3_600_000 }),
  method: (code: string, kind?: MethodKind) =>
    queryOptions({
      queryKey: ['method', code, kind ?? null, currentLang()],
      queryFn: () => get<Method>(`/v1/methods/${encodeURIComponent(code)}${kind ? `?kind=${kind}` : ''}`),
      retry, enabled: !!code, staleTime: 3_600_000,
    }),
  limitations: () =>
    queryOptions({ queryKey: ['known-limitations', currentLang()], queryFn: () => get<{ items: KnownLimitation[] }>('/v1/known-limitations'), retry, staleTime: 3_600_000 }),
  corrections: (f: CorrectionFilter) => {
    const p = new URLSearchParams({ limit: '50' })
    if (f.company) p.set('company', f.company)
    if (f.kind) p.set('kind', f.kind)
    if (f.line_item) p.set('line_item', f.line_item)
    if (f.offset) p.set('offset', String(f.offset))
    if (f.global === false) p.set('global', 'false')
    return queryOptions({ queryKey: ['corrections', p.toString(), currentLang()], queryFn: () => get<Corrections>(`/v1/corrections?${p.toString()}`), retry, staleTime: 300_000 })
  },
}
