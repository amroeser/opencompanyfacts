/** Licensed analyst estimates from the operator's provider. Server: app/routers/estimates.py */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export class EstimatesError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

export interface Consensus { metric: string; fiscal_period: string; period_end: string | null; mean: number | null; median: number | null; high: number | null; low: number | null; n: number | null; currency: string | null; as_of: string | null }
export interface Ratings { strong_buy: number | null; buy: number | null; hold: number | null; sell: number | null; strong_sell: number | null; mean: number | null; label: string | null; as_of: string | null }
export interface PriceTarget { mean: number | null; median: number | null; high: number | null; low: number | null; n: number | null; currency: string | null; as_of: string | null }
export interface Estimates {
  company_id: string
  provider: string
  instrument: string
  consensus: Consensus[]
  ratings: Ratings | null
  price_target: PriceTarget | null
  notes: string[]
  fetched_at: string
  cached: boolean
  attribution: string
  licence: string
}

async function get(path: string): Promise<Estimates> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try { detail = (await res.json()).detail ?? detail } catch { /* not JSON */ }
    throw new EstimatesError(res.status, detail)
  }
  return res.json() as Promise<Estimates>
}

export const estimatesQuery = (id: string) => queryOptions({
  queryKey: ['estimates', id],
  queryFn: () => get(`/v1/companies/${id}/estimates`),
  enabled: !!id,
  retry: (n, e) => !(e instanceof EstimatesError && e.status < 500) && n < 1,
  staleTime: 600_000,
})
