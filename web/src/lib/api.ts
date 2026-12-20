/**
 * Thin API client for the slice. Types mirror app/main.py; at milestone 2 this file is
 * replaced by a client generated from /v1/openapi.json (@hey-api/openapi-ts).
 */
import { type FetchQueryOptions, type QueryClient, queryOptions } from '@tanstack/react-query'

import { tr, apiFetch } from '#/lib/i18n'

export const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8765'

export interface CompanyHit { id: string; slug: string; name: string; country_code: string | null; lei: string | null; meta: string; logo_url?: string | null }
export interface Company {
  id: string; slug: string; name: string; legal_name: string | null; country_code: string | null; country_name: string | null
  lei: string | null; cik: string | null; description: string | null; listing_status: string
  filings_count: number; filings_by_year: Record<string, number>; latest_annual_report_id: string | null
  industry?: { label: string; code?: string | null; scheme?: string | null; source?: string | null; url?: string | null } | null
  sources?: { key: string; name: string; role: string; filings: number; licence?: string | null; url?: string | null }[]
  ticker?: string | null; mic?: string | null; isins?: string[]; figi?: string | null; composite_figi?: string | null
  listings?: { ticker: string; mic?: string | null; is_primary: boolean }[]
  registry_ids?: { scheme: string; label: string; value: string; url?: string | null }[]
  homepage_url?: string | null; homepage_source?: string | null
  logo?: { url: string; licence?: string | null; attribution?: string | null; source_url?: string | null } | null
}
export interface Filing {
  id: string; company_id: string; company_name: string; company_slug: string; title: string
  type_code: string | null; type_name: string | null; type_description: string | null
  released_at: string; fiscal_year: number | null; fiscal_period: string | null; period_end: string | null
  status: string; source_name: string; source_licence: string; source_url: string; has_text: boolean; char_count: number | null
  /** file format of the original (PDF, XHTML (iXBRL), ESEF (iXBRL), HTML …), extension and size in bytes when stored */
  file_format?: string | null; file_extension?: string | null; file_size?: number | null
}
export interface SearchHit {
  chunk_id: string; filing_id: string; filing_title: string; company_name: string; company_slug: string
  section_path: string[]; char_start: number; snippet: string; rank: number; page_from?: number | null; page_to?: number | null
}

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message) }
}

async function get<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`, init)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

export async function getMarkdown(id: string, offset = 0, limit = 60_000) {
  const res = await apiFetch(`${API_URL}/v1/filings/${id}/markdown?offset=${offset}&limit=${limit}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  const next = res.headers.get('x-next-offset')
  return { text: await res.text(), total: Number(res.headers.get('x-total-chars') ?? 0), nextOffset: next ? Number(next) : null }
}

// a 404 is an answer, not a failure: never retry it
const retry = (n: number, e: unknown) => !(e instanceof ApiError && e.status === 404) && n < 2

export const q = {
  autocomplete: (term: string) =>
    queryOptions({ queryKey: ['autocomplete', term], queryFn: () => get<CompanyHit[]>(`/v1/companies/autocomplete?q=${encodeURIComponent(term)}`), enabled: term.trim().length > 0, staleTime: 60_000 }),
  company: (slug: string) => queryOptions({ queryKey: ['company', slug], queryFn: () => get<Company>(`/v1/companies/${encodeURIComponent(slug)}`), retry }),
  companyFilings: (id: string) => queryOptions({ queryKey: ['company-filings', id], queryFn: () => get<Filing[]>(`/v1/companies/${id}/filings?limit=200`) }),
  filing: (id: string) => queryOptions({ queryKey: ['filing', id], queryFn: () => get<Filing>(`/v1/filings/${id}`), retry }),
  search: (term: string, company?: string) =>
    queryOptions({ queryKey: ['search', term, company], queryFn: () => get<SearchHit[]>(`/v1/search?q=${encodeURIComponent(term)}&k=20${company ? `&company=${company}` : ''}`), enabled: term.trim().length > 1 }),
}

export const documentUrl = (id: string) => `${API_URL}/v1/filings/${id}/document`

// --- --- (S04 filings browse, S05 viewer). Append-only block; types follow 
export interface Stats { filings: number; companies: number; countries: number; sources: number; latest_filing_at: string | null }
export interface FilingListItem extends Filing { country_code: string | null; language_code?: string | null }
export interface FilingPage { total: number; items: FilingListItem[] }
export interface FilingTypeRef { code: string; name: string; description: string; category_key: string; category_name: string }
export interface Neighbors { previous: { id: string; title: string } | null; next: { id: string; title: string } | null }
export interface FilingFilters { country?: string[]; type?: string[]; format?: string[]; from?: string; to?: string; company_q?: string }

