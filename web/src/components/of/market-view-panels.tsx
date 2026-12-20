/* Market view panels from open sources:
 * - "Consensus compiled by the company": the analyst consensus the issuer publishes on its own IR website.
 * - "Net short positions": disclosures of 0.5 % or more from the AMF (France) and the FCA archive (UK).
 * - "Institutional holders": top 13F holders (SEC), a summary that links to the Ownership page.
 * Each panel names its source and states what the numbers are not (independent, complete, advice). */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Building2, FileSpreadsheet, TrendingDown, Users } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '#/components/ui/table'
import { SectionTitle } from '#/components/of/company-sections'
import { EmptyState, StatTile } from '#/components/of/data'
import { MultiLineChart } from '#/components/of/multi-line-chart'
import { fixed } from '#/lib/format'
import { numLocale, type T, useT } from '#/lib/i18n'
import { num, qm, usd } from '#/lib/market-api'
import { type ConsensusMetric, type ConsensusSnapshot, type IssuerConsensus, issuerConsensusQuery, shortPositionsQuery } from '#/lib/market-view-api'

const METRIC_LABEL = (t: T): Record<string, string> => ({
  revenue: t('Revenue', 'Umsatz'), ebitda: 'EBITDA', ebit: 'EBIT', ebit_margin: t('EBIT margin', 'EBIT-Marge'), net_income: t('Net income', 'Jahresüberschuss'), eps: t('EPS', 'Ergebnis je Aktie'),
  dps: t('Dividend per share', 'Dividende je Aktie'), fcf: t('Free cash flow', 'Freier Cashflow'), capex: t('Capex', 'Investitionen'), net_debt: t('Net debt', 'Nettoverschuldung'),
})

function fmt(v: number | null | undefined, unit?: string | null): string {
  if (v === null || v === undefined) return '—'
  const s = Math.abs(v) >= 100 ? v.toLocaleString(numLocale(), { maximumFractionDigits: 0 }) : v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })
  return unit === '%' ? `${s} %` : s
}

const periodLabel = (p: { period: string; fiscal_year: number }) => (p.period === 'FY' ? `FY ${p.fiscal_year}` : `${p.period} ${p.fiscal_year}`)

function MetricTable({ rows, caption }: { rows: ConsensusMetric[]; caption: string }) {
  const t = useT()
  const labels = METRIC_LABEL(t)
  const en = METRIC_LABEL((e) => e)
  return (
    <div className="overflow-x-auto rounded-md border">
      <Table>
        <caption className="sr-only">{caption}</caption>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">{t('Item', 'Posten')}</TableHead>
            <TableHead scope="col">{t('Period', 'Periode')}</TableHead>
            <TableHead scope="col" className="text-right">{t('Mean', 'Mittelwert')}</TableHead>
            <TableHead scope="col" className="text-right">Median</TableHead>
            <TableHead scope="col" className="text-right">{t('Low', 'Tief')}</TableHead>
            <TableHead scope="col" className="text-right">{t('High', 'Hoch')}</TableHead>
            <TableHead scope="col" className="text-right">{t('Estimates', 'Schätzungen')}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.flatMap((m) => m.periods.map((p, i) => (
            <TableRow key={`${m.label}-${p.period}-${p.fiscal_year}`}>
              <TableCell className="max-w-72">
                {i === 0 ? (
                  <>
                    <span className="font-medium">{labels[m.metric] ?? m.label}</span>
                    {m.metric !== 'other' && en[m.metric] !== m.label && <span className="block text-xs text-muted-foreground">{t('as labelled:', 'Bezeichnung im Original:')} {m.label}</span>}
                    {m.unit && <span className="block text-xs text-muted-foreground">{m.unit}</span>}
                  </>
                ) : <span className="sr-only">{labels[m.metric] ?? m.label}</span>}
              </TableCell>
              <TableCell className="font-mono whitespace-nowrap">{periodLabel(p)}</TableCell>
              <TableCell className="text-right font-mono">{fmt(p.mean, m.unit)}</TableCell>
              <TableCell className="text-right font-mono">{fmt(p.median, m.unit)}</TableCell>
              <TableCell className="text-right font-mono">{fmt(p.low, m.unit)}</TableCell>
              <TableCell className="text-right font-mono">{fmt(p.high, m.unit)}</TableCell>
              <TableCell className="text-right font-mono">{p.n ?? '—'}</TableCell>
            </TableRow>
          )))}
        </TableBody>
      </Table>
    </div>
  )
}

