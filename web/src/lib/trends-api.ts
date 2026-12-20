/** Trend radar API. Server: app/routers/trends.py, app/trends/__init__.py */
import { keepPreviousData, queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { fixed } from '#/lib/format'
import { currentLang, tr, type Lang, type T, apiFetch } from '#/lib/i18n'

export class TrendApiError extends Error {
  constructor(public status: number) { super(`${status}`) }
}

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new TrendApiError(res.status)
  return res.json() as Promise<T>
}

export type Lens = 'business' | 'reporting' | 'accounts'
export type Stage = 'emerging' | 'growing' | 'established' | 'fading'
export interface YearCount { year: number; companies: number; base: number; panel?: number | null; panel_before?: number | null; panel_now?: number | null }
/** Name of a topic: from its key phrases, or written by the instance's AI model from its key phrases and quotes. */
export interface Named { label: string; label_de: string | null; summary: string | null; summary_de: string | null; named_by_ai: boolean }
export interface Megatrend { id: number; label: string; label_de: string | null; summary: string | null; summary_de: string | null; phrases: string[]; rising: number; fading: number }
export type Category = 'technology' | 'regulation' | 'markets' | 'environment' | 'workforce' | 'finance'
export interface Trend extends Named {
  id: number; category: Category | null; phrases: string[]; languages: string[]
  /** the window: the same companies (panel) in base_year and in the list's year */
  base_year: number; share_before: number | null
  /** significant rising topics taken up by largely the same companies (a common cause, e.g. one new reporting duty) */
  co: { id: number; label: string }[]
  companies: number; base: number; share: number | null; panel: number; panel_before: number | null; panel_now: number | null; gained: number; lost: number; change: number | null
  /** net change the companies' general take-up of words would give, and the change beyond it (share of the panel) */
  expected: number | null; excess: number | null; q_value: number | null
  p_value: number | null; significant: boolean; direction: 'rising' | 'fading'; risk_share: number | null
  series: YearCount[]; strongest_in: { scope: string; name: string; change: number } | null; spread: number; stage: Stage
}
export interface TrendList {
  scope: string; scope_name: string; year: number | null; base_year: number | null; companies: number | null; panel: number | null
  categories: Record<Category, string>; rings: { growing: number; established: number }; themes: Trend[]; method: string; named_note: string | null
}
export interface Scope { scope: string; name: string; level: 'all' | 'sector' | 'group' | 'country'; years: { year: number; base_year: number; companies: number; panel: number | null }[] }
export interface Scopes { computed_at: string | null; themes: number; min_panel: number; window: number; scopes: Scope[] }
export interface Mention {
  company_id: string; name: string; slug: string; year: number; filing_id: string; page: number | null; at: number
  phrase: string | null; section: string | null; snippet: string; passages: number; new: boolean
}
export interface ThemeYear { year: number; companies: number; base: number; panel: number | null; panel_before?: number | null; panel_now?: number | null; gained: number | null; lost: number | null; expected: number | null; p_value: number | null; q_value?: number | null; risk_share: number | null; significant?: boolean }
export interface Quote { company_id: string; name: string; slug: string; year: number; filing_id: string; page: number | null; at: number; phrase: string | null; section: string | null; snippet: string }
/** a topic over the trend window: the same companies (panel) in base_year and in the year shown */
export interface ThemeWindow { base_year: number; panel: number; panel_before: number; panel_now: number; gained: number; lost: number; q_value: number | null; q_binom: number | null; q_perm: number | null; clusters: number | null; stability: number | null; windows_agree: number | null; windows_tested: number | null; significant: boolean; direction: 'rising' | 'fading'; co: { id: number; label: string }[] }
export interface ThemeDetail extends Named {
  quotes: Quote[]; named_note: string | null; window: ThemeWindow | null
  id: number; phrases: string[]; languages: string[]; scope: string; scope_name: string; year: number | null
  series: ThemeYear[]; sectors: (ThemeYear & { scope: string; name: string })[]; mentions: Mention[]; mentions_total: number; method: string
}
export interface CompanyTrendRow extends Named {
  id: number; share: number | null; companies: number; base: number; change: number | null; risk_share: number | null
  passage: { filing_id: string; page: number | null; at: number; phrase: string | null; section: string | null; snippet: string; passages: number } | null
}
export interface CompanyTrends { company_id: string; year: number | null; trend_year?: number | null; base_year?: number | null; scope: string; scope_name?: string; named: CompanyTrendRow[]; not_named: CompanyTrendRow[]; method: string }

