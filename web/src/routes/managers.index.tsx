import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Briefcase } from 'lucide-react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { tr, useT } from '#/lib/i18n'
import { type ManagerRef, num, qm, usd } from '#/lib/market-api'

export const Route = createFileRoute('/managers/')({
  head: () => ({ meta: [{ title: tr('Investors · Open Company Facts', 'Investoren · Open Company Facts') }] }),
  component: ManagersPage,
})

/** the API sends the name as filed next to the readable one (CITADEL ADVISORS LLC -> Citadel Advisors LLC) */
const asFiled = (m: ManagerRef) => m.name_as_filed ?? undefined

/** Featured 13F filers (a list curated for teaching; names come from the filings). */
function ManagersPage() {
  const t = useT()
  const list = useQuery(qm.managers())
  return (
    <Page>
      <p className="caps">SEC Form 13F</p>
      <h1 className="mt-2 font-display text-headline font-semibold text-balance">{t('Investors', 'Investoren')}</h1>
      <p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">
        {t('Well-known institutional investors and what they reported in their latest 13F filing. Pick one to see positions and changes against the previous quarter.', 'Bekannte institutionelle Investoren und was sie in ihrer jüngsten 13F-Meldung angegeben haben. Ein Klick zeigt Positionen und Veränderungen gegenüber dem Vorquartal.')}
      </p>
      <Card className="mt-6 gap-0 overflow-x-auto p-0 shadow-none">
        {list.isPending ? (
          // as tall as the featured list (about a dozen rows), so the footer does not start in view and fly out
          <div role="status" aria-label={t('Loading investors', 'Investoren werden geladen')} className="space-y-2 p-4">{Array.from({ length: 12 }, (_, i) => `sk-${i}`).map((k) => <Skeleton key={k} className="h-10" />)}</div>
        ) : list.isError ? (
          <EmptyState icon={<Briefcase className="size-5" aria-hidden="true" />} title={t('Investors could not be loaded', 'Die Investoren konnten nicht geladen werden')}
            body={t('The server did not answer. Try again in a moment.', 'Der Server hat nicht geantwortet. Bitte gleich noch einmal versuchen.')}
            action={<Button variant="outline" size="sm" onClick={() => list.refetch()}>{t('Try again', 'Erneut versuchen')}</Button>} />
        ) : !list.data?.length ? (
          <EmptyState icon={<Briefcase className="size-5" aria-hidden="true" />} title={t('No investors yet', 'Noch keine Investoren')}
            body={t('This instance has not loaded any 13F filings yet.', 'Diese Instanz hat noch keine 13F-Meldungen geladen.')} />
        ) : (
          <table className="w-full min-w-[640px] text-sm">
            <caption className="sr-only">{t('Investors by reported 13F value, latest quarter', 'Investoren nach gemeldetem 13F-Wert, jüngstes Quartal')}</caption>
            <thead className="bg-muted">
              <tr>
                <th scope="col" className="caps px-4 py-2.5 text-left font-medium">{t('Investor', 'Investor')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Portfolio value', 'Portfoliowert')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Positions', 'Positionen')}</th>
                <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Quarter ended', 'Quartalsende')}</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {list.data.map((m) => (
                <tr key={m.cik}>
                  <th scope="row" className="px-4 py-2.5 text-left font-normal">
                    <Link to="/managers/$cik" params={{ cik: m.cik }} title={asFiled(m) !== m.name ? asFiled(m) : undefined}
                      className="font-medium text-link hover:underline">{m.name}</Link>
                  </th>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">{usd(m.total_value_usd)}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">{num(m.positions)}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-muted-foreground">{m.period_end ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      <p className="mt-3 text-xs text-muted-foreground">{t('Source: SEC Form 13F data sets (US public domain). Values are the long US-listed positions reported, in US dollars.', 'Quelle: SEC-Form-13F-Datensätze (US-Gemeinfreiheit). Die Werte sind die gemeldeten Long-Positionen in US-börsennotierten Wertpapieren, in US-Dollar.')}</p>
    </Page>
  )
}