function IssuerConsensusBody({ d, s }: { d: IssuerConsensus; s: ConsensusSnapshot }) {
  const t = useT()
  const [all, setAll] = useState(false)
  const host = (() => { try { return new URL(s.source_url).host } catch { return s.source_url } })()
  return (
    <div className="space-y-4">
      <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 shadow-none lg:grid-cols-3">
        <StatTile size="md" label={t('As of', 'Stand')} value={String(s.as_of)} sub={t(`retrieved ${s.retrieved_at.slice(0, 10)}`, `abgerufen ${s.retrieved_at.slice(0, 10)}`)} />
        <StatTile size="md" label={t('Analysts', 'Analysten')} value={s.n_analysts ? String(s.n_analysts) : '—'} sub={t('largest number of estimates for one item', 'höchste Zahl an Schätzungen für einen Posten')} />
        <StatTile size="md" label={t('Source', 'Quelle')} value={host} sub={t(`${s.format.toUpperCase()} on the company's website`, `${s.format.toUpperCase()} auf der Website des Unternehmens`)} mono={false} />
      </Card>
      {d.metrics.length > 0
        ? <MetricTable rows={d.metrics} caption={t('Key items of the company-compiled consensus', 'Wichtige Posten des vom Unternehmen erhobenen Konsenses')} />
        : <p className="text-sm text-muted-foreground">{t('No group-level revenue, earnings or dividend line was recognised; all items are listed below.', 'Keine Konzernzeile für Umsatz, Ergebnis oder Dividende erkannt; alle Posten stehen unten.')}</p>}
      {d.other.length > 0 && (
        <div>
          <button type="button" onClick={() => setAll((x) => !x)} aria-expanded={all}
            className="text-sm font-medium text-link underline-offset-2 hover:underline">
            {all ? t(`Hide all ${d.other.length} other items as labelled by the company`, `Alle ${d.other.length} weiteren Posten (Bezeichnung des Unternehmens) ausblenden`) : t(`Show all ${d.other.length} other items as labelled by the company`, `Alle ${d.other.length} weiteren Posten (Bezeichnung des Unternehmens) anzeigen`)}
          </button>
          {all && <div className="mt-3"><MetricTable rows={d.other} caption={t('Other items of the company-compiled consensus', 'Weitere Posten des vom Unternehmen erhobenen Konsenses')} /></div>}
        </div>
      )}
      <p className="text-xs text-muted-foreground" data-testid="issuer-consensus-label">
        <strong className="font-medium text-foreground">{t('Compiled by the company, not independent.', 'Vom Unternehmen erhoben, nicht unabhängig.')}</strong> {d.label} {d.note}{' '}
        <a href={s.source_url} target="_blank" rel="noreferrer noopener" className="text-link underline-offset-2 hover:underline">{t('Open the source file', 'Quelldatei öffnen')}</a>
        {s.page_url && <> · <a href={s.page_url} target="_blank" rel="noreferrer noopener" className="text-link underline-offset-2 hover:underline">{t('IR page', 'IR-Seite')}</a></>}.
        {' '}{t('Analyst estimates are opinions about the future, not investment advice.', 'Analystenschätzungen sind Meinungen über die Zukunft, keine Anlageberatung.')}
      </p>
    </div>
  )
}

