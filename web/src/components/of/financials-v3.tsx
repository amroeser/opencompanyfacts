/* Financials tab v3 building blocks: standardised table, as-reported statements, ratios, segments, downloads.
   (financials section). */
import { Link } from '@tanstack/react-router'
import { Download, TriangleAlert, LineChart } from 'lucide-react'
import { useState } from 'react'

import { type T, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { fixed, pct } from '#/lib/format'
import {
  type AsReportedStatement, type FinancialsV3, type PeriodRef, type Ratios, type Segments,
  periodLabel, toPeriodRef,
} from '#/lib/api'
import { type Cell, downloadCsv, downloadXlsx, slugFile } from '#/lib/download'

/** Time runs left to right everywhere: oldest period in the first column, latest on the right. */
const PERIOD_RANK: Record<string, number> = { Q1: 1, '3M': 1, H1: 2, '6M': 2, Q2: 2, '9M': 3, Q3: 3, Q4: 4, H2: 4, FY: 5 }
export function chronological<T extends PeriodRef>(ps: T[]): T[] {
  return [...ps].sort((a, b) => {
    const ea = a.period_end ?? `${a.fiscal_year ?? 0}-12-31`
    const eb = b.period_end ?? `${b.fiscal_year ?? 0}-12-31`
    if (ea !== eb) return ea < eb ? -1 : 1
    return (PERIOD_RANK[a.fiscal_period ?? 'FY'] ?? 9) - (PERIOD_RANK[b.fiscal_period ?? 'FY'] ?? 9)
  })
}
import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Tooltip, TooltipContent, TooltipTrigger } from '#/components/ui/tooltip'
import { formatAmount, isPerShare, ScrollRegion, type Units } from './financial-table'
import { ExplainNumber, type ExplainInput, GlossaryHint } from './explain'

export const STATEMENT_LABEL: Record<string, string> = {
  IS: 'Income statement',
  BS: 'Balance sheet',
  CF: 'Cash flow statement',
  CI: 'Comprehensive income',
  EQ: 'Changes in equity',
  SUP: 'Supplementary',
}

/** STATEMENT_LABEL in the site language (STATEMENT_LABEL itself stays English for the routes that import it). */
export const statementLabels = (t: T): Record<string, string> => ({
  IS: t('Income statement', 'Gewinn- und Verlustrechnung'),
  BS: t('Balance sheet', 'Bilanz'),
  CF: t('Cash flow statement', 'Kapitalflussrechnung'),
  CI: t('Comprehensive income', 'Gesamtergebnisrechnung'),
  EQ: t('Changes in equity', 'Eigenkapitalveränderungsrechnung'),
  SUP: t('Supplementary', 'Ergänzende Angaben'),
})

const QC_TEXT = (t: T): Record<string, string> => ({
  yoy_jump: t('Changes by more than 60% against the previous year.', 'Veränderung um mehr als 60 % gegenüber dem Vorjahr.'),
  margin_out_of_range: t('Implausible margin.', 'Unplausible Marge.'),
  bs_not_balanced: t('Assets do not equal equity plus liabilities.', 'Aktiva entsprechen nicht Eigenkapital plus Verbindlichkeiten.'),
  sign_unexpected: t('Unexpected sign for this line item.', 'Unerwartetes Vorzeichen für diesen Posten.'),
  calc_mismatch: t('Does not match the sum of its components.', 'Entspricht nicht der Summe seiner Bestandteile.'),
})

const METHOD_TEXT = (t: T): Record<string, string> => ({
  xbrl: t('XBRL fact', 'XBRL-Fakt'),
  pdf_table: t('Read from a PDF table', 'Aus einer PDF-Tabelle gelesen'),
  derived: t('Derived from other line items', 'Aus anderen Posten abgeleitet'),
  manual: t('Entered manually', 'Manuell erfasst'),
})

function NotReported() {
  const t = useT()
  return (
    <>
      <span aria-hidden="true">—</span>
      <span className="sr-only">{t('not reported', 'nicht berichtet')}</span>
    </>
  )
}

