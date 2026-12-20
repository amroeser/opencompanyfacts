/* Decision support after Röser (2026). Backend: app/routers/dss.py, app/dss/. The risk profile is computed
   here in the browser (same rules as app/dss/profile.py) and stored only in the URL and localStorage. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL, ApiError } from '#/lib/api'
import { fixed } from '#/lib/format'
import type { T } from '#/lib/i18n'
import { apiFetch } from '#/lib/i18n'

export type Profile = 'averse' | 'neutral' | 'seeking'
export const PROFILES: Profile[] = ['averse', 'neutral', 'seeking']
/** English names (kept for pages that read them directly); profileLabel(t) gives them in the site language. */
export const PROFILE_LABEL: Record<Profile, string> = { averse: 'Risk-averse', neutral: 'Risk-neutral', seeking: 'Risk-seeking' }
export const profileLabel = (t: T): Record<Profile, string> => ({
  averse: t('Risk-averse', 'Risikoscheu'), neutral: t('Risk-neutral', 'Risikoneutral'), seeking: t('Risk-seeking', 'Risikofreudig'),
})
export const TAU1 = 12
export const TAU2 = 18

export interface Answer { value: 1 | 3 | 5; label: string }
export interface Question { id: string; question: string; answers: Answer[] }
export interface Questionnaire { tolerance: Question[]; willingness: Question[]; note: string; thresholds: { tau1: number; tau2: number } }

export function classify(score: number): Profile {
  return score <= TAU1 ? 'averse' : score <= TAU2 ? 'neutral' : 'seeking'
}

/** P = min(C(S_t), C(S_w)) with averse < neutral < seeking. Returns null until all ten questions are answered. */
export function computeProfile(t: (number | undefined)[], w: (number | undefined)[]) {
  if (t.length !== 5 || w.length !== 5 || [...t, ...w].some((a) => a !== 1 && a !== 3 && a !== 5)) return null
  const st = (t as number[]).reduce((a, b) => a + b, 0)
  const sw = (w as number[]).reduce((a, b) => a + b, 0)
  const ct = classify(st)
  const cw = classify(sw)
  return { tolerance: { score: st, category: ct }, willingness: { score: sw, category: cw }, profile: PROFILES[Math.min(PROFILES.indexOf(ct), PROFILES.indexOf(cw))] }
}

const KEY = 'of.dss.profile'
export function loadProfile(): Profile | null {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'averse' || v === 'neutral' || v === 'seeking' ? v : null
  } catch { return null }
}
export function saveProfile(p: Profile | null) {
  try { if (p) localStorage.setItem(KEY, p); else localStorage.removeItem(KEY) } catch { /* private mode */ }
}
export function loadAnswers(): string | null {
  try { return localStorage.getItem(`${KEY}.answers`) } catch { return null }
}
export function saveAnswers(a: string | null) {
  try { if (a) localStorage.setItem(`${KEY}.answers`, a); else localStorage.removeItem(`${KEY}.answers`) } catch { /* private mode */ }
}