export function IssuerConsensusPanel({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(issuerConsensusQuery(companyId))
  return (
    <section aria-labelledby="h-issuer-consensus" className="space-y-3">
      <SectionTitle id="h-issuer-consensus">{t('Consensus compiled by the company', 'Vom Unternehmen erhobener Konsens')}</SectionTitle>
      {q.isPending ? (
        <div role="status" aria-label={t('Loading the company-compiled consensus', 'Konsens des Unternehmens wird geladen')} className="space-y-3"><Skeleton className="h-24" /><Skeleton className="h-40" /></div>
      ) : q.error ? (
        <Card className="p-0 shadow-none"><EmptyState icon={<FileSpreadsheet className="size-5" aria-hidden="true" />} title={t('Could not load the consensus', 'Konsens konnte nicht geladen werden')} body={q.error.message} /></Card>
      ) : !q.data?.snapshot ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<FileSpreadsheet className="size-5" aria-hidden="true" />} title={t('No company-compiled consensus', 'Kein vom Unternehmen erhobener Konsens')}
            body={q.data?.note ?? t('This company does not publish an analyst consensus on its website.', 'Das Unternehmen veröffentlicht auf seiner Website keinen Analystenkonsens.')} />
        </Card>
      ) : <IssuerConsensusBody d={q.data} s={q.data.snapshot} />}
    </section>
  )
}

