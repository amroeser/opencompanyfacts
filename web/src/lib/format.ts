/**
 * One place for how numbers read in the app: a minus sign in front of the currency ("−$97.2 bn", not "$-97.2 bn"),
 * never "−0.0", a non-breaking space between a number and its unit so "12.3 %" and "4.2 bn" never break across lines,
 * and the site language's digit grouping and decimal mark ("1,234.5" / "1.234,5", lib/i18n). Formatters elsewhere
 * should call these.
 */
import { currentLang, numLocale, scale } from '#/lib/i18n'

const NB = ' '
const MINUS = '−'

/** x rounded to d decimals as text, without a negative zero, with a real minus sign. */
export function fixed(x: number, d = 1): string {
  const r = Number(x.toFixed(d))
  const v = Object.is(r, -0) || r === 0 ? 0 : r
  const s = Math.abs(v).toLocaleString(numLocale(), { minimumFractionDigits: d, maximumFractionDigits: d })
  return v < 0 ? `${MINUS}${s}` : s
}

/** A percentage given in percent: pct(12.345) -> "12.3 %". */
export const pct = (x: number | null | undefined, d = 1) => (x === null || x === undefined || Number.isNaN(x) ? '—' : `${fixed(x, d)}${NB}%`)

/** A percentage given as a fraction: frac(0.123) -> "12.3 %". */
export const frac = (x: number | null | undefined, d = 1) => (x === null || x === undefined || Number.isNaN(x) ? '—' : pct(x * 100, d))

/** Dollars, shortened: usd(-9.72e10) -> "−$97.2 bn" (German: "−97,2 Mrd. $"). */
export function usd(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—'
  const a = Math.abs(v)
  const sign = v < 0 && a >= 0.5 ? MINUS : ''
  const [n, u] = a >= 1e12 ? [fixed(a / 1e12, 2), scale('tn')] : a >= 1e9 ? [fixed(a / 1e9, 1), scale('bn')] : a >= 1e6 ? [fixed(a / 1e6, 1), scale('m')]
    : [a.toLocaleString(numLocale(), { maximumFractionDigits: 0 }), '']
  return currentLang() === 'de' ? `${sign}${n}${u ? NB + u : ''}${NB}$` : `${sign}$${n}${u ? NB + u : ''}`
}

/** A plain number with grouping: num(1234.5) -> "1,235". */
export const num = (v: number | null | undefined, digits = 0) => (v === null || v === undefined || Number.isNaN(v) ? '—' : fixed(v, digits))
