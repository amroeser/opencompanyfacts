import { useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { Landmark } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { BarChart } from '#/components/of/bar-chart'
import { SectionTitle, useCompany } from '#/components/of/company-sections'
import { EmptyState, StatTile } from '#/components/of/data'
import { fmtAmount, qRates } from '#/lib/rates-api'
import { prefetchCompanyTab } from '#/lib/api'
import { fixed } from '#/lib/format'
import { tr, useT } from '#/lib/i18n'

export const Route = createFileRoute('/companies/$slug/debt')({
  head: () => ({ meta: [{ title: tr('Debt & securities · Open Company Facts', 'Anleihen und Wertpapiere · Open Company Facts') }] }),
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug, (id) => [qRates.debt(id), qRates.instruments(id, 'debt')]),
  component: DebtTab,
})

/** Bonds, notes and shares of the company and its subsidiaries from ESMA FIRDS; maturity ladder per currency. */
function DebtTab() {
  const t = useT()
  const { company: c } = useCompany()
  const debt = useQuery({ ...qRates.debt(c?.id ?? ''), enabled: !!c })
  const [cls, setCls] = useState<'debt' | 'equity'>('debt')
  const inst = useQuery({ ...qRates.instruments(c?.id ?? '', cls), enabled: !!c })
  if (!c) return null
  if (debt.isPending) return <div role="status" aria-label={t('Loading debt', 'Anleihen werden geladen')} className="space-y-3"><Skeleton className="h-28" /><Skeleton className="h-64" /></div>
  const d = debt.data
  if (!d || !d.lookup) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState icon={<Landmark className="size-5" aria-hidden="true" />} title={t('Securities not looked up yet', 'Wertpapiere noch nicht abgefragt')}
          body={c.lei ? t('The instruments job reads ESMA FIRDS for companies with an LEI, a few hundred per day; this company is still in the queue.', 'Der Instrumente-Job liest ESMA FIRDS für Unternehmen mit LEI, einige Hundert pro Tag; dieses Unternehmen steht noch in der Warteschlange.') : t('Securities are looked up by LEI, and this company has none on record.', 'Wertpapiere werden über die LEI abgefragt, und für dieses Unternehmen ist keine hinterlegt.')} />
      </Card>
    )
  }
  const main = d.by_currency[0]
  return (
    <div className="space-y-8">
      <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 shadow-none lg:grid-cols-4">
        <StatTile label={t('Outstanding issues', 'Ausstehende Emissionen')} value={String(d.by_currency.reduce((s, x) => s + x.count, 0))} sub={t(`debt, ${d.by_currency.length} currencies`, `Fremdkapital, ${d.by_currency.length} Währungen`)} />
        <StatTile label={t(`Issued nominal (${main?.currency ?? '—'})`, `Emittierter Nennwert (${main?.currency ?? '—'})`)} value={main ? fmtAmount(main.nominal_total) : '—'} sub={t('largest currency', 'größte Währung')} />
        <StatTile label={t('Weighted coupon', 'Gewichteter Kupon')} value={main?.weighted_coupon_pct != null ? `${fixed(main.weighted_coupon_pct, 2)} %` : '—'} sub={t('fixed-rate issues, by nominal', 'festverzinsliche Emissionen, nach Nennwert')} />
        <StatTile label={t('Years to maturity', 'Restlaufzeit in Jahren')} value={main?.weighted_years_to_maturity != null ? fixed(main.weighted_years_to_maturity, 1) : '—'} sub={t('nominal-weighted', 'nennwertgewichtet')} />
      </Card>

      {d.by_currency.slice(0, 3).map((x) => (
        <section key={x.currency} aria-labelledby={`h-ladder-${x.currency}`} className="space-y-3">
          <SectionTitle id={`h-ladder-${x.currency}`}>{t('Maturity ladder,', 'Fälligkeitsprofil,')} {x.currency}</SectionTitle>
          <Card className="p-5 shadow-none">
            <BarChart title={t(`Issued nominal maturing per year (${x.currency})`, `Fälliger Nennwert je Jahr (${x.currency})`)} unit={x.currency}
              data={x.ladder.map((y) => ({ label: String(y.year), value: y.nominal_total }))} format={(v) => fmtAmount(v)} />
            {x.perpetual_or_undated > 0 && <p className="mt-2 text-xs text-muted-foreground">{t(`${x.perpetual_or_undated} issues without a maturity date (perpetual or not reported) are not in the ladder.`, `${x.perpetual_or_undated} Emissionen ohne Fälligkeitstermin (unbefristet oder nicht gemeldet) sind nicht im Fälligkeitsprofil enthalten.`)}</p>}
          </Card>
        </section>
      ))}

      <section aria-labelledby="h-issuers" className="space-y-3">
        <SectionTitle id="h-issuers">{t('Issuing entities', 'Emittierende Gesellschaften')}</SectionTitle>
        <ul className="grid gap-1 text-sm sm:grid-cols-2">
          {d.issuers.map((i) => <li key={i.lei}><span className="font-medium">{i.name}</span> <span className="font-mono text-xs text-muted-foreground">{i.lei}</span> · {i.count}</li>)}
        </ul>
      </section>

      <section aria-labelledby="h-inst" className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <SectionTitle id="h-inst">{t('Securities', 'Wertpapiere')}</SectionTitle>
          <div role="group" aria-label={t('Asset class', 'Anlageklasse')} className="flex gap-1 text-sm">
            {(['debt', 'equity'] as const).map((k) => (
              <button key={k} type="button" aria-pressed={cls === k} onClick={() => setCls(k)}
                className={`rounded-md border px-3 py-1 ${cls === k ? 'bg-primary text-primary-foreground' : 'bg-background'}`}>{k === 'debt' ? t('Bonds & notes', 'Anleihen') : t('Shares', 'Aktien')}</button>
            ))}
          </div>
        </div>
        <Card className="gap-0 overflow-x-auto p-0 shadow-none">
          <table className="w-full min-w-[820px] text-sm">
            <caption className="sr-only">{cls === 'debt' ? t(`Outstanding bonds and notes of ${c.name} and subsidiaries`, `Ausstehende Anleihen von ${c.name} und Tochtergesellschaften`) : t(`Shares and depositary receipts of ${c.name} and subsidiaries`, `Aktien und Hinterlegungsscheine von ${c.name} und Tochtergesellschaften`)}</caption>
            <thead className="bg-muted"><tr>
              <th scope="col" className="caps px-3 py-2 text-left font-medium">ISIN</th>
              <th scope="col" className="caps px-3 py-2 text-left font-medium">{t('Name', 'Name')}</th>
              <th scope="col" className="caps px-3 py-2 text-left font-medium">{t('Issuer', 'Emittent')}</th>
              {cls === 'debt' && <><th scope="col" className="caps px-3 py-2 text-right font-medium">{t('Coupon', 'Kupon')}</th>
                <th scope="col" className="caps px-3 py-2 text-left font-medium">{t('Maturity', 'Fälligkeit')}</th>
                <th scope="col" className="caps px-3 py-2 text-left font-medium">{t('Rank', 'Rang')}</th></>}
              <th scope="col" className="caps px-3 py-2 text-right font-medium">{t('Nominal', 'Nennwert')}</th>
              <th scope="col" className="caps px-3 py-2 text-right font-medium">{t('Venues', 'Handelsplätze')}</th>
            </tr></thead>
            <tbody className="divide-y">
              {inst.data?.items.slice(0, 500).map((i) => (
                <tr key={i.isin}>
                  <th scope="row" className="px-3 py-1.5 text-left font-mono font-normal">{i.isin}</th>
                  <td className="max-w-[28ch] truncate px-3 py-1.5" title={i.full_name ?? ''}>{i.full_name ?? i.short_name ?? '—'}</td>
                  <td className="max-w-[22ch] truncate px-3 py-1.5 text-muted-foreground" title={i.issuer_name ?? c.name}>{i.issuer_name ?? c.name}</td>
                  {cls === 'debt' && <><td className="px-3 py-1.5 text-right font-mono">{i.fixed_rate != null ? `${fixed(i.fixed_rate, 3)} %` : i.floating ? t('floating', 'variabel') : '—'}</td>
                    <td className="px-3 py-1.5 font-mono">{i.maturity_date ?? t('none', 'keine')}</td>
                    <td className="px-3 py-1.5">{i.seniority ?? '—'}</td></>}
                  <td className="px-3 py-1.5 text-right font-mono">{i.nominal_total != null ? `${fmtAmount(i.nominal_total)} ${i.currency ?? ''}` : '—'}</td>
                  <td className="px-3 py-1.5 text-right font-mono" title={i.venues.join(', ')}>{i.venues.length}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        {inst.data && inst.data.count > 500 && <p className="text-xs text-muted-foreground">{t(`First 500 of ${inst.data.count}; the API returns all.`, `Die ersten 500 von ${inst.data.count}; die API liefert alle.`)}</p>}
      </section>

      <p className="text-xs text-muted-foreground">
        {d.terminated_before_maturity > 0 && t(`${d.terminated_before_maturity} further issues have not matured but no EU venue trades them any more (called, bought back or delisted); they are not in the figures above. `, `${d.terminated_before_maturity} weitere Emissionen sind nicht fällig, werden aber an keinem EU-Handelsplatz mehr gehandelt (gekündigt, zurückgekauft oder delistet); sie sind in den Zahlen oben nicht enthalten. `)}
        {d.note} {t(`Looked up ${d.lookup.looked_at.slice(0, 10)} across ${d.lookup.leis} LEIs`, `Abgefragt am ${d.lookup.looked_at.slice(0, 10)} über ${d.lookup.leis} LEIs`)}{d.lookup.truncated ? t(' (list cut at the per-company limit)', ' (Liste am Limit je Unternehmen abgeschnitten)') : ''}.
        {t('Sources:', 'Quellen:')} {d.sources.map((s, i) => <span key={s.url}>{i ? '; ' : ''}<a className="text-link hover:underline" href={s.url} target="_blank" rel="noopener noreferrer">{s.name}</a> ({s.licence})</span>)}.
      </p>
    </div>
  )
}