export function ShortPositionsPanel({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(shortPositionsQuery(companyId))
  const d = q.data
  return (
    <section aria-labelledby="h-shorts" className="space-y-3">
      <SectionTitle id="h-shorts">{t('Net short positions', 'Netto-Leerverkaufspositionen')}</SectionTitle>
      {q.isPending ? (
        <div role="status" aria-label={t('Loading short positions', 'Leerverkaufspositionen werden geladen')} className="space-y-3"><Skeleton className="h-24" /><Skeleton className="h-56" /></div>
      ) : q.error ? (
        <Card className="p-0 shadow-none"><EmptyState icon={<TrendingDown className="size-5" aria-hidden="true" />} title={t('Could not load short positions', 'Leerverkaufspositionen konnten nicht geladen werden')} body={q.error.message} /></Card>
      ) : !d || d.series.length === 0 ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<TrendingDown className="size-5" aria-hidden="true" />} title={t('No disclosed short positions', 'Keine gemeldeten Leerverkaufspositionen')}
            body={`${d?.empty_reason ?? t('No disclosure in the selected period.', 'Keine Meldung im gewählten Zeitraum.')} ${t("Only positions of 0.5 % of the shares or more are public; German issuers' disclosures in the Bundesanzeiger are not included.", 'Öffentlich sind nur Positionen ab 0,5 % der Aktien; Meldungen deutscher Emittenten im Bundesanzeiger sind nicht enthalten.')}`} />
        </Card>
      ) : (
        <div className="space-y-4">
          <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 shadow-none lg:grid-cols-3">
            <StatTile size="md" label={t('Disclosed total', 'Gemeldet gesamt')} value={d.total_pct != null && d.current.length ? `${fixed(d.total_pct, 2)} %` : '—'}
              sub={d.current.length ? t(`${d.current.length} holders at or above 0.5 %`, `${d.current.length} Halter ab 0,5 %`) : t('no current disclosure', 'keine aktuelle Meldung')} />
            <StatTile size="md" label={t('Last disclosure', 'Letzte Meldung')} value={d.last_disclosure ?? '—'} sub={d.regulators?.join(', ')} />
            <StatTile size="md" label={t('Lower bound', 'Meldeschwelle')} value="≥ 0.5 %" sub={t('positions below are not published', 'kleinere Positionen werden nicht veröffentlicht')} mono={false} />
          </Card>
          <MultiLineChart title={t('Disclosed net short interest', 'Gemeldete Netto-Leerverkaufsquote')} unit="%" height={220}
            series={[{ key: 'total', label: t('Disclosed total', 'Gemeldet gesamt'), slot: 0, points: d.series.map((p) => [p.date, p.total_pct] as [string, number]) }]}
            formatValue={(v) => `${fixed(v, 2)} %`} />
          {d.current.length > 0 && (
            <div className="overflow-x-auto rounded-md border">
              <Table>
                <caption className="sr-only">{t('Current disclosed net short positions', 'Aktuell gemeldete Netto-Leerverkaufspositionen')}</caption>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">{t('Position holder', 'Positionsinhaber')}</TableHead>
                    <TableHead scope="col" className="text-right">{t('Net short', 'Netto-Short')}</TableHead>
                    <TableHead scope="col">{t('Position date', 'Positionsdatum')}</TableHead>
                    <TableHead scope="col">{t('Regulator', 'Aufsicht')}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.current.map((r) => (
                    <TableRow key={`${r.regulator}-${r.holder_name}`}>
                      <TableCell className="max-w-80 truncate" title={r.holder_name}>{r.holder_name}</TableCell>
                      <TableCell className="text-right font-mono">{fixed(r.net_short_pct, 2)} %</TableCell>
                      <TableCell className="font-mono">{r.position_date}</TableCell>
                      <TableCell><a href={r.source_url} className="text-link underline-offset-2 hover:underline" target="_blank" rel="noreferrer noopener">{r.regulator}</a></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
          <p className="text-xs text-muted-foreground">
            {d.note} {t('Sources:', 'Quellen:')} {Object.entries(d.sources).map(([k, s], i) => (
              <span key={k}>{i > 0 && '; '}<a href={s.url} target="_blank" rel="noreferrer noopener" className="text-link underline-offset-2 hover:underline">{s.name}</a> ({s.licence})</span>
            ))}.
          </p>
        </div>
      )}
    </section>
  )
}

export function HoldersSummaryPanel({ companyId, slug }: { companyId: string; slug: string }) {
  const t = useT()
  const q = useQuery({ ...qm.holders(companyId), enabled: !!companyId })
  const h = q.data
  return (
    <section aria-labelledby="h-holders-summary" className="space-y-3">
      <SectionTitle id="h-holders-summary" action={<Link to="/companies/$slug/ownership" params={{ slug }} className="text-sm text-link hover:underline">{t('All holders and insider trades', 'Alle Anteilseigner und Insidergeschäfte')}</Link>}>
        {t('Institutional holders', 'Institutionelle Anteilseigner')}
      </SectionTitle>
      {q.isPending ? (
        <div role="status" aria-label={t('Loading holders', 'Anteilseigner werden geladen')} className="space-y-2"><Skeleton className="h-10" /><Skeleton className="h-10" /></div>
      ) : !h || h.items.length === 0 ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<Users className="size-5" aria-hidden="true" />} title={t('No 13F holdings', 'Keine 13F-Bestände')}
            body={t('Form 13F covers US-listed securities (including ADRs). Companies listed only outside the US have no 13F holders.', 'Formular 13F umfasst in den USA notierte Wertpapiere (einschließlich ADRs). Nur außerhalb der USA notierte Unternehmen haben keine 13F-Anteilseigner.')} />
        </Card>
      ) : (
        <>
          <p className="text-sm text-muted-foreground">
            {t('Quarter ended', 'Quartal zum')} <span className="font-mono">{h.period_end}</span>: <strong className="font-mono">{num(h.holders_total)}</strong> {t('reporting managers', 'meldende Vermögensverwalter')},
            {' '}{t('total', 'insgesamt')} <strong className="font-mono">{usd(h.value_total_usd)}</strong>. {t('Top 5 by value (SEC Form 13F).', 'Top 5 nach Wert (SEC-Formular 13F).')}
          </p>
          <ul className="divide-y rounded-md border">
            {h.items.slice(0, 5).map((it) => (
              <li key={it.manager_cik} className="flex items-center justify-between gap-3 px-4 py-2.5 text-sm">
                <span className="flex min-w-0 items-center gap-2"><Building2 className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" /><span className="truncate">{it.manager_name}</span></span>
                <span className="shrink-0 font-mono">{usd(it.value_usd)}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
