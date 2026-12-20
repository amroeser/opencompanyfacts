/* S03c statement table: sticky line-item column, mono right-aligned numbers, parentheses for negatives,
   "—" for not reported, QC-flagged cells with a warning background and tooltip, one source link per year. */
import { Link } from '@tanstack/react-router'
import { TriangleAlert } from 'lucide-react'
import { type ReactNode, useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'

import { type T, useT, numLocale } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import type { Financials } from '#/lib/api'
import { Tooltip, TooltipContent, TooltipTrigger } from '#/components/ui/tooltip'

export type Units = 'millions' | 'exact'

/** Per-share items (EPS, dividend per share) are never scaled to millions. */
export const isPerShare = (code: string) => code.startsWith('eps') || code.endsWith('_per_share')

export function formatAmount(v: number, units: Units, code = '') {
  const perShare = isPerShare(code)
  const n = units === 'millions' && !perShare ? v / 1_000_000 : v
  const digits = perShare ? 2 : units === 'millions' ? 1 : 0
  const s = Math.abs(n).toLocaleString(numLocale(), { maximumFractionDigits: digits, minimumFractionDigits: perShare ? 2 : 0 })
  return n < 0 ? `(${s})` : s
}

/**
 * A table region that scrolls sideways. With `endFirst` it starts scrolled to the right edge, so the newest period
 * (the rightmost column) is visible on load; it is pinned before paint (no visible jump) and pinned again whenever
 * `pinKey` changes (another statement, annual/quarterly). Soft fades on either edge show that more columns sit
 * off-screen; the left one starts after the sticky label column, which would otherwise hide the scroll position.
 */
export function ScrollRegion({ label, className, endFirst = false, pinKey, children }: {
  label: string; className?: string; endFirst?: boolean
  /** changes when the shown columns change, e.g. statement and period list */
  pinKey?: string
  children: ReactNode
}) {
  const ref = useRef<HTMLDivElement>(null)
  const [edges, setEdges] = useState({ left: false, right: false, at: 0 })
  const update = useCallback(() => {
    const el = ref.current
    if (!el) return
    const sticky = el.querySelector<HTMLElement>('th.sticky, td.sticky')
    const at = sticky ? sticky.offsetWidth : 0
    const left = el.scrollLeft > 2
    const right = el.scrollLeft < el.scrollWidth - el.clientWidth - 2
    setEdges((e) => (e.left === left && e.right === right && e.at === at ? e : { left, right, at }))
  }, [])
  // biome-ignore lint/correctness/useExhaustiveDependencies: pinKey is the trigger, not a value read here
  useLayoutEffect(() => {
    const el = ref.current
    if (el && endFirst) el.scrollLeft = el.scrollWidth
    update()
  }, [endFirst, pinKey, update])
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.addEventListener('scroll', update, { passive: true })
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => {
      el.removeEventListener('scroll', update)
      ro.disconnect()
    }
  }, [update])
  const fade = 'pointer-events-none absolute inset-y-0 z-20 w-8 from-card to-transparent transition-opacity duration-150'
  return (
    <div className={cn('relative', className)}>
      <div ref={ref} className="overflow-x-auto overscroll-x-contain" tabIndex={0} role="region" aria-label={label}>
        {children}
      </div>
      <div aria-hidden="true" style={{ left: edges.at }} className={cn(fade, 'bg-gradient-to-r', edges.left ? 'opacity-100' : 'opacity-0')} />
      <div aria-hidden="true" className={cn(fade, 'right-0 bg-gradient-to-l', edges.right ? 'opacity-100' : 'opacity-0')} />
    </div>
  )
}

const QC_TEXT = (t: T): Record<string, string> => ({
  yoy_jump: t('Changes by more than 60% against the previous year. Check the source filing.', 'Veränderung um mehr als 60 % gegenüber dem Vorjahr. Bitte das Quelldokument prüfen.'),
  margin_out_of_range: t('Implausible margin. Check the source filing.', 'Unplausible Marge. Bitte das Quelldokument prüfen.'),
  bs_not_balanced: t('Assets do not equal equity plus liabilities.', 'Aktiva entsprechen nicht Eigenkapital plus Verbindlichkeiten.'),
  sign_unexpected: t('Unexpected sign for this line item.', 'Unerwartetes Vorzeichen für diesen Posten.'),
})