/** Download buttons for any rectangular table (first row = header). */
export function DownloadButtons({ rows, name, sheet }: { rows: Cell[][]; name: string; sheet?: string }) {
  const [busy, setBusy] = useState(false)
  return (
    <div className="flex gap-2">
      <Button variant="outline" size="sm" onClick={() => downloadCsv(rows, `${name}.csv`)}>
        <Download aria-hidden="true" />CSV
      </Button>
      <Button
        variant="outline"
        size="sm"
        disabled={busy}
        aria-busy={busy}
        onClick={async () => {
          setBusy(true)
          try {
            await downloadXlsx(rows, `${name}.xlsx`, sheet)
          } finally {
            setBusy(false)
          }
        }}
      >
        <Download aria-hidden="true" />Excel
      </Button>
    </div>
  )
}

/* ───────────── standardised ───────────── */

export function standardizedRows(data: FinancialsV3, statement: string): Cell[][] {
  const rows = (data.rows ?? []).filter((r) => statement === 'all' || r.statement === statement)
  const ps = chronological(data.periods)
  const header: Cell[] = ['Line item', 'Code', 'Statement', ...ps.map(periodLabel)]
  return [header, ...rows.map((r) => [r.label, r.code, r.statement, ...ps.map((p) => r.values[p.key]?.value ?? null)])]
}