export type Phase = 'trigger' | 'peak' | 'trough' | 'slope' | 'plateau' | 'unknown'
export interface PhaseReason { text: string; holds: boolean | null; metric?: string; value?: number; threshold?: number }
export interface SignalMonth {
  month: string; partial: boolean; research: number; research_sample: number; research_share: number | null; research_estimate: number | null
  media: number; media_total: number; media_share: number | null; tone: number | null
}
export interface Evidence { ref: string; title: string; url: string; published: string; source: string; similarity: number }
export interface ThemeSignals {
  id: number; label: string; megatrend: { id: number; label: string; phase: Phase } | null
  series: SignalMonth[]; evidence: { papers: Evidence[]; headlines: Evidence[] }
  phase: { name: Phase; score: number | null; reasons: PhaseReason[] } | null; phases: Phase[]; method: string
  sources: { name: string; url: string; license: string; note?: string }[]
}
export interface PhaseRow { id: number; phase: Phase; score: number | null }
export interface PhaseList { counts: Record<Phase, number>; themes: PhaseRow[]; phases: Phase[] }

/** Name of a phase in the site language (t from useT in a component). */
export const phaseLabel = (t: T): Record<Phase, string> => ({
  trigger: t('Trigger', 'Auslöser'), peak: t('Peak of attention', 'Gipfel der Aufmerksamkeit'), trough: t('Trough', 'Tal'),
  slope: t('Slope', 'Anstieg'), plateau: t('Plateau', 'Plateau'), unknown: t('Unknown', 'Unbekannt'),
})
/** The same, in this tab's language at the moment it is read (for code without t). */
export const PHASE_LABEL: Record<Phase, string> = {
  get trigger() { return phaseLabel(tr).trigger },
  get peak() { return phaseLabel(tr).peak },
  get trough() { return phaseLabel(tr).trough },
  get slope() { return phaseLabel(tr).slope },
  get plateau() { return phaseLabel(tr).plateau },
  get unknown() { return phaseLabel(tr).unknown },
}

/** Queries carry the site language (lib/i18n): the server writes method, segments and sector names in it. */
export const qt = {
  signals: (id: number, lang: Lang = currentLang()) => queryOptions({ queryKey: ['trends', 'signals', id, lang], queryFn: () => get<ThemeSignals>(`/v1/trends/${id}/signals?lang=${lang}`), staleTime: 3_600_000 }),
  phases: (scope = 'all', lang: Lang = currentLang()) => queryOptions({ queryKey: ['trends', 'phases', scope, lang], queryFn: () => get<PhaseList>(`/v1/trends/signals/phases?scope=${encodeURIComponent(scope)}&lang=${lang}`), staleTime: 3_600_000 }),
  scopes: (lang: Lang = currentLang()) => queryOptions({ queryKey: ['trends', 'scopes', lang], queryFn: () => get<Scopes>(`/v1/trends/scopes?lang=${lang}`), staleTime: 3_600_000 }),
  list: (scope: string, year?: number, lang: Lang = currentLang()) => queryOptions({
    queryKey: ['trends', 'list', scope, year ?? null, lang],
    queryFn: () => get<TrendList>(`/v1/trends?scope=${encodeURIComponent(scope)}&all_themes=true${year ? `&year=${year}` : ''}&lang=${lang}`),
    staleTime: 3_600_000, placeholderData: keepPreviousData,
  }),
  theme: (id: number, scope: string, limit = 60, lang: Lang = currentLang()) => queryOptions({
    queryKey: ['trends', 'theme', id, scope, limit, lang],
    queryFn: () => get<ThemeDetail>(`/v1/trends/${id}?scope=${encodeURIComponent(scope)}&limit=${limit}&lang=${lang}`),
    staleTime: 3_600_000, placeholderData: keepPreviousData,
  }),
  company: (id: string, lang: Lang = currentLang()) => queryOptions({ queryKey: ['trends', 'company', id, lang], queryFn: () => get<CompanyTrends>(`/v1/companies/${id}/trends?lang=${lang}`), staleTime: 3_600_000 }),
}

/** Section key of the report as a reader says it. */
export const sectionName = (s: string | null, t: T = tr) =>
  s === 'risk_factors' ? t('Risks', 'Risiken') : s === 'outlook' ? t('Outlook', 'Prognose') : s === 'business' ? t('Business', 'Geschäftstätigkeit')
    : s === 'mdna' ? t('Management report', 'Lagebericht') : t('Report', 'Bericht')

/** Change of a share in percentage points, signed ("+6 pts", German "+6 Pp."). */
export const pts = (x: number | null | undefined) =>
  x === null || x === undefined ? '—' : `${x > 0 ? '+' : ''}${fixed(x * 100, Math.abs(x) < 0.095 ? 1 : 0)} ${currentLang() === 'de' ? 'Pp.' : 'pts'}`