async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

/** Query string for GET /v1/filings; countries are sent comma-separated. */
export function filingsQueryString(f: FilingFilters, offset: number, limit: number): string {
  const p = new URLSearchParams()
  if (f.country?.length) p.set('country', f.country.join(','))
  if (f.type?.length) p.set('type', f.type.join(','))
  if (f.format?.length) p.set('format', f.format.join(','))
  if (f.from) p.set('from', f.from)
  if (f.to) p.set('to', f.to)
  if (f.company_q) p.set('company_q', f.company_q)
  p.set('limit', String(limit))
  p.set('offset', String(offset))
  return p.toString()
}

const retryUnless404C = (n: number, e: unknown) => !(e instanceof ApiError && e.status === 404) && n < 2

export const qc = {
  stats: () => queryOptions({ queryKey: ['stats'], queryFn: () => getJson<Stats>('/v1/stats'), staleTime: 60_000, retry: retryUnless404C }),
  filingTypes: () => queryOptions({ queryKey: ['filing-types'], queryFn: () => getJson<FilingTypeRef[]>('/v1/filing-types'), staleTime: 300_000, retry: retryUnless404C }),
  filingsPage: (f: FilingFilters, offset: number, limit = 25) =>
    queryOptions({ queryKey: ['filings', f, offset, limit], queryFn: () => getJson<FilingPage>(`/v1/filings?${filingsQueryString(f, offset, limit)}`), retry: retryUnless404C }),
  neighbors: (id: string) => queryOptions({ queryKey: ['neighbors', id], queryFn: () => getJson<Neighbors>(`/v1/filings/${id}/neighbors`), retry: retryUnless404C }),
  // all countries that have companies, from the directory facets (the company list itself is paginated)
  countries: () => queryOptions({ queryKey: ['companies-all'], queryFn: async () => { const f = await getJson<{ countries: { value: string; label: string; count: number }[] }>('/v1/company-facets'); return { total: f.countries.length, items: f.countries.map((c) => ({ id: c.value, slug: c.value, name: c.label, country_code: c.value, lei: null, meta: tr(`${c.count} companies`, `${c.count} Unternehmen`) })) as CompanyHit[] } }, staleTime: 300_000, retry: retryUnless404C }),
}
// --- end ---

// --- --- company tabs. Routes may 404 until the backend lands; UIs degrade gracefully.
export interface FilingCategoryCount { key: string; name: string; count: number }
export interface FilingTypeInfo { code: string; name: string; description: string; category_key: string; category_name: string }
export interface KeyFigureItem { code: string; label: string; value: number; source_filing_id: string; concept: string; method?: string | null; page?: number | null }
export interface KeyFigures { fiscal_year: number; period_end: string; currency: string; items: KeyFigureItem[] }
export interface FinancialCell { value: number; source_filing_id: string; concept: string; qc_flags: string[] }
export interface FinancialRow { code: string; label: string; statement: string; depth: number; values: Record<string, FinancialCell> }
export interface FinancialSource { fiscal_year: number; filing_id: string; title: string; released_at: string }
export interface Financials { currency: string; years: number[]; rows: FinancialRow[]; sources: FinancialSource[] }
export interface CompanyFilingFilters { category?: string; type?: string[]; format?: string[]; from?: string; to?: string; year?: number }

const noRetryB = (n: number, e: unknown) => !(e instanceof ApiError && (e.status === 404 || e.status === 405)) && n < 1

function qs(params: Record<string, string | number | undefined>) {
  const p = Object.entries(params).filter(([, v]) => v !== undefined && v !== '')
  return p.length ? `?${p.map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')}` : ''
}

