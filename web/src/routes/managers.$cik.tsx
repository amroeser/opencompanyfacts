import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Briefcase } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, StatTile } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { MarketApiError, num, qm, usd } from '#/lib/market-api'
import { pct } from '#/lib/format'
import { type T, tr, useT } from '#/lib/i18n'

export const Route = createFileRoute('/managers/$cik')({
  head: () => ({ meta: [{ title: tr('Investor portfolio · Open Company Facts', 'Investorenportfolio · Open Company Facts') }] }),
  loader: ({ context, params }) => { if (typeof window !== 'undefined') void context.queryClient.prefetchQuery(qm.manager(params.cik, 200)) },
  component: ManagerPage,
})

const CHANGE_LABEL = (t: T): Record<string, string> => ({ new: t('New', 'Neu'), added: t('Added', 'Aufgestockt'), reduced: t('Reduced', 'Reduziert'), unchanged: t('Unchanged', 'Unverändert'), exited: t('Sold out', 'Verkauft') })
const CHANGE_CLASS: Record<string, string> = { new: 'text-success', added: 'text-success', reduced: 'text-danger', exited: 'text-danger', unchanged: 'text-muted-foreground' }

/** One 13F filer's reported portfolio (latest quarter) with changes against the previous quarter. */
function ManagerPage() {
  const { cik } = Route.useParams()
  const t = useT()
  const [limit, setLimit] = useState(200)          // the largest positions first; the rest on request (Citadel files 13,000+)
  const m = useQuery(qm.manager(cik, limit))
  // the first screen at its real size (title, subtitle, four stat tiles, the positions table); the page is always longer than one screen
  if (m.isPending) return (
    <Page crumbs={[{ label: t('Investors', 'Investoren'), to: '/managers' }, { label: t('Investor', 'Investor') }]}>
      <div role="status" aria-label={t('Loading portfolio', 'Portfolio wird geladen')} className="min-h-svh">
        <Skeleton className="h-10 w-3/4 max-w-xl" /><Skeleton className="mt-2 h-5 w-2/3 max-w-md" />
        <Skeleton className="mt-6 h-[15rem] lg:h-32" /><Skeleton className="mt-8 h-7 w-32" /><Skeleton className="mt-3 h-96" />
      </div>
    </Page>
  )
  if (m.isError || !m.data) {
    const nf = m.error instanceof MarketApiError && m.error.status === 404
    return <Page crumbs={[{ label: t('Investors', 'Investoren'), to: '/managers' }, { label: nf ? t('Not found', 'Nicht gefunden') : t('Investor', 'Investor') }]}><Card className="p-0"><EmptyState icon={<Briefcase className="size-5" aria-hidden="true" />} title={nf ? t('Investor not found', 'Investor nicht gefunden') : t('Portfolio could not be loaded', 'Portfolio konnte nicht geladen werden')} body={nf ? t('Only 13F filers holding companies in this instance, and the featured investors, are stored.', 'Gespeichert sind nur 13F-Melder, die Unternehmen dieser Instanz halten, sowie die vorgestellten Investoren.') : t('The server did not answer. Reload the page in a moment.', 'Der Server hat nicht geantwortet. Laden Sie die Seite gleich neu.')} action={<Link to="/managers" className="text-link hover:underline">{t('All investors', 'Alle Investoren')}</Link>} /></Card></Page>
  }
  const d = m.data
  const top10 = d.positions.filter((p) => !p.put_call).slice(0, 10).reduce((s, p) => s + p.weight, 0)
  const nPos = d.positions_total ?? d.positions.length
  const nExit = d.exited_total ?? d.exited.length
  const more = nPos + nExit > d.positions.length + d.exited.length
  const changeLabel = CHANGE_LABEL(t)

  return (
    <Page crumbs={[{ label: t('Investors', 'Investoren'), to: '/managers' }, { label: d.name }]}>
      <h1 className="font-display text-headline font-semibold text-balance" title={d.name_as_filed ?? undefined}>{d.name}</h1>
      <p className="mt-1 text-sm text-muted-foreground">{t('13F portfolio for the quarter ended ', '13F-Portfolio für das Quartal zum ')}<span className="font-mono">{d.period_end}</span>{d.previous_period_end ? <> · {t('changes vs.', 'Veränderungen ggü.')} <span className="font-mono">{d.previous_period_end}</span></> : null} · CIK <span className="font-mono">{d.cik}</span></p>

      <Card className="mt-6 grid grid-cols-2 gap-px overflow-hidden bg-border p-0 py-0 shadow-none lg:grid-cols-4 [&>*]:bg-card">
        <StatTile label={t('Reported value', 'Gemeldeter Wert')} value={usd(d.total_value_usd)} sub={d.options_value_usd ? t(`shares; options on ${usd(d.options_value_usd)} not counted`, `Aktien; Optionen auf ${usd(d.options_value_usd)} nicht mitgezählt`) : t('13F long positions', '13F-Long-Positionen')} />
        <StatTile label={t('Positions', 'Positionen')} value={num(nPos)} sub={t('securities and options', 'Wertpapiere und Optionen')} />
        <StatTile label={t('Top 10 weight', 'Gewicht der Top 10')} value={pct(top10 * 100, 1)} sub={t('concentration', 'Konzentration')} />
        <StatTile label={t('Sold out', 'Verkauft')} value={num(nExit)} sub={d.previous_period_end ? t('since last quarter', 'seit dem Vorquartal') : t('needs two quarters', 'braucht zwei Quartale')} />
      </Card>

      <section aria-labelledby="h-pos" className="mt-8 space-y-3">
        <h2 id="h-pos" className="text-lg font-semibold">{t('Positions', 'Positionen')}</h2>
        <Card className="gap-0 overflow-x-auto p-0 shadow-none">
          <table className="w-full min-w-[720px] text-sm tabular-nums">
            <caption className="sr-only">{t(`Portfolio positions of ${d.name}, by value`, `Portfoliopositionen von ${d.name}, nach Wert`)}</caption>
            <thead className="bg-muted">
              <tr>
                {[t('Security', 'Wertpapier'), t('Value', 'Wert'), t('Weight', 'Gewicht'), t('Shares', 'Stück'), t('Change', 'Veränderung')].map((h, i) => <th key={i} scope="col" className={`caps px-4 py-2.5 font-medium ${i ? 'text-right' : 'text-left'}`}>{h}</th>)}
              </tr>
            </thead>
            <tbody className="divide-y">
              {[...d.positions, ...d.exited].map((p) => (
                // a long list renders only the rows near the view; 37px is one row's height, so the scrollbar stays true
                <tr key={`${p.cusip}-${p.put_call ?? ''}-${p.change}`} className="[contain-intrinsic-size:auto_37px] [content-visibility:auto]">
                  <th scope="row" className="px-4 py-2.5 text-left font-normal">
                    {p.company_slug ? <Link to="/companies/$slug" params={{ slug: p.company_slug }} className="text-link hover:underline">{p.company_name ?? p.issuer_name}</Link> : p.issuer_name}
                    <span className="ml-2 font-mono text-xs text-subtle">{p.title_of_class ?? ''}{p.put_call ? ` · ${p.put_call}` : ''}</span>
                  </th>
                  <td className="px-4 py-2.5 text-right font-mono">{p.change === 'exited' ? '—' : usd(p.value_usd)}</td>
                  <td className="px-4 py-2.5 text-right font-mono">
                    {p.change === 'exited' ? '—' : (
                      <span className="inline-flex items-center justify-end gap-2">
                        <span className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-muted sm:inline-block" aria-hidden="true">
                          <span className="block h-full bg-chart-1" style={{ width: `${Math.min(100, p.weight * 100 * 3)}%` }} />
                        </span>
                        {pct(p.weight * 100, 2)}
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono">{num(p.change === 'exited' ? p.previous_shares : p.shares)}</td>
                  <td className={`px-4 py-2.5 text-right ${CHANGE_CLASS[p.change ?? ''] ?? ''}`}>{p.change ? changeLabel[p.change] : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        {more ? (
          <p className="text-sm">
            {t(
              `Showing the ${num(d.positions.length)} largest of ${num(nPos)} positions${nExit ? ` and ${num(d.exited.length)} of ${num(nExit)} sold-out lines` : ''}.`,
              `Angezeigt: die ${num(d.positions.length)} größten von ${num(nPos)} Positionen${nExit ? ` und ${num(d.exited.length)} von ${num(nExit)} verkauften Positionen` : ''}.`,
            )}{' '}
            <button type="button" disabled={m.isFetching} onClick={() => setLimit((l) => l * 5)} className="text-link underline underline-offset-2 disabled:opacity-60">
              {m.isFetching ? t('Loading…', 'Wird geladen…') : t(`Show ${num(Math.min(nPos, limit * 5))}`, `${num(Math.min(nPos, limit * 5))} anzeigen`)}
            </button>
          </p>
        ) : null}
        <p className="text-xs text-muted-foreground">{t('Source: ', 'Quelle: ')}<a href={d.source.url} target="_blank" rel="noopener noreferrer" className="text-link underline">{d.source.name}</a> ({d.source.licence}). {t('13F shows long US-listed positions only, 45 days after quarter end; it is not the full portfolio.', '13F zeigt nur Long-Positionen in US-notierten Werten, 45 Tage nach Quartalsende; es ist nicht das vollständige Portfolio.')}</p>
      </section>
    </Page>
  )
}
