/** API client: factors, factor exposure, funds, portfolio analytics, headline sentiment. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`, init)
  if (!res.ok) throw new Error(`${res.status}`)
  return res.json() as Promise<T>
}

export interface Coef { value: number; std_error: number; t_stat: number | null }
export interface OlsResult { observations: number; r_squared: number; coefficients: Record<string, Coef> }
export interface FactorExposure {
  company_id: string; region: string; model: string; source: string
  window?: { from: string; to: string }; result: OlsResult | null; null_reason: string | null
}
export interface FundRow {
  fund_id: string; fund_name: string; series_id: string | null; report_date: string | null
  balance: number | null; value_usd: number | null; pct_of_nav: number | null; match_method: string; match_confidence: number
}
export interface SentimentWeek { week: string; score: number; headlines: number; positive: number; negative: number }

export interface AnalyticsPosition {
  id: string; slug: string; name: string; country_code: string | null; industry_label: string | null
  shares: number; price: number | null; price_source: string | null; price_date: string | null; currency: string | null
  buy_price: number | null; value: number | null; weight: number | null; return_since_buy: number | null
}
export interface Analytics {
  as_of: string; total_value: number | null; positions: AnalyticsPosition[]
  breakdown: { country: Record<string, number>; industry: Record<string, number> }
  risk: {
    source: string; null_reason: string | null
    result: null | {
      window: { from: string; to: string; months: number }; volatility_annualised: number; beta_market: number | null
      factor_region: string; factor_model: OlsResult | null; correlation: { companies: string[]; matrix: (number | null)[][] }
    }
  }
  notes: string[]
}

export const k3 = {
  exposure: (id: string) => queryOptions({ queryKey: ['factor-exposure', id], queryFn: () => getJson<FactorExposure>(`/v1/companies/${id}/factor-exposure`), staleTime: 300_000 }),
  funds: (id: string, limit = 10) =>
    queryOptions({ queryKey: ['company-funds', id, limit], queryFn: () => getJson<{ total_funds: number; total_value_usd: number; source: string; funds: FundRow[] }>(`/v1/companies/${id}/funds?limit=${limit}`), staleTime: 300_000 }),
  sentiment: (id: string) =>
    queryOptions({ queryKey: ['news-sentiment', id], queryFn: () => getJson<{ lexicon: string; method: string; weeks: SentimentWeek[] }>(`/v1/companies/${id}/news-sentiment?weeks=52`), staleTime: 300_000 }),
}

export function postAnalytics(positions: { company: string; shares: number; buy_price?: number | null; price?: number | null }[]) {
  return getJson<Analytics>('/v1/portfolio/analytics', {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ positions }),
  })
}