export const qb = {
  filingCategories: (companyId: string) =>
    queryOptions({ queryKey: ['company-filing-categories', companyId], queryFn: () => get<FilingCategoryCount[]>(`/v1/companies/${companyId}/filing-categories`), retry: noRetryB, enabled: !!companyId }),
  filingTypes: () => queryOptions({ queryKey: ['filing-types'], queryFn: () => get<FilingTypeInfo[]>('/v1/filing-types'), retry: noRetryB, staleTime: 3_600_000 }),
  companyFilings: (companyId: string, f: CompanyFilingFilters) =>
    queryOptions({
      queryKey: ['company-filings-filtered', companyId, f],
      queryFn: () => get<Filing[]>(`/v1/companies/${companyId}/filings${qs({ category: f.category, type: f.type?.join(','), format: f.format?.join(','), from: f.from, to: f.to, year: f.year, limit: 200 })}`),
      enabled: !!companyId,
    }),
  keyFigures: (companyId: string) =>
    queryOptions({ queryKey: ['key-figures', companyId], queryFn: () => get<KeyFigures>(`/v1/companies/${companyId}/key-figures`), retry: noRetryB, enabled: !!companyId }),
  financials: (companyId: string) =>
    queryOptions({ queryKey: ['financials', companyId], queryFn: () => get<Financials>(`/v1/companies/${companyId}/financials`), retry: noRetryB, enabled: !!companyId }),
  peers: (companyId: string) =>
    queryOptions({ queryKey: ['peers', companyId], queryFn: () => get<CompanyHit[]>(`/v1/companies/${companyId}/peers`), retry: noRetryB, enabled: !!companyId }),
}
// --- end ---

// --- v3 --- Every route may 404 on an older backend;
// callers treat 404/405/501 as "not available yet" and degrade gracefully.
const notReady = (e: unknown) => e instanceof ApiError && [404, 405, 422, 501].includes(e.status)
const retryV3 = (n: number, e: unknown) => !notReady(e) && n < 1
export const isNotReady = notReady

function qs3(params: Record<string, string | number | undefined | null>) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}

/* financials v3 */
export type FinView = 'standardized' | 'as_reported'
export type FinStatement = 'IS' | 'BS' | 'CF' | 'CI' | 'EQ' | 'all'
export type FinPeriod = 'annual' | 'interim'
export interface PeriodRef { key: string; fiscal_year: number | null; fiscal_period: string | null; period_end: string | null }
export interface FinCellV3 { value: number; source_filing_id?: string; concept?: string | null; method?: string | null; qc_flags?: string[]; page?: number | null }
export interface FinRowV3 { code: string; label: string; statement: string; depth: number; parent_code?: string | null; unit_kind?: string | null; is_derived?: boolean; values: Record<string, FinCellV3> }
export interface FinSourceV3 { fiscal_year: number; fiscal_period?: string | null; filing_id: string; title: string; released_at: string }
export interface RatioValue { value: number | null; inputs?: Record<string, number | null>; null_reason?: string | null }
export interface Ratio { code: string; label: string; formula?: string; unit?: string; values: Record<string, RatioValue> }
/** Provenance of one standardised input value (fix:trust "explain this number"). */
export interface SourceCell { value: number; label: string; filing_id: string | null; method: string | null; page: number | null; concept: string | null; period_end: string | null; known_from?: string | null; qc_flags?: string[] }
export interface SourceFiling { title: string; released: string | null; type_code: string | null; source: string | null }
export interface Ratios { years: number[]; ratios: Ratio[]; sources?: Record<string, Record<string, SourceCell>>; filings?: Record<string, SourceFiling> }
export interface SegmentMember { member: string; label: string; values: Record<string, Record<string, number>> }
export interface SegmentAxis { axis: string; label: string; members: SegmentMember[] }
export interface Segments { axes: SegmentAxis[] }
export interface AsReportedLine { concept: string; label: string; depth: number; order?: number; is_total?: boolean; is_abstract?: boolean; is_extension?: boolean; line_item_code?: string | null; values: Record<string, number | null> }
/** As-reported period: duration {start, end, months} or instant {end}; older shapes: string or PeriodRef. */
export interface RawPeriod { key: string; start?: string | null; end?: string | null; months?: number | null; fiscal_year?: number | null; fiscal_period?: string | null; period_end?: string | null }
export interface AsReportedStatement { role: string; statement: string; title: string; periods: (string | RawPeriod)[]; lines: AsReportedLine[]; source_filing_id?: string }
export interface FinancialsV3Raw {
  currency?: string | null; template?: string | null; years?: number[]; periods?: PeriodRef[]
  rows?: FinRowV3[]; sources?: FinSourceV3[]; ratios?: Ratios | Ratio[]; segments?: Segments; statements?: AsReportedStatement[]; revisions?: unknown[]
  filing?: { id: string; title: string; period_end?: string | null; type_code?: string | null } | null
  filings?: { id: string; title: string; period_end?: string | null; type_code?: string | null }[]
}
/** Normalised for the UI: periods always present, keys match the row value keys. */
export interface FinancialsV3 extends FinancialsV3Raw { periods: PeriodRef[] }

