/* Company outlook (guidance) from forecast reports and earnings releases. Backend: app/routers/guidance.py. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { type T, tr, numLocale, apiFetch } from '#/lib/i18n'

export interface GuidanceCheck {
  status: 'within' | 'above' | 'below' | 'pending' | 'not_checkable'
  label?: 'met' | 'beat' | 'missed' | 'above' | 'below'
  actual?: number
  rule?: string
  reason?: string
}

export interface GuidanceItem {
  id: string
  source_kind: 'annual_report' | 'earnings_release'
  fiscal_year: number | null
  fiscal_period: string
  scope: string
  metric: string
  metric_label: string
  kind: 'point' | 'range' | 'direction'
  low: number | null
  high: number | null
  unit: '%' | 'pp' | 'currency' | 'per_share' | null
  currency: string | null
  direction: 'up' | 'down' | 'stable' | null
  strength: string | null
  basis: string | null
  sentence: string
  confidence: number
  page: number | null
  char_offset: number | null
  source_url: string | null
  published_at: string | null
  filing: { id: string; title: string | null; released_at: string | null }
  viewer_path: string
  check?: GuidanceCheck
}

export interface TrackRecord {
  checked: number; met: number; beat: number; missed: number; above: number; below: number; pending: number; not_checkable: number
}

export interface CompanyGuidance {
  company: { id: string; name: string; slug: string }
  items: GuidanceItem[]
  total: number
  track_record: TrackRecord | null
  method: { extractor_version: string; rules: string }
  disclaimer: string
}

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}

export const qg = {
  company: (id: string) =>
    queryOptions({ queryKey: ['guidance', id], queryFn: () => get<CompanyGuidance>(`/v1/companies/${id}/guidance`), enabled: !!id, staleTime: 300_000 }),
}

/** "EUR 47.4 bn" in English, "47,4 Mrd. EUR" in German (currency after the number). */
const withCurrency = (num: string, currency: string | null, t: T = tr) =>
  !currency ? num : t('en', 'de') === 'de' ? `${num}\u00a0${currency}` : `${currency} ${num}`

const perShare = (v: number) => v.toLocaleString(numLocale(), { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const compact = (v: number, currency: string | null, t: T = tr) => {
  const abs = Math.abs(v)
  const [n, s] = abs >= 1e9 ? [v / 1e9, t(' bn', ' Mrd.')] : abs >= 1e6 ? [v / 1e6, t(' m', ' Mio.')] : [v, '']
  return withCurrency(`${n.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}${s}`, currency, t)
}

/** "6–8 %", "≥ EUR 2 bn", "about EUR 47.4 bn", "slightly up". Pass the component's t (default: the tab's language). */
export function formatGuidance(g: Pick<GuidanceItem, 'kind' | 'low' | 'high' | 'unit' | 'currency' | 'direction' | 'strength'>, t: T = tr): string {
  if (g.kind === 'direction') {
    const stable = g.direction !== 'up' && g.direction !== 'down'
    const d = g.direction === 'up' ? t('up', 'steigend') : g.direction === 'down' ? t('down', 'sinkend') : t('stable', 'stabil')
    return g.strength && !stable ? `${g.strength} ${d}` : d
  }
  const fmt = (v: number) =>
    g.unit === '%' ? `${v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })} %`
      : g.unit === 'pp' ? `${v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })} ${t('pp', 'Pp.')}`
        : g.unit === 'per_share' ? `${withCurrency(perShare(v), g.currency, t)}${t(' per share', ' je Aktie')}`
          : compact(v, g.currency, t)
  if (g.kind === 'point' && g.low != null) return `${t('about', 'etwa')} ${fmt(g.low)}`
  if (g.low != null && g.high != null) {
    if (g.low === g.high) return fmt(g.low)
    if (g.unit === 'per_share') return `${withCurrency(`${perShare(g.low)}–${perShare(g.high)}`, g.currency, t)}${t(' per share', ' je Aktie')}`
    return `${fmt(g.low).replace(/ (%|pp|Pp\.)$/, '').replace(/\u00a0[A-Z]{3}$/, '')}–${fmt(g.high).replace(/^[A-Z]{3} /, '')}`
  }
  if (g.low != null) return `${t('at least', 'mindestens')} ${fmt(g.low)}`
  if (g.high != null) return `${t('up to', 'bis zu')} ${fmt(g.high)}`
  return '—'
}

export function formatActual(g: GuidanceItem, t: T = tr): string | null {
  const a = g.check?.actual
  if (a == null) return null
  if (g.unit === '%' || g.unit === 'pp' || g.kind === 'direction' && (g.metric.endsWith('margin') || g.metric.endsWith('growth')))
    return `${a.toLocaleString(numLocale(), { maximumFractionDigits: 1 })} %`
  if (g.unit === 'per_share') return withCurrency(perShare(a), g.currency, t)
  return compact(a, g.currency, t)
}
