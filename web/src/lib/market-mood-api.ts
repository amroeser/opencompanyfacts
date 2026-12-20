/* Market sentiment, CFTC positions, prediction markets and crypto. Backend: app/routers/market_sentiment.py,
 * app/routers/prediction_markets.py, app/routers/crypto.py (method: docs/methods/market-sentiment.md) */
import { queryOptions } from '@tanstack/react-query'

import { API_URL, ApiError } from '#/lib/api'
import { apiFetch, currentLang } from '#/lib/i18n'

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}
const retry = (n: number, e: unknown) => !(e instanceof ApiError && e.status === 404) && n < 2

export interface SentimentComponent {
  key: string; label: string; explanation: string; available: boolean; raw: number | null; percentile: number | null
  band: string | null; inverted: boolean
}
export interface Sentiment {
  region: string; region_label: string; regions: { code: string; label: string; available: boolean }[]; name: string; method: string
  date: string | null; score: number | null; label: string | null; score_1w_ago?: number | null; score_1m_ago?: number | null
  n_components?: number; components: SentimentComponent[]; sources?: { level: string; breadth: string; members: number } | null
}
export interface SentimentHistory { region: string; items: { date: string; score: number }[] }
export interface CotItem {
  code: string; name: string; category: string; category_label: string; region: string | null; report_date: string
  open_interest: number | null; net_speculative: number | null; net_share_of_open_interest: number | null
  change_week: number | null; percentile_3y: number | null
}
export interface CotList { items: CotItem[]; source: string; source_url: string; note: string }

export interface PredictionMarket {
  id: number; source: string; source_name: string; question: string; event_title: string | null; url: string
  theme: string | null; theme_label: string | null; company: { id: string; name: string; slug: string } | null
  end_date: string | null; status: string; probability: number | null; change_1d: number | null; change_7d: number | null
  volume_usd: number | null; volume_24h_usd: number | null; liquidity_usd: number | null; updated_at: string
}
export interface PredictionMarketList { total: number; items: PredictionMarket[]; min_volume_usd: number; disclaimer: string; sources: { name: string; url: string }[] }
export interface PredictionThemes { items: { theme: string; label: string; markets: number }[]; disclaimer: string }

export interface CryptoAsset { id: string; symbol: string; name: string; rank: number; date: string | null; close_usd: number | null; change_1d: number | null; change_30d: number | null }
export interface CryptoAssets { items: CryptoAsset[]; excluded: { symbol: string; name: string; reason: string; label: string }[]; attribution: string[]; note: string }
export interface CryptoPosition {
  as_of: string; value_usd: number | null; basis: string; basis_label: string; price_date: string | null
  assets: { asset: string; quantity: number; close_usd: number }[]; market_cap: number | null; market_cap_currency: string | null
  share_of_market_cap: number | null; mnav: number | null; sensitivity_10pct: number | null
}
export interface CryptoHolding {
  as_of: string; asset: string; quantity: number | null; fair_value: number | null; cost_basis: number | null; currency: string | null
  source: string; source_label: string; concept: string | null; accession: string | null; filing_id: string | null
  excerpt: string | null; source_url: string | null; platform_operator: boolean
}
export interface CompanyCrypto { company_id: string; holdings: CryptoHolding[]; latest: CryptoPosition | null; method: string; attribution: string[]; platform_operator: boolean; platform_note: string | null }
export interface CryptoHolder extends CryptoPosition { company_id: string; name: string; slug: string; sources: string[]; platform_operator: boolean }
export interface CryptoHolders { items: CryptoHolder[]; total: number; method: string; attribution: string[] }

const lang = () => currentLang()
export const qMood = {
  sentiment: (region: string) => queryOptions({ queryKey: ['market-sentiment', region, lang()], queryFn: () => get<Sentiment>(`/v1/market/sentiment?region=${region}`), staleTime: 600_000, retry }),
  history: (region: string, from: string) => queryOptions({ queryKey: ['market-sentiment-history', region, from], queryFn: () => get<SentimentHistory>(`/v1/market/sentiment/history?region=${region}&from=${from}`), staleTime: 600_000, retry }),
  cot: () => queryOptions({ queryKey: ['cot', lang()], queryFn: () => get<CotList>('/v1/market/cot'), staleTime: 3_600_000, retry }),
  markets: (params: { theme?: string; company?: string; limit?: number }) => {
    const qs = new URLSearchParams({ limit: String(params.limit ?? 50) })
    if (params.theme) qs.set('theme', params.theme)
    if (params.company) qs.set('company', params.company)
    return queryOptions({ queryKey: ['prediction-markets', qs.toString(), lang()], queryFn: () => get<PredictionMarketList>(`/v1/prediction-markets?${qs}`), staleTime: 600_000, retry })
  },
  themes: () => queryOptions({ queryKey: ['prediction-themes', lang()], queryFn: () => get<PredictionThemes>('/v1/prediction-markets/themes'), staleTime: 600_000, retry }),
  cryptoAssets: () => queryOptions({ queryKey: ['crypto-assets', lang()], queryFn: () => get<CryptoAssets>('/v1/crypto/assets'), staleTime: 600_000, retry }),
  cryptoHolders: () => queryOptions({ queryKey: ['crypto-holders', lang()], queryFn: () => get<CryptoHolders>('/v1/crypto/holders?limit=100'), staleTime: 600_000, retry }),
  companyCrypto: (id: string) => queryOptions({ queryKey: ['company-crypto', id, lang()], queryFn: () => get<CompanyCrypto>(`/v1/companies/${id}/crypto-holdings`), staleTime: 600_000, retry }),
}