export function periodLabel(p: PeriodRef) {
  if (p.fiscal_period === 'AT') return p.period_end ?? p.key
  if (p.fiscal_period === 'Q' || (p.fiscal_period && /^\d+M$/.test(p.fiscal_period) && p.fiscal_period !== '9M')) return `${p.fiscal_period === 'Q' ? '3M' : p.fiscal_period} to ${p.period_end ?? ''}`.trim()
  if (p.fiscal_period && p.fiscal_period !== 'FY') return `${p.fiscal_period} ${p.fiscal_year ?? ''}`.trim()
  return p.fiscal_year ? `FY${p.fiscal_year}` : p.key
}

const MONTHS_TO_PERIOD: Record<number, string> = { 12: 'FY', 6: 'H1', 3: 'Q', 9: '9M' }

export function toPeriodRef(p: string | RawPeriod | PeriodRef): PeriodRef {
  if (typeof p !== 'string') {
    if ('fiscal_year' in p && p.fiscal_year != null) return { key: p.key, fiscal_year: p.fiscal_year, fiscal_period: p.fiscal_period ?? null, period_end: p.period_end ?? null }
    const end = (p as RawPeriod).end ?? null
    const months = (p as RawPeriod).months ?? null
    const year = end ? Number(end.slice(0, 4)) : null
    // instants (balance sheet) carry only the date; durations carry their length in months
    if (!months) return { key: p.key, fiscal_year: year, fiscal_period: 'AT', period_end: end }
    return { key: p.key, fiscal_year: year, fiscal_period: MONTHS_TO_PERIOD[months] ?? `${months}M`, period_end: end }
  }
  const m = /^(\d{4})(?:-(FY|H1|H2|Q1|Q2|Q3|Q4|9M))?$/.exec(p)
  return { key: p, fiscal_year: m ? Number(m[1]) : null, fiscal_period: m ? (m[2] ?? 'FY') : null, period_end: /^\d{4}-\d{2}-\d{2}$/.test(p) ? p : null }
}

function normaliseFinancials(raw: FinancialsV3Raw): FinancialsV3 {
  let periods = raw.periods?.map((p) => ({ ...p, key: p.key ?? `${p.fiscal_year}-${p.fiscal_period ?? 'FY'}` }))
  if (!periods?.length) {
    // v2 shape: years + values keyed "2025"
    periods = (raw.years ?? []).map((y) => ({ key: String(y), fiscal_year: y, fiscal_period: 'FY', period_end: null }))
  }
  periods = [...periods].sort((a, b) => (b.period_end ?? `${b.fiscal_year}`).localeCompare(a.period_end ?? `${a.fiscal_year}`))
  return { ...raw, periods }
}

export interface FinQuery { view: FinView; statement: FinStatement; period: FinPeriod; filing?: string }

/* search v3 */
export type SearchMode = 'hybrid' | 'text' | 'vector'
export interface SearchHitV3 extends SearchHit { score?: number; mode?: string; filing_type?: string | null; released_at?: string | null; page_from?: number | null; page_to?: number | null }
export interface SearchQueryV3 { q: string; mode?: SearchMode; company?: string; type?: string; country?: string; from?: string; to?: string; k?: number }
export interface ChunkView { id?: string; chunk_id?: string; filing_id: string; content: string; char_start: number; char_end: number; page_from?: number | null; page_to?: number | null; section_path?: string[] }
/** previous/next: one chunk or, with context=N, a list (nearest last for previous). */
export interface ChunkContext { chunk: ChunkView; previous?: ChunkView | ChunkView[] | null; next?: ChunkView | ChunkView[] | null }

/* data */
export interface LineItemDef { code: string; name: string; statement: string; depth?: number; parent_code?: string | null; template?: string | null; description?: string | null; mappings?: { taxonomy: string; concept: string; priority?: number; mapping_version?: string }[] }
export interface QcFlag { company_id?: string; company_name?: string; company_slug?: string; line_item_code: string; label?: string; line_item_name?: string; fiscal_year: number; fiscal_period?: string; value: number; currency?: string; qc_flags?: string[]; flags?: string[]; reasons?: string[]; source_filing_id?: string; source_page?: number | null; reason?: string }
export interface ExportFile { name: string; table?: string | null; rows?: number | null; bytes?: number | null; sha256?: string | null; licence?: string | null; url?: string; created_at?: string | null; format?: string | null }
export interface ExportSnapshot { date: string; generated_at?: string | null; licence?: string | null; notes?: string | null; files: ExportFile[] }

