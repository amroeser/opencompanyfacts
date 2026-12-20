/* Prices (opt-in provider). Kept separate from lib/api.ts so parallel work does not collide. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export interface PriceBar { date: string; open?: number | null; high?: number | null; low?: number | null; close: number; adj_close?: number | null; volume?: number | null }
export interface Prices {
  company_id: string; symbol: string | null; currency: string | null; provider: string | null; attribution: string | null
  interval: string; bars: PriceBar[]; market_cap: { date: string; value: number; shares_as_of: string }[]
  benchmark?: BenchmarkSeries | null
}
/** The benchmark index on the bar dates, rebased to 100 on the first one (prices?benchmark=auto). */
export interface BenchmarkSeries { code: string; name: string; symbol: string | null; base_date: string; points: { date: string; value: number }[] }
export interface NewsRef { id: string; title: string; url: string; source_name: string; published_at: string; effective_trading_day: string | null }
export type MoveKind = 'explained' | 'silent_divergence' | 'earnings_move' | 'news_without_move'
/** The results release behind a reporting-day move (filing type ER, IR or AR). */
export interface EarningsRef { date: string; kind: string; label: string | null; filing_id: string | null; title: string | null; url: string | null }
/** An abnormal move against the benchmark (or a headline without one), from /price-moves and /market/moves. */
export interface MoveEvent {
  company_id: string; company_name: string | null; company_slug: string | null; date: string; kind: MoveKind; label: string
  return: number | null; benchmark: string | null; benchmark_return: number | null; excess_return: number | null
  sigma: number | null; threshold: number | null; z: number | null; news: NewsRef | null; news_count: number
  later_news: NewsRef | null; later_lag_days: number | null; followup_1d: boolean | null; followup_3d: boolean | null; detected_at: string
  earnings?: EarningsRef | null
}
export interface CompanyMoves { company_id: string; benchmark: { code: string; name: string } | null; method: string; events: MoveEvent[] }
export interface MarketMoves { date: string | null; index: string | null; method: string; events: MoveEvent[] }
export interface MarketMetric { code: string; label: string; value: number | null; unit: string; formula: string; basis?: 'ttm' | 'fy' | null; basis_end?: string | null }
export interface Market {
  company_id: string; symbol: string | null; currency: string | null; provider: string | null; attribution: string | null
  last_close: number | null; last_date: string | null; price_at?: string | null; stale?: boolean; change_pct_1d: number | null; low_52w: number | null; high_52w: number | null
  fundamentals_year: number | null; fundamentals_currency: string | null; metrics: MarketMetric[]; notes: string[]
}

class NotFound extends Error {}

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (r.status === 404) throw new NotFound('404')
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}
const retry = (n: number, e: unknown) => !(e instanceof NotFound) && n < 2

export const isNoPrices = (e: unknown) => e instanceof NotFound

export const qp = {
  prices: (id: string, interval: '1d' | '1wk', from?: string, benchmark?: 'auto') =>
    queryOptions({
      queryKey: ['prices', id, interval, from, benchmark],
      queryFn: () => get<Prices>(`/v1/companies/${id}/prices?interval=${interval}${from ? `&from=${from}` : ''}${benchmark ? `&benchmark=${benchmark}` : ''}`),
      retry, staleTime: 300_000,
    }),
  market: (id: string) => queryOptions({ queryKey: ['market', id], queryFn: () => get<Market>(`/v1/companies/${id}/market`), retry, staleTime: 300_000 }),
  moves: (id: string, from?: string) =>
    queryOptions({
      queryKey: ['price-moves', id, from],
      queryFn: () => get<CompanyMoves>(`/v1/companies/${id}/price-moves?limit=500${from ? `&from=${from}` : ''}`),
      retry, staleTime: 300_000,
    }),
  marketMoves: (index?: string) =>
    queryOptions({
      queryKey: ['market-moves', index],
      queryFn: () => get<MarketMoves>(`/v1/market/moves?limit=8${index ? `&index=${encodeURIComponent(index)}` : ''}`),
      retry, staleTime: 300_000,
    }),
}