export interface Criterion { name: string; label?: string; value: unknown; points: number | null; weight: number | null }
export interface CategoryScore { score: number; criteria: Criterion[]; note?: string }
export interface OutputLine { text: string; source: string | null }
export interface BacktestPoint { date: string; return: number; var99_egarch: number; var99_parametric: number; exceed: boolean }
export interface LevelBacktest {
  expected: number
  egarch: { exceedances: number; kupiec: { lr: number; p_value: number }; christoffersen: { p_ind: number; p_cc: number } }
  parametric: { exceedances: number; kupiec: { lr: number; p_value: number } }
}
export interface RiskBlock {
  available: boolean; reason?: string; from: string; to: string; observations: number
  volatility: { annual_rolling_252: number; class: Profile; series: { date: string; value: number }[] }
  performance: { full: Perf; one_year: Perf }
  egarch: { var: Record<string, number>; params: Record<string, number>; leverage_effect: boolean; converged: boolean }
  parametric_var: Record<string, number>
  backtest: { days: number; levels: Record<string, LevelBacktest>; series: BacktestPoint[] }
}
export interface Perf { annual_return: number; annual_volatility: number; sharpe: number | null; sortino: number | null; max_drawdown: number; risk_free: number }
export interface Quote { chunk_id: string; filing_id: string; page: number | null; text: string; factors: string[] }
export interface HedgingBlock {
  report: { id: string; title: string; fiscal_year: number } | null
  exposures: { commodities: Record<string, number>; currencies: Record<string, number>; quotes: Quote[] }
  factor_basis: string; home_currency: string; caveat: string; note?: string
  factors?: Record<string, string>
  sources?: { commodities: string; fx: string }
  regression: {
    available: boolean; reason?: string; months?: number; from?: string; to?: string
    univariate?: Record<string, { pearson_r: number; p_value: number; beta: number }>
    multiple?: { factors: Record<string, { beta: number; p_value: number }>; r_squared: number; adj_r_squared: number }
    flags?: Record<string, boolean>
  }
}
export interface SentimentItem { title: string; url: string | null; source: string | null; published_at: string; score: number; label: string }
export interface SentimentAgg { score: number | null; label?: string; n: number; counts: Record<string, number> }
export interface SentimentBlock { window_days: number; provider: string; combined: SentimentAgg; news: SentimentAgg; social: SentimentAgg | null; items: SentimentItem[]; note: string | null; social_enabled: boolean }
export type Category = 'fundamentals' | 'risk' | 'performance' | 'hedging' | 'sentiment' | 'esg'
export const CATEGORIES: Category[] = ['fundamentals', 'risk', 'performance', 'hedging', 'sentiment', 'esg']
/** English names (kept for pages that read them directly); categoryLabel(t) gives them in the site language. */
export const CATEGORY_LABEL: Record<Category, string> = {
  fundamentals: 'Fundamentals', risk: 'Risk metrics', performance: 'Performance', hedging: 'Hedging coverage', sentiment: 'Sentiment', esg: 'ESG',
}
export const categoryLabel = (t: T): Record<Category, string> => ({
  fundamentals: t('Fundamentals', 'Fundamentaldaten'), risk: t('Risk metrics', 'Risikokennzahlen'), performance: t('Performance', 'Wertentwicklung'),
  hedging: t('Hedging coverage', 'Absicherung'), sentiment: t('Sentiment', 'Stimmung'), esg: 'ESG',
})

export interface DecisionSupport {
  company: { id: string; name: string; slug: string; industry_label: string | null; country_code: string | null }
  profile: Profile; currency: string | null
  total: { score: number | null; band: string | null; weights: Record<string, number>; nominal_weights?: Record<string, number>; missing: Category[]; note?: string | null }
  risk_fit: { fits: boolean | null; text: string; company_class?: Profile }
  categories: Record<Category, CategoryScore | null>
  outputs: Record<Category, { lines: OutputLine[]; caveat?: string }>
  summary: { available: boolean; reason?: string; text?: string; model?: string; citations?: { id: string; text: string; source: string | null }[] }
  data: { risk: RiskBlock; hedging: HedgingBlock; sentiment: SentimentBlock }
  method: { citation: string; doc: string; weights: Record<Profile, Record<Category, number>>; risk_free: { rate: number | null; source: string | null; as_of?: string | null }; llm_available: boolean }
  disclaimer: string; computed_at: string
}

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

export const qd = {
  questionnaire: () => queryOptions({ queryKey: ['dss', 'questionnaire'], queryFn: () => get<Questionnaire>('/v1/decision-support/questionnaire'), staleTime: Infinity }),
  run: (slug: string, profile: Profile, llm = false) => queryOptions({
    queryKey: ['dss', slug, profile, llm],
    queryFn: () => get<DecisionSupport>(`/v1/companies/${encodeURIComponent(slug)}/decision-support?profile=${profile}${llm ? '&llm=true' : ''}`),
    staleTime: 600_000, retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 1,
  }),
}

export const pct = (x: number | null | undefined, d = 1) => (x == null ? '—' : `${fixed(x * 100, d)}%`)
export const num = (x: number | null | undefined, d = 2) => (x == null ? '—' : fixed(x, d))