async function getV3<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

export const q3 = {
  financials: (companyId: string, f: FinQuery) =>
    queryOptions({
      queryKey: ['financials-v3', companyId, f],
      queryFn: async () => normaliseFinancials(await getV3<FinancialsV3Raw>(`/v1/companies/${companyId}/financials${qs3({ view: f.view, statement: f.statement === 'all' ? undefined : f.statement, period: f.period, filing: f.view === 'as_reported' ? f.filing : undefined, include: 'revisions' })}`)),
      retry: retryV3, enabled: !!companyId,
    }),
  ratios: (companyId: string) =>
    queryOptions({ queryKey: ['ratios', companyId], queryFn: () => getV3<Ratios>(`/v1/companies/${companyId}/ratios`), retry: retryV3, enabled: !!companyId, staleTime: 120_000 }),
  segments: (companyId: string) =>
    queryOptions({ queryKey: ['segments', companyId], queryFn: () => getV3<Segments>(`/v1/companies/${companyId}/segments`), retry: retryV3, enabled: !!companyId, staleTime: 120_000 }),
  search: (s: SearchQueryV3) =>
    queryOptions({
      queryKey: ['search-v3', s],
      queryFn: () => getV3<SearchHitV3[]>(`/v1/search${qs3({ q: s.q, mode: s.mode, company: s.company, type: s.type, country: s.country, from: s.from, to: s.to, k: s.k ?? 20 })}`),
      enabled: s.q.trim().length > 1, retry: retryV3,
    }),
  chunk: (id: string) =>
    queryOptions({ queryKey: ['chunk', id], queryFn: () => getV3<ChunkContext>(`/v1/chunks/${id}?context=1`), retry: retryV3, staleTime: 300_000 }),
  lineItems: (statement?: string) =>
    queryOptions({ queryKey: ['line-items', statement], queryFn: () => getV3<LineItemDef[]>(`/v1/line-items${qs3({ statement })}`), retry: retryV3, staleTime: 300_000 }),
  qcFlags: () => queryOptions({ queryKey: ['qc-flags'], queryFn: () => getV3<QcFlag[]>('/v1/qc/flags'), retry: retryV3, staleTime: 60_000 }),
  exports: () => queryOptions({ queryKey: ['exports'], queryFn: () => getV3<ExportSnapshot[] | ExportFile[] | { items: ExportFile[] }>('/v1/exports'), retry: retryV3, staleTime: 60_000 }),
}

/* ESG KPIs (ESRS), panel shows only when the route answers 200 */
export interface EsgItem { code: string; label: string; value: number | string | null; unit?: string | null; source_filing_id?: string | null; concept?: string | null }
export interface EsgData { fiscal_year: number; items: EsgItem[] }
export const qEsg = (companyId: string) =>
  queryOptions({ queryKey: ['esg', companyId], queryFn: () => getV3<EsgData>(`/v1/companies/${companyId}/esg`), retry: false, enabled: !!companyId, staleTime: 300_000 })

export const companyFeedUrl = (companyId: string) => `${API_URL}/v1/companies/${companyId}/feed.atom`
export const filingsFeedUrl = (f: { country?: string; type?: string } = {}) => `${API_URL}/v1/feeds/filings.atom${qs3(f)}`
export const exportUrl = (e: ExportFile) => (e.url ? (e.url.startsWith('http') ? e.url : `${API_URL}${e.url.startsWith('/') ? '' : '/'}${e.url}`) : `${API_URL}/exports/${encodeURIComponent(e.name)}`)
// --- end v3 ---

