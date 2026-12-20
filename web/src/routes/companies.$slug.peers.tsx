import { useQuery } from '@tanstack/react-query'
import { prefetchCompanyTab } from '#/lib/api'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { Users } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { useCompany } from '#/components/of/company-sections'
import { CompanyLogoById } from '#/components/of/company-logo'
import { EmptyState } from '#/components/of/data'
import { ScrollRegion } from '#/components/of/financial-table'
import { fmtMetric, qk } from '#/lib/scores-api'
import { cn } from '#/lib/utils'
import { useT } from '#/lib/i18n'

/** Column headers: sentence case, short lines (at most three) instead of a tall tracked-caps stack; full label in the title. */
const HEAD = 'py-2.5 align-bottom text-xs font-medium text-muted-foreground'

export const Route = createFileRoute('/companies/$slug/peers')({
  validateSearch: (s: Record<string, unknown>): { basis?: 'country' } => (s.basis === 'country' ? { basis: 'country' } : {}),
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug, (id) => [qk.peers(id, 'auto')]),
  component: PeersTab,
})

/** S03d: peers by industry (SIC group or Wikidata industry) or by country, with key metrics side by side. */
function PeersTab() {
  const t = useT()
  const { company: c } = useCompany()
  const { basis } = Route.useSearch()
  const navigate = useNavigate({ from: '/companies/$slug/peers' })
  const peers = useQuery(qk.peers(c?.id ?? '', basis === 'country' ? 'country' : 'auto'))
  if (!c) return null
  const d = peers.data

  return (
    <section aria-labelledby="h-peers" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="h-peers" className="text-base font-semibold tracking-tight">{t('Peers', 'Vergleichsunternehmen')}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{t('Latest fiscal year per company; amounts in each company’s own currency.', 'Jüngstes Geschäftsjahr je Unternehmen; Beträge in der jeweiligen Berichtswährung.')}</p>
          {/* the basis arrives with the peers: its own line, held at that height while loading */}
          <div className="min-h-[1lh] text-sm text-muted-foreground">
            {d ? t(`Basis: ${d.basis_label}.`, `Basis: ${d.basis_label}.`) : peers.isPending ? <Skeleton className="inline-block h-4 w-56 align-middle" /> : null}
          </div>
        </div>
        <ToggleGroup
          type="single"
          variant="outline"
          value={basis === 'country' ? 'country' : 'industry'}
          onValueChange={(v) => v && navigate({ search: v === 'country' ? { basis: 'country' } : {}, replace: true, resetScroll: false })}
          aria-label={t('Group peers by', 'Vergleichsunternehmen gruppieren nach')}
        >
          <ToggleGroupItem value="industry">{t('By industry', 'Nach Branche')}</ToggleGroupItem>
          <ToggleGroupItem value="country">{t('By country', 'Nach Land')}</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <Card className="gap-0 overflow-hidden p-0 shadow-none">
        {peers.isPending ? (
          // header row (up to three lines of metric names) and eight two-line company rows, the usual size of a peer group
          <div className="divide-y" role="status" aria-label={t('Loading peers', 'Vergleichsunternehmen werden geladen')}><Skeleton className="h-[4.5rem] rounded-none" />{Array.from({ length: 8 }, (_, i) => `sk-${i}`).map((k) => <div key={k} className="px-4 py-2.5"><Skeleton className="h-9" /></div>)}</div>
        ) : peers.isError || !d || d.items.length <= 1 ? (
          <EmptyState icon={<Users className="size-5" aria-hidden="true" />} title={t('No peers yet', 'Noch keine Vergleichsunternehmen')} body={t('No other company in this instance shares this industry or country.', 'Kein anderes Unternehmen dieser Instanz teilt diese Branche oder dieses Land.')} />
        ) : (
          <ScrollRegion label={t('Peer comparison, scrolls sideways', 'Peergroup-Vergleich, seitlich scrollbar')}>
            <table className="w-full min-w-[720px] text-sm">
              <caption className="sr-only">{t(`Peers of ${c.name}: ${d.basis_label}`, `Vergleichsunternehmen von ${c.name}: ${d.basis_label}`)}</caption>
              <thead className="bg-muted">
                <tr>
                  <th scope="col" className={cn(HEAD, 'sticky left-0 z-10 w-[26%] min-w-[220px] bg-muted px-4 text-left sm:min-w-[260px]')}>{t('Company', 'Unternehmen')}</th>
                  <th scope="col" className={cn(HEAD, 'px-3 text-left')}>FY</th>
                  {d.columns.map((m) => (
                    <th key={m.code} scope="col" className={cn(HEAD, 'px-3 text-right')}>
                      <span className="ml-auto line-clamp-3 max-w-[14ch] text-balance" title={m.label}>{m.label}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y">
                {d.items.map((p) => (
                  <tr key={p.company_id} className={p.is_self ? 'bg-brand-soft' : 'hover:bg-muted/50'}>
                    <th scope="row" className={cn('sticky left-0 z-10 px-4 py-2.5 text-left font-medium', p.is_self ? 'bg-brand-soft' : 'bg-card')}>
                      <span className="flex items-center gap-2.5"><CompanyLogoById id={p.company_id} name={p.name} size="xs" /><span className="min-w-0">
                      {p.is_self ? <span>{p.name} <span className="text-xs font-normal text-muted-foreground">{t('(this company)', '(dieses Unternehmen)')}</span></span>
                        : <Link to="/companies/$slug" params={{ slug: p.slug }} preload="intent" className="line-clamp-2 hover:text-link">{p.name}</Link>}
                      {(() => {
                        const meta = [p.country_code, p.industry].filter(Boolean).join(' · ')
                        return meta ? <span className="block max-w-[18rem] truncate text-xs font-normal text-muted-foreground" title={meta}>{meta}</span> : null
                      })()}
                      </span></span>
                    </th>
                    <td className="px-3 py-2.5 font-mono text-xs text-muted-foreground">{p.fiscal_year ?? '—'}</td>
                    {d.columns.map((m) => <td key={m.code} className="px-3 py-2.5 text-right font-mono tabular-nums whitespace-nowrap">{fmtMetric(p.values[m.code], m, p.currency)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        )}
      </Card>
    </section>
  )
}
