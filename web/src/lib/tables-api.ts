/* Extracted report tables + reported KPIs. Routes: app/routers/tables.py */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export interface DocTable {
  id: string; filing_id: string; ordinal: number; page: number | null; char_offset: number | null
  caption: string | null; unit_text: string | null; currency: string | null; n_rows: number; n_cols: number
  header: string[][]; rows: string[][] | null; method: string; quality: number; kpis: string[]
}
export interface KpiCell {
  value: number; unit: string; reported_value: string; reported_unit: string | null; row_label: string; page: number | null
  filing_id: string; table_id: string; confidence: number; check_source: boolean; alternatives: number; xbrl_check: string | null
}
export interface KpiRow { code: string; label: string; category: string; values: Record<string, KpiCell> }
export interface KpisReported { catalog_version: string; years: number[]; items: KpiRow[] }

async function get<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new Error(String(res.status))
  return res.json() as Promise<T>
}

export const qt = {
  filingTables: (id: string) => queryOptions({ queryKey: ['filing-tables', id], queryFn: () => get<DocTable[]>(`/v1/filings/${id}/tables?min_quality=0.5`), staleTime: 300_000 }),
  kpisReported: (companyId: string) => queryOptions({ queryKey: ['kpis-reported', companyId], queryFn: () => get<KpisReported>(`/v1/companies/${companyId}/kpis-reported`), staleTime: 300_000, retry: false }),
}

/** CSV of one table (header rows + body rows), RFC 4180 quoting. */
export function tableCsv(t: DocTable): string {
  const esc = (c: string) => (/[",\n]/.test(c) ? `"${c.replace(/"/g, '""')}"` : c)
  return [...t.header, ...(t.rows ?? [])].map((r) => r.map((c) => esc(c ?? '')).join(',')).join('\n')
}
