/* OICS (Open Industry Classification Standard, CC BY 4.0; credit in NOTICE) — taxonomy + our company classification. */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { type T, tr, apiFetch } from '#/lib/i18n'

export interface OicsNode {
  code: string; level: 'sector' | 'group' | 'industry' | 'class'; class_id?: string | null; name: string
  definition?: string | null; aliases: string[]; companies: number; children: OicsNode[]
}
export interface OicsTree { version: string; attribution: string; licence_url: string; classified_companies: number; sectors: OicsNode[] }
export interface OicsCompany { id: string; slug: string; name: string; country_code: string | null; oics_code: string; oics_name: string; confidence: number | null; method: string | null }
export interface OicsNodeDetail { node: OicsNode; path: OicsNode[]; total: number; companies: OicsCompany[]; attribution: string }
export interface CompanyOics {
  code: string; name: string; level: string; definition: string | null; path: OicsNode[]
  confidence: number | null; method: string | null; basis: string | null; version: string | null; attribution: string
}

class HttpError extends Error { constructor(public status: number) { super(String(status)) } }

async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new HttpError(res.status)
  return res.json() as Promise<T>
}
const noRetry404 = (n: number, e: unknown) => !(e instanceof HttpError && e.status === 404) && n < 2

export const qOics = {
  tree: (q?: string) => queryOptions({ queryKey: ['oics-tree', q ?? ''], queryFn: () => getJson<OicsTree>(`/v1/oics${q ? `?q=${encodeURIComponent(q)}` : ''}`), staleTime: 300_000, retry: noRetry404 }),
  node: (code: string, offset = 0) => queryOptions({ queryKey: ['oics-node', code, offset], queryFn: () => getJson<OicsNodeDetail>(`/v1/oics/${encodeURIComponent(code)}?limit=50&offset=${offset}`), retry: noRetry404 }),
  company: (key: string) => queryOptions({ queryKey: ['oics-company', key], queryFn: () => getJson<CompanyOics>(`/v1/companies/${encodeURIComponent(key)}/oics`), retry: noRetry404, staleTime: 300_000 }),
}

/** Path for display: an only child that repeats its parent's name is shown once (OICS pass-through rule). */
export function displayPath(path: { code: string; name: string }[]): { code: string; name: string }[] {
  return path.filter((p, i) => i === 0 || p.name !== path[i - 1].name)
}

/** Flatten the tree for selects (sectors, groups, industries, classes) with indentation depth. */
export function flattenTree(nodes: OicsNode[], depth = 0): { code: string; name: string; depth: number; companies: number }[] {
  return nodes.flatMap((n) => [{ code: n.code, name: n.name, depth, companies: n.companies }, ...flattenTree(n.children, depth + 1)])
}

export const METHOD_LABEL: Record<string, string> = {
  sic_crosswalk: 'SEC SIC code crosswalk',
  sic_text_refined: 'SEC SIC code refined by the annual report text',
  wikidata_crosswalk: 'Wikidata industry crosswalk',
  wikidata_text_refined: 'Wikidata industry refined by the annual report text',
  keyword: 'keyword rule',
  manual: 'manual',
}
export const METHOD_LABEL_DE: Record<string, string> = {
  sic_crosswalk: 'Überleitung aus dem SEC-SIC-Code',
  sic_text_refined: 'SEC-SIC-Code, verfeinert anhand des Geschäftsberichts',
  wikidata_crosswalk: 'Überleitung aus der Wikidata-Branche',
  wikidata_text_refined: 'Wikidata-Branche, verfeinert anhand des Geschäftsberichts',
  keyword: 'Stichwortregel',
  manual: 'manuell',
}

/** The classification method in the site language (unknown codes as they are). */
export function methodLabel(method: string, t: T = tr): string {
  return t(METHOD_LABEL[method] ?? method, METHOD_LABEL_DE[method] ?? method)
}
