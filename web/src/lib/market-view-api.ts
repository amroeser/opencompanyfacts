/** Company-compiled consensus and net short positions. Server: app/routers/consensus.py */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export interface ConsensusPeriod { fiscal_year: number; period: string; mean: number | null; median: number | null; low: number | null; high: number | null; n: number | null }
export interface ConsensusMetric { metric: string; label: string; unit: string | null; periods: ConsensusPeriod[] }
export interface ConsensusSnapshot { id: string; as_of: string; source_url: string; page_url: string | null; format: string; provider_note: string; n_analysts: number | null; retrieved_at: string }
export interface IssuerConsensus {
  company_id: string
  snapshot: ConsensusSnapshot | null
  history: { id: string; as_of: string }[]
  metrics: ConsensusMetric[]
  other: ConsensusMetric[]
  ratings: { buy: number | null; hold: number | null; sell: number | null; target_price_mean: number | null; target_price_median: number | null; target_price_low: number | null; target_price_high: number | null; currency: string | null } | null
  label: string
  note: string
}

export interface ShortPosition { regulator: string; holder_name: string; holder_lei: string | null; issuer_name: string; isin: string; position_date: string; net_short_pct: number; published_to: string | null; source_url: string }
export interface ShortPositions {
  company_id: string
  total_pct: number | null
  current: ShortPosition[]
  series: { date: string; total_pct: number; holders: number }[]
  last_disclosure?: string
  regulators?: string[]
  sources: Record<string, { name: string; licence: string; url: string }>
  note: string
  empty_reason?: string
}

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

export const issuerConsensusQuery = (id: string) => queryOptions({
  queryKey: ['issuer-consensus', id],
  queryFn: () => get<IssuerConsensus>(`/v1/companies/${id}/consensus`),
  enabled: !!id,
  staleTime: 600_000,
})

export const shortPositionsQuery = (id: string, days = 730) => queryOptions({
  queryKey: ['short-positions', id, days],
  queryFn: () => get<ShortPositions>(`/v1/companies/${id}/short-positions?days=${days}`),
  enabled: !!id,
  staleTime: 600_000,
})