// --- news ---
/** Another article of the same story (group=story) */
export interface NewsStorySource {
  id: string; company_slug: string; company_name: string; source_key: string; source_name: string; title: string; url: string
  published_at: string; language: string | null; tier: number | null
}
/** One event as several outlets (and companies) report it; scores 0-100, computed by the news clustering job */
export interface NewsStory {
  id: string; title: string; first_seen: string; last_seen: string
  item_count: number; publisher_count: number; company_count: number; in_list: number
  phase: 'breaking' | 'developing' | 'sustained' | 'settled'; velocity: number | null; velocity_level: 'normal' | 'elevated' | 'spike'; peak: number
  tier: number | null; event_type: string | null; event_label: string | null; importance: number | null; credibility: number | null
  more: NewsStorySource[]
}
export interface NewsItem {
  id: string; company_id: string; company_name: string; company_slug: string
  source_key: 'gdelt' | 'issuer_rss' | 'issuer_press'; source_name: string; title: string; url: string
  published_at: string; language: string | null; description: string | null; match_confidence: number
  story_id?: string | null; tier?: number | null; tier_label?: string | null; publisher_family?: string | null
  event_type?: string | null; event_label?: string | null; importance?: number | null; credibility?: number | null
  publisher_count?: number | null; story?: NewsStory | null
}
export interface NewsActivity { items_48h: number; families_48h: number; baseline_per_48h: number; ratio: number; level: 'normal' | 'elevated' | 'spike' }
export interface NewsList { total: number; attribution: string; items: NewsItem[]; sort?: NewsSort; group?: 'story' | null; activity?: NewsActivity | null }
export type NewsSort = 'date' | 'importance'
export interface NewsOptions { sort?: NewsSort; group?: 'story' }

const newsQs = (o: NewsOptions) => `${o.sort && o.sort !== 'date' ? `&sort=${o.sort}` : ''}${o.group ? `&group=${o.group}` : ''}`

export const qn = {
  companyNews: (id: string, limit = 20, offset = 0, opts: NewsOptions = {}) =>
    queryOptions({
      queryKey: ['company-news', id, limit, offset, opts.sort ?? 'date', opts.group ?? null],
      queryFn: () => get<NewsList>(`/v1/companies/${id}/news?limit=${limit}&offset=${offset}${newsQs(opts)}`),
      enabled: !!id,
      staleTime: 300_000,
      retry: (n: number, e: unknown) => !(e instanceof ApiError && e.status === 404) && n < 1,
    }),
}

// --- filters v4 --- document type (multi) + file format filters, shared by /filings and the company Filings tab
export const FILE_FORMATS = [
  { key: 'pdf', label: 'PDF' },
  { key: 'esef', label: 'ESEF / iXBRL' },
  { key: 'html', label: 'HTML' },
] as const
export type FileFormatKey = (typeof FILE_FORMATS)[number]['key']
const FORMAT_KEYS = new Set<string>(FILE_FORMATS.map((f) => f.key))

/** Parse a comma list / array search param into clean, unique, sorted values. */
export function parseList(v: unknown, re: RegExp, upper = false): string[] | undefined {
  const raw = Array.isArray(v) ? v : typeof v === 'string' ? v.split(',') : []
  const out = raw
    .filter((x): x is string => typeof x === 'string')
    .map((x) => (upper ? x.trim().toUpperCase() : x.trim().toLowerCase()))
    .filter((x) => re.test(x))
  return out.length ? [...new Set(out)].sort() : undefined
}
export const parseTypes = (v: unknown) => parseList(v, /^[A-Z0-9-]{1,20}$/, true)
export const parseFormats = (v: unknown) => parseList(v, /^[a-z]{2,8}$/)?.filter((x) => FORMAT_KEYS.has(x))
// --- end filters v4 ---

// --- --- sandboxed original (served by app/sandbox.py on its own origin, never on this one)
export interface OriginalInfo { renderable: boolean; sandbox_url: string | null; name: string; mime: string; stored: boolean; reason?: string | null }
export const originalQuery = (id: string) =>
  queryOptions({ queryKey: ['original', id], queryFn: () => get<OriginalInfo>(`/v1/filings/${id}/original`), retry, staleTime: 300_000 })
// --- end ---

/**
 * Route loader helper for the company tabs: starts the company and the tab's id-keyed queries at hover / navigation
 * time, all in parallel, instead of after render (slug -> company -> N queries). Does not block the navigation
 * (the tab shows its own skeletons). Browser only: API_URL is the API address as the browser sees it, which the
 * SSR server may not reach.
 */
export function prefetchCompanyTab(
  queryClient: QueryClient,
  slug: string,
  // biome-ignore lint/suspicious/noExplicitAny: any queryOptions(...) result; each keeps its own types at the use site
  queries: (id: string) => FetchQueryOptions<any, any, any, any>[] = () => [],
): void {
  if (typeof window === 'undefined') return
  void queryClient
    .ensureQueryData(q.company(slug))
    .then((c) => Promise.all(queries(c.id).map((o) => queryClient.prefetchQuery(o))))
    .catch(() => undefined)
}
