/* Public procurement API client (USAspending, TED). Routes: app/routers/procurement.py */
import { queryOptions } from '@tanstack/react-query'

import { API_URL, ApiError } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export type ProcSource = 'usaspending' | 'ted'
export interface ProcPart { source: ProcSource; currency: string | null; amount: number | null; awards: number; unvalued: number }
export interface ProcYear {
  year: number; parts: ProcPart[]; awards: number; total: number | null; total_currency: string; total_complete: boolean
  revenue: number | null; revenue_currency: string | null; share_of_revenue: number | null; note: string | null
}
export interface ProcGroup {
  source: ProcSource; currency: string | null; amount: number | null; awards: number
  agency?: string | null; buyer_country?: string | null
  category_scheme?: 'naics' | 'psc' | 'cpv'; category_code?: string; category_label?: string | null
}
export interface ProcAward {
  source: ProcSource; award_ref: string | null; title: string | null; buyer_name: string | null; buyer_country: string | null
  agency: string | null; award_date: string; end_date: string | null; amount: number | null; currency: string | null
  amount_basis: 'obligated' | 'notice_total' | 'none'; basis_label: string; notice_amount: number | null; winners: number
  category_scheme: string | null; category_code: string | null; category_label: string | null; source_url: string | null
  supplier_name: string; supplier_country: string | null; match_method: string | null
}
export interface ProcSupplier {
  source: ProcSource; name: string; country_code: string | null; match_method: string; match_basis: string | null
  method_label: string | null; awards: number
}
export interface ProcCoverage { source: ProcSource; name: string; covered_from: string | null; covered_to: string | null; last_run_at: string | null; licence: string }
export interface CompanyProcurement {
  company: { id: string; slug: string; name: string; country_code: string | null }
  suppliers: ProcSupplier[]; by_year: ProcYear[]; by_agency: ProcGroup[]; by_category: ProcGroup[]; awards: ProcAward[]
  review_candidates: number; coverage: ProcCoverage[]; licences: Record<string, string>; note: string
}

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json() as Promise<T>
}

export const qProcurement = {
  company: (id: string) =>
    queryOptions({ queryKey: ['company-procurement', id], queryFn: () => get<CompanyProcurement>(`/v1/companies/${id}/procurement`), staleTime: 300_000 }),
}

export const SOURCE_LABEL: Record<ProcSource, string> = { usaspending: 'USAspending', ted: 'TED' }
