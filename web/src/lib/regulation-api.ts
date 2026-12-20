/* Regulation radar API client. Routes: app/routers/regulation.py */
import { queryOptions } from '@tanstack/react-query'

import { API_URL, ApiError } from '#/lib/api'
import type { T } from '#/lib/i18n'
import { apiFetch } from '#/lib/i18n'

export type Jurisdiction = 'INT' | 'EU' | 'DE' | 'US'
export interface RegTopicRef { key: string; name: string; score: number }
export interface RegItem {
  id: string; title: string; url: string; published_at: string; source_key: string; source_name: string; authority: string
  jurisdiction: Jurisdiction; language: string | null; teaser: string | null; doc_ref: string | null; doc_type: string | null; topics: RegTopicRef[]
}
export interface RegList { total: number; items: RegItem[] }
export interface RegTopic { key: string; name: string; description: string; count: number }
export interface RegSource {
  key: string; name: string; authority: string; jurisdiction: Jurisdiction; access_method: string; url: string | null
  status: string; status_detail: string | null; terms_note: string | null; last_fetched_at: string | null; items: number
}
export interface CompanyRegulation {
  company_id: string
  profile: Record<string, unknown>
  applicable: { topic: string; name: string; jurisdictions: Jurisdiction[]; reasons: string[] }[]
  items: RegItem[]
  note: string
}
export interface RegFilters { topic?: string; source?: string; jurisdiction?: string; from?: string; q?: string }

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

const qs = (o: Record<string, string | number | undefined>) =>
  Object.entries(o).filter(([, v]) => v !== undefined && v !== '').map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`).join('&')

export const qReg = {
  list: (f: RegFilters, limit = 50, offset = 0) =>
    queryOptions({ queryKey: ['regulation', f, limit, offset], queryFn: () => get<RegList>(`/v1/regulation?${qs({ ...f, limit, offset })}`), staleTime: 60_000 }),
  topics: () => queryOptions({ queryKey: ['regulation-topics'], queryFn: () => get<RegTopic[]>('/v1/regulation/topics'), staleTime: 300_000 }),
  sources: () => queryOptions({ queryKey: ['regulation-sources'], queryFn: () => get<RegSource[]>('/v1/regulation/sources'), staleTime: 300_000 }),
  company: (id: string) => queryOptions({ queryKey: ['company-regulation', id], queryFn: () => get<CompanyRegulation>(`/v1/companies/${id}/regulation`), staleTime: 60_000 }),
}

/** English names (kept for pages that read them directly); jurisdictionLabel(t) gives them in the site language. */
export const JURISDICTION_LABEL: Record<Jurisdiction, string> = { INT: 'International', EU: 'European Union', DE: 'Germany', US: 'United States' }
export const jurisdictionLabel = (t: T): Record<Jurisdiction, string> => ({
  INT: t('International', 'International'), EU: t('European Union', 'Europäische Union'), DE: t('Germany', 'Deutschland'), US: t('United States', 'Vereinigte Staaten'),
})