export function FinancialTable({ data, units, companySlug: _slug }: { data: Financials; units: Units; companySlug: string }) {
  const t = useT()
  const qcText = QC_TEXT(t)
  const years = [...data.years].sort((a, b) => a - b) // oldest left, latest right
  const sourceByYear = new Map(data.sources.map((s) => [s.fiscal_year, s]))
  return (
    <ScrollRegion endFirst pinKey={years.join()} className="overflow-hidden rounded-lg border bg-card" label={t('Financial statement table, scrolls sideways', 'Finanztabelle, seitlich scrollbar')}>
      <table className="w-full min-w-[640px] border-collapse text-sm">
        <caption className="sr-only">
          {t('Standardised figures from the annual reports', 'Standardisierte Zahlen aus den Geschäftsberichten')}, {data.currency}, {units === 'millions' ? t('in millions', 'in Millionen') : t('exact amounts', 'exakte Beträge')}. {t('Negative values in parentheses.', 'Negative Werte in Klammern.')}
        </caption>
        <thead>
          <tr className="bg-muted">
            <th scope="col" className="caps sticky left-0 z-10 w-[26%] min-w-[180px] bg-muted px-4 py-3 text-left font-medium sm:min-w-[240px]">{t('Line item', 'Posten')}</th>
            {years.map((y) => (
              <th key={y} scope="col" className="caps px-4 py-3 text-right font-medium whitespace-nowrap">FY{y}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {data.rows.map((r) => (
            <tr key={r.code} className="hover:bg-muted/50">
              <th
                scope="row"
                className={cn(
                  'sticky left-0 z-10 bg-card py-2.5 pr-4 text-left',
                  r.depth > 0 ? 'font-normal text-muted-foreground' : 'font-semibold',
                )}
                style={{ paddingLeft: `${16 + r.depth * 16}px` }}
              >
                {r.label}
                {isPerShare(r.code) && <span className="ml-1 text-xs font-normal text-subtle">{t('per share', 'je Aktie')}</span>}
              </th>
              {years.map((y) => {
                const cell = r.values[String(y)]
                if (!cell) {
                  return <td key={y} className="px-4 py-2.5 text-right font-mono text-subtle"><span aria-hidden="true">—</span><span className="sr-only">{t('not reported', 'nicht berichtet')}</span></td>
                }
                const flagged = cell.qc_flags.length > 0
                const text = formatAmount(cell.value, units, r.code)
                return (
                  <td key={y} className={cn('px-4 py-2.5 text-right font-mono whitespace-nowrap', flagged && 'bg-warning-soft')}>
                    {flagged ? (
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <button type="button" className="inline-flex items-center gap-1 text-warning">
                            <TriangleAlert className="size-3" aria-hidden="true" />
                            <span className="text-foreground">{text}</span>
                            <span className="sr-only">, {t('flagged:', 'markiert:')} {cell.qc_flags.map((f) => qcText[f] ?? f).join(' ')}</span>
                          </button>
                        </TooltipTrigger>
                        <TooltipContent className="max-w-xs">
                          {cell.qc_flags.map((f) => qcText[f] ?? f).join(' ')} {t('Source concept:', 'Quellkonzept:')} {cell.concept}
                        </TooltipContent>
                      </Tooltip>
                    ) : (
                      <span title={cell.concept}>{text}</span>
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr className="border-t bg-muted">
            <th scope="row" className="caps sticky left-0 z-10 bg-muted px-4 py-3 text-left font-medium">{t('Source', 'Quelle')}</th>
            {years.map((y) => {
              const s = sourceByYear.get(y)
              return (
                <td key={y} className="px-4 py-3 text-right">
                  {s ? (
                    <Link to="/filings/$id" params={{ id: s.filing_id }} className="inline-flex min-h-6 items-center rounded-sm border px-1.5 font-mono text-xs hover:border-brand hover:text-brand">
                      <span className="sr-only">{t(`Source for FY${y}: annual report released `, `Quelle für FY${y}: Geschäftsbericht veröffentlicht `)}</span><span title={t(`Annual report released ${s.released_at.slice(0, 10)}`, `Geschäftsbericht veröffentlicht ${s.released_at.slice(0, 10)}`)}>{t('AR', 'GB')} ’{s.released_at.slice(2, 4)}</span>
                    </Link>
                  ) : (
                    <span className="text-subtle">—</span>
                  )}
                </td>
              )
            })}
          </tr>
        </tfoot>
      </table>
    </ScrollRegion>
  )
}
