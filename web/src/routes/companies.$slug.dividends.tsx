import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Coins } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { BarChart } from '#/components/of/bar-chart'
import { SectionTitle, useCompany } from '#/components/of/company-sections'
import { EmptyState, StatTile } from '#/components/of/data'
import { fixed } from '#/lib/format'
import { tr, useT } from '#/lib/i18n'
import { qm } from '#/lib/market-api'
import { prefetchCompanyTab } from '#/lib/api'

export const Route = createFileRoute('/companies/$slug/dividends')({
  head: () => ({ meta: [{ title: tr('Dividends · Open Company Facts', 'Dividenden · Open Company Facts') }] }),
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug, (id) => [qm.dividends(id)]),
  component: DividendsTab,
})

/** Dividend per share history from XBRL facts; yield from a user-entered price (we hold no licensed prices). */
function DividendsTab() {
  const t = useT()
  const { company: c } = useCompany()
  const div = useQuery({ ...qm.dividends(c?.id ?? ''), enabled: !!c })
  const [price, setPrice] = useState('')
  if (!c) return null
  // the tab's first blocks at their real size: the four stat tiles, the price field, the chart's title and card
  if (div.isPending) return (
    <div role="status" aria-label={t('Loading dividends', 'Dividenden werden geladen')} className="space-y-8">
      <Skeleton className="h-[14.5rem] lg:h-[7.25rem]" />
      <Skeleton className="h-20 max-w-xs" />
      <div className="space-y-3"><Skeleton className="h-6 w-48" /><Skeleton className="h-80" /></div>
    </div>
  )
  if (!div.data || div.data.years.length === 0) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState icon={<Coins className="size-5" aria-hidden="true" />} title={t('No dividend data', 'Keine Dividendendaten')}
          body={t("This company's XBRL data has no dividend-per-share facts (it may not pay a dividend, or reports only as PDF).", 'Die XBRL-Daten des Unternehmens enthalten keine Angaben zur Dividende je Aktie (es zahlt womöglich keine Dividende oder berichtet nur als PDF).')} />
      </Card>
    )
  }
  const d = div.data
  const rows = d.years.map((y) => ({ ...y, dps: y.dividend_for_year ?? y.dividend_paid_in_year }))
  const latest = rows[rows.length - 1]
  const ccy = latest.dps?.currency ?? ''
  const p = Number(price.replace(',', '.'))
  const yieldPct = latest.dps && p > 0 ? (latest.dps.value / p) * 100 : null

  return (
    <div className="space-y-8">
      <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 shadow-none lg:grid-cols-4">
        <StatTile label={t(`Dividend FY${latest.fiscal_year}`, `Dividende FY${latest.fiscal_year}`)} value={latest.dps ? `${fixed(latest.dps.value, 2)} ${ccy}` : '—'} sub={t('per share', 'je Aktie')} />
        <StatTile label={t('Payout ratio', 'Ausschüttungsquote')} value={latest.payout_ratio !== null ? `${fixed(latest.payout_ratio * 100, 1)} %` : '—'} sub={t('dividend / basic EPS', 'Dividende / unverwässertes EPS')} />
        <StatTile label={t('Dividend growth', 'Dividendenwachstum')} value={d.dividend_cagr !== null ? `${fixed(d.dividend_cagr * 100, 1)} %` : '—'} sub={d.cagr_span ? `CAGR ${d.cagr_span[0]}–${d.cagr_span[1]}` : t('not enough years', 'zu wenige Jahre')} />
        <StatTile label={t('Yield', 'Dividendenrendite')} value={yieldPct !== null ? `${fixed(yieldPct, 2)} %` : '—'} sub={t('needs your price', 'benötigt Ihren Kurs')} />
      </Card>

      <div className="max-w-xs space-y-1">
        <Label htmlFor="div-price">{t(`Share price (${ccy || 'same currency'}) for the yield`, `Aktienkurs (${ccy || 'gleiche Währung'}) für die Rendite`)}</Label>
        <Input id="div-price" name="price" autoComplete="off" inputMode="decimal" placeholder={t('e.g. 250.00…', 'z. B. 250,00 …')} value={price} onChange={(e) => setPrice(e.target.value)} />
        <p className="text-xs text-muted-foreground">{t('We hold no licensed price data. The price stays in your browser.', 'Wir halten keine lizenzierten Kursdaten. Der Kurs bleibt in Ihrem Browser.')}</p>
      </div>

      <section aria-labelledby="h-div-chart" className="space-y-3">
        <SectionTitle id="h-div-chart">{t('Dividend per share', 'Dividende je Aktie')}</SectionTitle>
        <Card className="p-5 shadow-none">
          <BarChart title={t(`Dividend per share (${ccy})`, `Dividende je Aktie (${ccy})`)} unit={ccy} data={rows.map((r) => ({ label: `FY${r.fiscal_year}`, value: r.dps?.value ?? null }))} format={(v) => fixed(v, 2)} />
        </Card>
        {d.possible_split_year && (
          <p className="text-xs text-muted-foreground">{t(`Values are as reported and not split-adjusted. A drop in ${d.possible_split_year} looks like a stock split; growth is measured from then on.`, `Werte wie berichtet, nicht um Aktiensplits bereinigt. Der Rückgang ${d.possible_split_year} sieht nach einem Aktiensplit aus; das Wachstum wird ab dann gemessen.`)}</p>
        )}
      </section>

      <section aria-labelledby="h-div-table" className="space-y-3">
        <SectionTitle id="h-div-table">{t('By fiscal year', 'Nach Geschäftsjahr')}</SectionTitle>
        <Card className="gap-0 overflow-x-auto p-0 shadow-none">
          <table className="w-full min-w-[620px] text-sm">
            <caption className="sr-only">{t(`Dividend history of ${c.name}, oldest first`, `Dividendenhistorie von ${c.name}, älteste zuerst`)}</caption>
            <thead className="bg-muted">
              <tr>
                <th scope="col" className="caps px-4 py-2.5 text-left font-medium">{t('Fiscal year', 'Geschäftsjahr')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('For the year', 'Für das Jahr')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Paid in the year', 'Im Jahr gezahlt')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Basic EPS', 'Unverw. EPS')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Payout', 'Ausschüttung')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-left font-medium">{t('Source', 'Quelle')}</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {rows.map((r) => (
                <tr key={r.fiscal_year}>
                  <th scope="row" className="px-4 py-2.5 text-left font-mono font-normal">FY{r.fiscal_year}</th>
                  <td className="px-4 py-2.5 text-right font-mono">{r.dividend_for_year ? fixed(r.dividend_for_year.value, 2) : '—'}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{r.dividend_paid_in_year ? fixed(r.dividend_paid_in_year.value, 2) : '—'}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{r.eps_basic !== null ? fixed(r.eps_basic, 2) : '—'}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{r.payout_ratio !== null ? `${fixed(r.payout_ratio * 100, 1)} %` : '—'}</td>
                  <td className="px-4 py-2.5">
                    {r.dps ? <Link to="/filings/$id" params={{ id: r.dps.source_filing_id }} className="inline-flex min-h-6 items-center text-link hover:underline" title={r.dps.concept}>{t('filing', 'Bericht')}</Link> : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <p className="text-xs text-muted-foreground">{d.note}</p>
      </section>
    </div>
  )
}
