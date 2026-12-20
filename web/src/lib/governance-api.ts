/* Filing sections, people and governing bodies, red flags.
 * Backend: app/routers/governance.py. Kept apart from lib/api.ts so parallel work does not collide. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import type { T } from '#/lib/i18n'
import { apiFetch } from '#/lib/i18n'

export interface FilingSection {
  key: string; title: string; level: number; std_key: string | null
  char_start: number; char_end: number; chars: number; page_from: number | null; page_to: number | null
  method: 'section_path' | 'sec_item' | 'keyword'
}
export interface FilingSections {
  filing: { id: string; title: string; company: string; company_slug: string; has_text: boolean }
  sections: FilingSection[]
  standard: Record<string, string | null>
  standard_labels: Record<string, string>
}

export interface PersonSource {
  kind: 'sec_form345' | 'annual_report' | 'wikidata'; role: string; label: string; dates_note: string | null; confidence: number
  url?: string; accession?: string; filing_id?: string | null; filing_title?: string | null; page?: number | null; offset?: number | null
}
export interface Person { name: string; role: string; roles: string[]; body: string; former: boolean; from: string | null; to: string | null; sources: PersonSource[] }
export interface PeopleGroup { body: string; label: string; people: Person[] }
export interface People { company_id: string; groups: PeopleGroup[]; count: number; note: string }

export type Severity = 'high' | 'medium' | 'low'
export interface RedFlag {
  flag: string; fiscal_year: number | null; severity: Severity; title: string; explanation: string; rule: string
  evidence: Record<string, unknown> & { filing_id?: string; filing_title?: string; offset?: number | null; quote?: string | null }
  computed_at: string
}
export interface RedFlags { company_id: string; note: string; count: number; flags: RedFlag[] }
export interface RedFlagRow {
  company_id: string; slug: string; name: string; country_code: string | null; n: number; high: number; medium: number
  flags: { flag: string; severity: Severity; title: string; fiscal_year: number | null }[]
}
export interface RedFlagScreen { note: string; total: number; items: RedFlagRow[]; flag_counts: Record<string, number> }

const FLAGS: Record<string, [en: string, de: string]> = {
  non_reliance_8k: ['Non-reliance (8-K 4.02)', 'Frühere Abschlüsse nicht verlässlich (8-K 4.02)'],
  going_concern: ['Going-concern doubt', 'Zweifel an der Unternehmensfortführung'],
  altman_distress: ['Altman distress zone', 'Altman-Gefahrenzone'],
  beneish_m: ['Beneish M-score', 'Beneish-M-Score'],
  auditor_change_8k: ['Auditor change (8-K 4.01)', 'Prüferwechsel (8-K 4.01)'],
  auditor_change: ['Auditor change', 'Prüferwechsel'],
  late_annual_report: ['Late annual report', 'Verspäteter Geschäftsbericht'],
  annual_report_overdue: ['Annual report overdue', 'Geschäftsbericht überfällig'],
  amended_annual_report: ['Amended annual report', 'Geänderter Geschäftsbericht'],
  restated_values: ['Restated values', 'Korrigierte Vorjahreswerte'],
  qc_flags: ['Consistency check', 'Konsistenzprüfung'],
  sanctions_listed: ['On a sanctions list', 'Auf einer Sanktionsliste'],
  sanctions_subsidiary: ['Subsidiary on a sanctions list', 'Tochter auf einer Sanktionsliste'],
  sanctions_partner: ['Partner on a sanctions list', 'Partner auf einer Sanktionsliste'],
}
/** Red-flag names in the site language: flagLabels(t). */
export const flagLabels = (t: T): Record<string, string> =>
  Object.fromEntries(Object.entries(FLAGS).map(([k, [en, de]]) => [k, t(en, de)]))
/** The English names (keys for URL validation; kept for callers that have no t yet). */
export const FLAG_LABELS: Record<string, string> = flagLabels((en) => en)

async function get<T>(path: string): Promise<T> {
  const r = await apiFetch(`${API_URL}${path}`)
  if (!r.ok) throw new Error(`${r.status}`)
  return r.json() as Promise<T>
}

export const gq = {
  sections: (filingId: string) =>
    queryOptions({ queryKey: ['filing-sections', filingId], queryFn: () => get<FilingSections>(`/v1/filings/${filingId}/sections`), staleTime: 600_000, retry: false }),
  people: (slug: string, former = false) =>
    queryOptions({ queryKey: ['people', slug, former], queryFn: () => get<People>(`/v1/companies/${slug}/people${former ? '?include_former=true' : ''}`), staleTime: 300_000, retry: false }),
  redFlags: (slug: string) =>
    queryOptions({ queryKey: ['red-flags', slug], queryFn: () => get<RedFlags>(`/v1/companies/${slug}/red-flags`), staleTime: 300_000, retry: false }),
  screen: (p: { flag?: string[]; severity?: Severity; index?: string; country?: string; offset?: number }) => {
    const qs = new URLSearchParams()
    for (const f of p.flag ?? []) qs.append('flag', f)
    if (p.severity) qs.set('severity', p.severity)
    if (p.index) qs.set('index', p.index)
    if (p.country) qs.set('country', p.country)
    if (p.offset) qs.set('offset', String(p.offset))
    qs.set('limit', '50')
    return queryOptions({ queryKey: ['red-flag-screen', qs.toString()], queryFn: () => get<RedFlagScreen>(`/v1/red-flags/screen?${qs}`), staleTime: 300_000 })
  },
}
