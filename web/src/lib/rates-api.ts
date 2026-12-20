/* FX reference rates and government yield curves (app/routers/rates.py), issuer instruments and debt (app/routers/instruments.py). */
import { queryOptions } from '@tanstack/react-query'

import { API_URL } from '#/lib/api'
import { fixed } from '#/lib/format'
import { numLocale, scale, apiFetch } from '#/lib/i18n'

export interface Source { name: string; url: string; licence: string }
export interface FxLatest { date: string; base: string; rates: Record<string, number>; source: Source; note: string | null }
export interface FxSeries { base: string; currency: string; unit: string; observations: [string, number][]; source: Source; note: string | null }
export interface CurvePoint { tenor_months: number; value: number }
export interface CurveMeta { id: string; label: string; source: string; source_url: string; licence: string; kind: string; currency: string; country: string | null }
export interface CurveSnapshot { date: string; points: CurvePoint[] }
export interface CurveList extends CurveMeta { latest: CurveSnapshot | null }
export interface CurveDetail extends CurveMeta, CurveSnapshot { compare: (CurveSnapshot & { shift: string })[] }

export interface Instrument {
  isin: string; lei: string; issuer_name: string | null; issuer_relation: 'self' | 'subsidiary'; full_name: string | null
  short_name: string | null; cfi: string | null; asset_class: 'equity' | 'debt' | 'other'; debt_type: string | null
  currency: string | null; maturity_date: string | null; fixed_rate: number | null; floating: Record<string, string> | null
  seniority: string | null; nominal_total: number | null; nominal_unit: number | null; first_trade_date: string | null
  termination_date: string | null; venues: string[]; status: 'active' | 'terminated'; rca: string | null
}
export interface Lookup { looked_at: string; leis: number; records: number; instruments: number; truncated: boolean }
export interface Instruments { company: { id: string; slug: string; name: string }; lookup: Lookup | null; count: number; items: Instrument[]; sources: Source[]; note: string }
export interface DebtCurrency {
  currency: string; count: number; nominal_total: number; weighted_coupon_pct: number | null; weighted_years_to_maturity: number | null
  perpetual_or_undated: number; ladder: { year: number; count: number; nominal_total: number }[]
}
export interface Debt {
  company: { id: string; slug: string; name: string }; lookup: Lookup | null; as_of: string; by_currency: DebtCurrency[]
  issuers: { lei: string; name: string; relation: string; count: number }[]; sources: Source[]; note: string
  terminated_before_maturity: number
}

export class HttpError extends Error { constructor(public status: number) { super(String(status)) } }
async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new HttpError(res.status)
  return res.json() as Promise<T>
}
const noRetry404 = (n: number, e: unknown) => !(e instanceof HttpError && e.status === 404) && n < 2

export const qRates = {
  fxLatest: (base = 'EUR') => queryOptions({ queryKey: ['fx-latest', base], queryFn: () => getJson<FxLatest>(`/v1/rates/fx/latest?base=${base}`), retry: noRetry404, staleTime: 600_000 }),
  fx: (currency: string, base: string, start?: string) => queryOptions({
    queryKey: ['fx', currency, base, start],
    queryFn: () => getJson<FxSeries>(`/v1/rates/fx?currency=${currency}&base=${base}${start ? `&start=${start}` : ''}`),
    retry: noRetry404, staleTime: 600_000, enabled: !!currency && currency !== base,
  }),
  curves: () => queryOptions({ queryKey: ['curves'], queryFn: () => getJson<CurveList[]>('/v1/rates/curves'), staleTime: 600_000 }),
  curve: (id: string) => queryOptions({ queryKey: ['curve', id], queryFn: () => getJson<CurveDetail>(`/v1/rates/curves/${id}?compare=1m,1y`), retry: noRetry404, staleTime: 600_000, enabled: !!id }),
  debt: (key: string) => queryOptions({ queryKey: ['debt', key], queryFn: () => getJson<Debt>(`/v1/companies/${encodeURIComponent(key)}/debt`), retry: noRetry404, enabled: !!key }),
  instruments: (key: string, assetClass: string) => queryOptions({
    queryKey: ['instruments', key, assetClass],
    queryFn: () => getJson<Instruments>(`/v1/companies/${encodeURIComponent(key)}/instruments?asset_class=${assetClass}`),
    retry: noRetry404, enabled: !!key,
  }),
}

export const fmtTenor = (m: number) => (m < 12 ? `${m}M` : `${m / 12}Y`)
export const fmtAmount = (v: number | null) =>
  v == null ? '—' : v >= 1e9 ? `${fixed(v / 1e9, 2)}\u00a0${scale('bn')}` : v >= 1e6 ? `${fixed(v / 1e6, 1)}\u00a0${scale('m')}` : v.toLocaleString(numLocale())
