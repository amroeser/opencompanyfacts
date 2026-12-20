/* Sanctions and export-control screening. Backend: app/routers/sanctions.py.
 * Automatic screening, not legal advice: only identifier matches are hits, name matches are unchecked hints. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export interface SanctionsEntry {
  id: number; list: string; list_name: string; authority: string; kind: 'sanctions' | 'export_control'
  source_id: string; name: string; entity_type: string; programs: string[]; countries: string[]
  listed_on: string | null; source_url: string | null
}
export interface SanctionsMatch {
  subject_kind: 'company' | 'subsidiary' | 'holder' | 'supplier' | 'customer' | 'person'
  subject_label: string; subject_name: string; match_kind: 'identifier' | 'name'; identifier: string | null
  score: number; reasons: string[]; first_seen: string; entry: SanctionsEntry
}
export interface SanctionsScreening {
  company_id: string; note: string; method: string; status: 'hit' | 'hint' | 'clear'
  hits: SanctionsMatch[]; hints: SanctionsMatch[]; hint_min_score: number; checked_at: string | null
  lists: { list: string; authority: string; name: string; status: string; entries: number; fetched_at: string | null }[]
}

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}

export const sq = {
  screening: (slug: string) =>
    queryOptions({ queryKey: ['sanctions-screening', slug], queryFn: () => get<SanctionsScreening>(`/v1/companies/${slug}/sanctions-screening`), staleTime: 600_000, retry: false }),
}