export function StandardizedTable({ data, statement, units, slug }: { data: FinancialsV3; statement: string; units: Units; slug?: string }) {
  const t = useT()
  const qcText = QC_TEXT(t)
  const methodText = METHOD_TEXT(t)
  const rows = (data.rows ?? []).filter((r) => statement === 'all' || r.statement === statement)
  const periods = chronological(data.periods)
  const sourceFor = (p: PeriodRef) =>
    data.sources?.find((s) => s.fiscal_year === p.fiscal_year && (s.fiscal_period ?? 'FY') === (p.fiscal_period ?? 'FY')) ??
    data.sources?.find((s) => s.fiscal_year === p.fiscal_year)
  const groups = statement === 'all' ? [...new Set(rows.map((r) => r.statement))] : [statement]

  return (
    <ScrollRegion endFirst pinKey={`${statement}|${periods.map((p) => p.key).join()}`} className="overflow-hidden rounded-lg border bg-card" label={t('Standardised figures, scrolls sideways', 'Standardisierte Kennzahlen, seitlich scrollbar')}>
      <table className="w-full min-w-[640px] border-collapse text-sm">
        <caption className="sr-only">
          {t('Standardised figures', 'Standardisierte Kennzahlen')}, {data.currency ?? ''}, {units === 'millions' ? t('in millions', 'in Millionen') : t('exact amounts', 'genaue Beträge')}. {t('Negative values in parentheses.', 'Negative Werte in Klammern.')}
        </caption>
        <thead>
          <tr className="bg-muted">
            <th scope="col" className="caps sticky left-0 z-10 w-[26%] min-w-[180px] bg-muted px-4 py-3 text-left font-medium sm:min-w-[240px]">{t('Line item', 'Posten')}</th>
            {periods.map((p) => (
              <th key={p.key} scope="col" className="caps px-4 py-3 text-right font-medium whitespace-nowrap">
                {periodLabel(p)}
                {p.period_end && <span className="block font-mono text-[11px] font-normal normal-case tracking-normal text-subtle">{p.period_end}</span>}
              </th>
            ))}
          </tr>
        </thead>
        {groups.map((g) => (
          <tbody key={g} className="divide-y">
            {statement === 'all' && (
              <tr className="bg-muted/40">
                <th scope="colgroup" colSpan={periods.length + 1} className="sticky left-0 px-4 py-2 text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                  {statementLabels(t)[g] ?? g}
                </th>
              </tr>
            )}
            {rows.filter((r) => r.statement === g).map((r) => (
              <tr key={r.code} className="hover:bg-muted/50">
                <th
                  scope="row"
                  className={cn('sticky left-0 z-10 bg-card py-2.5 pr-4 text-left', r.depth > 0 ? 'font-normal text-muted-foreground' : 'font-semibold')}
                  style={{ paddingLeft: `${16 + Math.min(r.depth, 4) * 16}px` }}
                >
                  {r.label}
                  {slug && (
                    <Link to="/companies/$slug/kpis/$code" params={{ slug, code: r.code }} className="ml-1 inline-flex size-6 items-center justify-center rounded-sm align-middle text-subtle hover:bg-muted hover:text-link" aria-label={t(`History and growth of ${r.label}`, `Verlauf und Wachstum von ${r.label}`)} title={t('History and CAGR', 'Verlauf und CAGR')}>
                      <LineChart className="size-3.5" aria-hidden="true" />
                    </Link>
                  )}
                  {isPerShare(r.code) && <span className="ml-1 text-xs font-normal text-subtle">{t('per share', 'je Aktie')}</span>}
                  {r.unit_kind === 'shares' && <span className="ml-1 text-xs font-normal text-subtle">{t('shares', 'Aktien')}{units === 'millions' ? t(', m', ', Mio.') : ''}</span>}
                  {r.is_derived && <span className="ml-1 text-xs font-normal text-subtle" title={t('Calculated from other line items', 'Aus anderen Posten berechnet')}>{t('derived', 'abgeleitet')}</span>}
                </th>
                {periods.map((p) => {
                  const cell = r.values[p.key]
                  if (!cell) return <td key={p.key} className="px-4 py-2.5 text-right font-mono text-subtle"><NotReported /></td>
                  const flags = cell.qc_flags ?? []
                  const text = formatAmount(cell.value, units, r.code)
                  const detail = [
                    cell.method ? methodText[cell.method] ?? cell.method : null,
                    cell.concept ? t(`concept ${cell.concept}`, `Konzept ${cell.concept}`) : null,
                    cell.page ? t(`page ${cell.page}`, `Seite ${cell.page}`) : null,
                  ].filter(Boolean).join(' · ')
                  return (
                    <td key={p.key} className={cn('px-4 py-2.5 text-right font-mono whitespace-nowrap', flags.length > 0 && 'bg-warning-soft')}>
                      <Tooltip>
                        <TooltipTrigger asChild>
                          <button type="button" className={cn('inline-flex items-center gap-1 rounded-sm', flags.length > 0 ? 'text-warning' : 'text-foreground')}>
                            {flags.length > 0 && <TriangleAlert className="size-3" aria-hidden="true" />}
                            <span className="text-foreground">{text}</span>
                            <span className="sr-only">
                              {flags.length > 0 ? t(`, flagged: ${flags.map((f) => qcText[f] ?? f).join(' ')}`, `, markiert: ${flags.map((f) => qcText[f] ?? f).join(' ')}`) : ''}
                              {detail ? `, ${detail}` : ''}
                            </span>
                          </button>
                        </TooltipTrigger>
                        <TooltipContent className="max-w-xs">
                          {flags.length > 0 && <p className="mb-1">{flags.map((f) => qcText[f] ?? f).join(' ')}</p>}
                          <p>{detail || t('Source value', 'Wert aus der Quelle')}</p>
                        </TooltipContent>
                      </Tooltip>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        ))}
        <tfoot>
          <tr className="border-t bg-muted">
            <th scope="row" className="caps sticky left-0 z-10 bg-muted px-4 py-3 text-left font-medium">{t('Source', 'Quelle')}</th>
            {periods.map((p) => {
              const s = sourceFor(p)
              const firstCell = (data.rows ?? []).map((r) => r.values[p.key]).find((c) => c?.source_filing_id)
              const id = s?.filing_id ?? firstCell?.source_filing_id
              const page = firstCell?.page
              const method = firstCell?.method ? methodText[firstCell.method] ?? firstCell.method : null
              const kind = s ? ((s.fiscal_period ?? 'FY') === 'FY' ? 'AR' : s.fiscal_period) : null
              // Short chip so it never widens the column; the full source sits in the tooltip and for screen readers.
              const short = s ? `${kind === 'AR' ? t('AR', 'GB') : kind} ’${s.released_at.slice(2, 4)}` : t('later report', 'späterer Bericht')
              const full = [
                s ? t(`${kind === 'AR' ? 'Annual report' : `${kind} report`} released ${s.released_at.slice(0, 10)}`, `${kind === 'AR' ? 'Geschäftsbericht' : `${kind}-Bericht`}, veröffentlicht ${s.released_at.slice(0, 10)}`) : t('Comparative figure from a later report', 'Vergleichswert aus einem späteren Bericht'),
                page ? t(`page ${page}`, `Seite ${page}`) : null,
                method,
              ].filter(Boolean).join(' · ')
              return (
                <td key={p.key} className="px-4 py-3 text-right">
                  {id ? (
                    <Tooltip>
                      <TooltipTrigger asChild>
                        <Link to="/filings/$id" params={{ id }} className="inline-flex min-h-6 items-center rounded-sm border px-1.5 font-mono text-xs whitespace-nowrap hover:border-brand hover:text-brand">
                          <span className="sr-only">{t(`Source for ${periodLabel(p)}: ${full}`, `Quelle für ${periodLabel(p)}: ${full}`)}</span>
                          <span aria-hidden="true">{short}</span>
                        </Link>
                      </TooltipTrigger>
                      <TooltipContent>{full}</TooltipContent>
                    </Tooltip>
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

/* ───────────── as reported ───────────── */

export function asReportedRows(st: AsReportedStatement): Cell[][] {
  const periods = chronological(st.periods.map(toPeriodRef))
  return [['Line', 'Concept', ...periods.map(periodLabel)], ...st.lines.filter((l) => !l.is_abstract).map((l) => [l.label, l.concept, ...periods.map((p) => l.values[p.key] ?? null)])]
}

export function AsReportedTable({ st, units, currency, sourceFilingId }: { st: AsReportedStatement; units: Units; currency?: string | null; sourceFilingId?: string }) {
  const periods = chronological(st.periods.map(toPeriodRef))
  const source = st.source_filing_id ?? sourceFilingId
  const lines = [...st.lines].sort((a, b) => (a.order ?? 0) - (b.order ?? 0))
  const t = useT()
  return (
    <section aria-labelledby={`st-${st.role}`} className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id={`st-${st.role}`} className="text-lg font-semibold">{st.title}</h3>
        {source && (
          <Link to="/filings/$id" params={{ id: source }} className="text-sm text-link hover:underline">{t('Open source filing', 'Quelldokument öffnen')}</Link>
        )}
      </div>
      <ScrollRegion endFirst pinKey={`${st.role}|${periods.map((p) => p.key).join()}`} className="overflow-hidden rounded-lg border bg-card" label={t(`${st.title}, scrolls sideways`, `${st.title}, seitlich scrollbar`)}>
        <table className="w-full min-w-[640px] border-collapse text-sm">
          <caption className="sr-only">{st.title} {t('as reported by the issuer', 'wie vom Emittenten berichtet')}, {currency ?? ''}, {units === 'millions' ? t('in millions', 'in Millionen') : t('exact amounts', 'genaue Beträge')}.</caption>
          <thead>
            <tr className="bg-muted">
              <th scope="col" className="caps sticky left-0 z-10 w-[30%] min-w-[180px] bg-muted px-4 py-3 text-left font-medium sm:min-w-[260px]">{t('As reported', 'Wie berichtet')}</th>
              {periods.map((p) => <th key={p.key} scope="col" className="caps px-4 py-3 text-right font-medium whitespace-nowrap">{periodLabel(p)}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y">
            {lines.map((l, i) =>
              l.is_abstract ? (
                // biome-ignore lint/suspicious/noArrayIndexKey: concepts can repeat within a statement (e.g. subtotals)
                <tr key={`${l.concept}-${i}`} className="bg-muted/20">
                  <th scope="colgroup" colSpan={periods.length + 1} title={l.concept} translate="no" className="sticky left-0 py-2 pr-4 text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground" style={{ paddingLeft: `${16 + Math.min(l.depth, 6) * 14}px` }}>
                    {l.label.replace(/\s*\[abstract\]$/i, '')}
                  </th>
                </tr>
              ) : (
              // biome-ignore lint/suspicious/noArrayIndexKey: concepts can repeat within a statement (e.g. subtotals)
              <tr key={`${l.concept}-${i}`} className={cn('hover:bg-muted/50', l.is_total && 'bg-muted/30')}>
                <th
                  scope="row"
                  title={l.concept}
                  className={cn('sticky left-0 z-10 bg-card py-2 pr-4 text-left', l.is_total ? 'font-semibold' : l.depth > 0 ? 'font-normal text-muted-foreground' : 'font-medium')}
                  style={{ paddingLeft: `${16 + Math.min(l.depth, 6) * 14}px` }}
                >
                  {l.label}
                  {l.is_extension && <span className="ml-1 text-xs font-normal text-subtle" title={t('Issuer-specific XBRL element', 'Emittentenspezifisches XBRL-Element')}>ext</span>}
                </th>
                {periods.map((p) => {
                  const v = l.values[p.key]
                  return (
                    <td key={p.key} className={cn('px-4 py-2 text-right font-mono whitespace-nowrap', l.is_total && 'font-semibold')}>
                      {v === null || v === undefined ? <span className="text-subtle"><NotReported /></span> : formatAmount(v, units, l.concept.toLowerCase().includes('pershare') ? 'eps' : '')}
                    </td>
                  )
                })}
              </tr>
              ),
            )}
          </tbody>
        </table>
      </ScrollRegion>
    </section>
  )
}

/* ───────────── ratios ───────────── */

const fmtRatio = (v: number, unit?: string) => {
  if (unit === 'percent' || unit === '%') return pct(Math.abs(v) <= 5 ? v * 100 : v)
  if (unit === 'x' || unit === 'times') return `${fixed(v, 2)}×`
  if (unit === 'days') return `${fixed(v, 0)}\u00a0d`
  return fixed(v, Math.abs(v) < 10 ? 2 : 1)
}

export function ratiosRows(r: Ratios): Cell[][] {
  const years = [...r.years].sort((a, b) => a - b)
  return [['Ratio', 'Code', 'Unit', ...years.map((y) => `FY${y}`)], ...r.ratios.map((x) => [x.label, x.code, x.unit ?? '', ...years.map((y) => x.values[String(y)]?.value ?? null)])]
}

/** Inputs of one ratio value for the explain popover. Averages and growth rates also use the prior fiscal year. */
export function ratioInputs(x: Ratios['ratios'][number], year: number, data: Ratios): ExplainInput[] {
  const v = x.values[String(year)]
  const codes = Object.keys(v?.inputs ?? {})
  const own: ExplainInput[] = codes.map((c) => ({ code: c, value: v?.inputs?.[c] ?? data.sources?.[String(year)]?.[c]?.value ?? null, year }))
  const f = x.formula ?? ''
  const prior = /average|prior/.test(f)
    ? codes.filter((c) => f.includes(`average ${c}`) || /prior/.test(f)).map((c) => ({ code: c, value: data.sources?.[String(year - 1)]?.[c]?.value ?? null, year: year - 1 }))
    : []
  return [...own, ...prior]
}

export function RatiosPanel({ data }: { data: Ratios }) {
  const t = useT()
  const years = [...data.years].sort((a, b) => a - b).slice(-6)
  return (
    <ScrollRegion endFirst pinKey={years.join()} className="overflow-hidden rounded-lg border bg-card" label={t('Ratios, scrolls sideways', 'Kennzahlen, seitlich scrollbar')}>
      <table className="w-full min-w-[560px] border-collapse text-sm">
        <caption className="sr-only">{t('Financial ratios derived from the standardised figures.', 'Finanzkennzahlen, abgeleitet aus den standardisierten Werten.')}</caption>
        <thead>
          <tr className="bg-muted">
            <th scope="col" className="caps sticky left-0 z-10 w-[30%] min-w-[180px] bg-muted px-4 py-3 text-left font-medium sm:min-w-[240px]">{t('Ratio', 'Kennzahl')}</th>
            {years.map((y) => <th key={y} scope="col" className="caps px-4 py-3 text-right font-medium whitespace-nowrap">FY{y}</th>)}
          </tr>
        </thead>
        <tbody className="divide-y">
          {data.ratios.map((x) => (
            <tr key={x.code} className="hover:bg-muted/50">
              <th scope="row" className="sticky left-0 z-10 bg-card px-4 py-2.5 text-left font-medium">
                <span className="inline-flex items-center gap-0.5">{x.label}<GlossaryHint code={x.code} /></span>
                {x.formula && <span className="block text-xs font-normal text-subtle">{x.formula}</span>}
              </th>
              {years.map((y) => {
                const v = x.values[String(y)]
                return (
                  <td key={y} className="px-4 py-2.5 text-right font-mono whitespace-nowrap" title={v?.null_reason ?? undefined}>
                    {v?.value === null || v?.value === undefined
                      ? (v ? <ExplainNumber code={x.code} label={x.label} year={y} formula={x.formula} nullReason={v.null_reason}
                          inputs={ratioInputs(x, y, data)} sources={data.sources} filings={data.filings}
                          display={<span className="text-subtle"><NotReported /></span>} />
                        : <span className="text-subtle"><NotReported /></span>)
                      : <ExplainNumber code={x.code} label={x.label} year={y} formula={x.formula} display={fmtRatio(v.value, x.unit)}
                          inputs={ratioInputs(x, y, data)} sources={data.sources} filings={data.filings} />}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </ScrollRegion>
  )
}

/* ───────────── segments ───────────── */

export function SegmentsPanel({ data, units, currency }: { data: Segments; units: Units; currency?: string | null }) {
  const t = useT()
  const [axisIdx, setAxisIdx] = useState(0)
  const [metric, setMetric] = useState<string | null>(null)
  const axis = data.axes[axisIdx]
  if (!axis) return null
  const metrics = [...new Set(axis.members.flatMap((m) => Object.keys(m.values)))]
  const m = metric && metrics.includes(metric) ? metric : metrics[0]
  const years = [...new Set(axis.members.flatMap((mm) => Object.keys(mm.values[m] ?? {})))].sort((a, b) => a.localeCompare(b)).slice(-6)
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-end gap-4">
        {data.axes.length > 1 && (
          <label className="text-sm">
            <span className="mb-1 block text-muted-foreground">{t('Breakdown', 'Aufgliederung')}</span>
            <select className="h-9 rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={axisIdx} onChange={(e) => setAxisIdx(Number(e.target.value))}>
              {data.axes.map((a, i) => <option key={a.axis} value={i}>{a.label}</option>)}
            </select>
          </label>
        )}
        {metrics.length > 1 && (
          <label className="text-sm">
            <span className="mb-1 block text-muted-foreground">{t('Measure', 'Größe')}</span>
            <select className="h-9 rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={m} onChange={(e) => setMetric(e.target.value)}>
              {metrics.map((x) => <option key={x} value={x}>{x.replace(/^[a-z-]+:/, '').replace(/([a-z])([A-Z])/g, '$1 $2')}</option>)}
            </select>
          </label>
        )}
      </div>
      <ScrollRegion endFirst pinKey={`${axis.axis}|${m}|${years.join()}`} className="overflow-hidden rounded-lg border bg-card" label={t(`${axis.label}, scrolls sideways`, `${axis.label}, seitlich scrollbar`)}>
        <table className="w-full min-w-[520px] border-collapse text-sm">
          <caption className="sr-only">{axis.label}: {m}, {currency ?? ''}</caption>
          <thead>
            <tr className="bg-muted">
              <th scope="col" className="caps sticky left-0 z-10 w-[30%] min-w-[160px] bg-muted px-4 py-3 text-left font-medium sm:min-w-[220px]">{axis.label}</th>
              {years.map((y) => <th key={y} scope="col" className="caps px-4 py-3 text-right font-medium whitespace-nowrap">FY{y}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y">
            {axis.members.map((mem) => (
              <tr key={mem.member} className="hover:bg-muted/50">
                <th scope="row" className="sticky left-0 z-10 bg-card px-4 py-2.5 text-left font-medium" title={mem.member}>{mem.label}</th>
                {years.map((y) => {
                  const v = mem.values[m]?.[y]
                  return <td key={y} className="px-4 py-2.5 text-right font-mono whitespace-nowrap">{v === undefined || v === null ? <span className="text-subtle"><NotReported /></span> : formatAmount(v, units)}</td>
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
    </div>
  )
}

export function PanelCard({ title, actions, children, note }: { title: string; actions?: React.ReactNode; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <Card className="gap-0 p-0 shadow-none">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3">
        <h2 className="text-lg font-semibold">{title}</h2>
        {actions}
      </div>
      <div className="p-4">{children}</div>
      {note && <p className="border-t px-4 py-3 text-xs text-muted-foreground">{note}</p>}
    </Card>
  )
}

export { slugFile }
