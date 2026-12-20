import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { LineChart as LineIcon } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { BreadthLine, ReportsWeek } from '#/components/of/market-overview'
import { CotSection, SentimentPanel } from '#/components/of/market-mood'
import { MarketMovesPanel } from '#/components/of/price-moves'
import { Page } from '#/components/of/shell'
import { numLocale, tr, useT } from '#/lib/i18n'
import { type IndexSummary, qIdx, signedPct } from '#/lib/indices-api'
import { type BreadthIndex, qmo } from '#/lib/market-overview-api'

export const Route = createFileRoute('/indices/')({
  head: () => ({ meta: [{ title: tr('Indices · Open Company Facts', 'Indizes · Open Company Facts') }] }),
  component: IndicesPage,
})

const REGIONS: { label: string; de: string; test: (i: IndexSummary) => boolean }[] = [
  { label: 'Germany', de: 'Deutschland', test: (i) => i.region === 'DE' },
  { label: 'Europe', de: 'Europa', test: (i) => i.region !== 'DE' && i.region !== 'US' },
  { label: 'United States', de: 'USA', test: (i) => i.region === 'US' },
]

function IndicesPage() {
  const t = useT()
  const list = useQuery(qIdx.list())
  const breadth = useQuery(qmo.breadthAll())
  const byCode = new Map((breadth.data?.indices ?? []).map((b) => [b.index, b]))
  // Without the optional price provider no index has a level: say so once instead of on every card.
  const anyLevel = list.data?.some((i) => i.level) ?? true
  return (
    <Page>
      <header className="max-w-3xl">
        <h1 className="font-display text-headline font-semibold">{t('Indices', 'Indizes')}</h1>
        <p className="mt-2 text-muted-foreground">
          {list.data ? t(`${list.data.length} stock market indices`, `${list.data.length} Aktienindizes`) : t('Stock market indices', 'Aktienindizes')}{' '}
          {t('with their members, fundamentals and sectors. Member lists come from Wikipedia (CC BY-SA 4.0), and every list names its source page and the date it was read.',
            'mit ihren Mitgliedern, Fundamentaldaten und Branchen. Die Mitgliederlisten stammen aus Wikipedia (CC BY-SA 4.0); jede Liste nennt ihre Quellseite und das Abrufdatum.')}
        </p>
        {!anyLevel && <p className="mt-2 text-sm text-muted-foreground">{t('Index levels need the optional price provider, which this instance does not use.', 'Indexstände erfordern den optionalen Kursanbieter, den diese Instanz nicht nutzt.')}</p>}
      </header>

      {list.isError ? (
        <EmptyState icon={<LineIcon className="size-5" aria-hidden="true" />} title={t('The index list could not be loaded', 'Die Indexliste konnte nicht geladen werden')} body={t('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')} />
      ) : list.isPending ? (
        <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4" role="status" aria-label={t('Loading indices', 'Indizes werden geladen')}>
          {Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-32 w-full" />)}
        </div>
      ) : (
        REGIONS.map((r) => {
          const items = list.data.filter(r.test)
          if (!items.length) return null
          return (
            <section key={r.label} className="mt-8" aria-labelledby={`reg-${r.label}`}>
              <h2 id={`reg-${r.label}`} className="text-lg font-semibold">{t(r.label, r.de)}</h2>
              <ul className="mt-3 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {items.map((i) => <IndexCard key={i.code} i={i} showLevel={anyLevel} breadth={byCode.get(i.code)} />)}
              </ul>
            </section>
          )
        })
      )}
      {/* OCF market sentiment index and CFTC positioning (hidden until their jobs have run) */}
      <SentimentPanel />
      <CotSection />
      {/* abnormal moves of the latest trading day across companies (hidden without the price provider) */}
      <MarketMovesPanel />
      {/* reporting dates of index members this week: releases with the move on the day, and estimates */}
      <ReportsWeek />

      <p className="mt-8 max-w-3xl text-sm text-muted-foreground">
        {anyLevel ? t('Index levels come from the optional price provider of this instance and are shown only, never exported. ', 'Indexstände stammen vom optionalen Kursanbieter dieser Instanz und werden nur angezeigt, nie exportiert. ') : ''}{t('Index names are trademarks of their providers; this project is not affiliated with them.', 'Indexnamen sind Marken ihrer Anbieter; dieses Projekt ist mit ihnen nicht verbunden.')}
      </p>
    </Page>
  )
}

function IndexCard({ i, showLevel, breadth }: { i: IndexSummary; showLevel: boolean; breadth?: BreadthIndex }) {
  const t = useT()
  const ch = i.level?.change_1d_pct
  const share = i.members ? i.with_financials / i.members : 0
  return (
    <li>
      <Card className="relative h-full gap-2 p-4 shadow-none transition-colors hover:bg-muted/40">
        {/* the link covers the card, so the whole card is the target */}
        <Link to="/indices/$code" params={{ code: i.code }} className="font-semibold after:absolute after:inset-0 after:rounded-[inherit] hover:text-link">{i.name}</Link>
        <p className="font-mono text-xs text-subtle" translate="no">{i.code} · {i.currency}</p>
        {i.level ? (
          <p className="font-mono text-sm tabular-nums">
            {i.level.close.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}{' '}
            <span className={ch == null ? '' : ch >= 0 ? 'text-success' : 'text-destructive'}>{signedPct(ch)}</span>
          </p>
        ) : showLevel ? <p className="text-sm text-muted-foreground">{t('No level data', 'Kein Indexstand')}</p> : null}
        <BreadthLine b={breadth} />
        <p className="mt-auto text-sm text-muted-foreground">
          <span className="font-mono tabular-nums text-foreground">{i.members}</span> {t('members', 'Mitglieder')}{i.members_expected && i.members !== i.members_expected ? t(` (nominal ${i.members_expected})`, ` (nominell ${i.members_expected})`) : ''}
        </p>
        <div>
          <div className="h-1 overflow-hidden rounded-full bg-muted" aria-hidden="true">
            <div className="h-full rounded-full bg-chart-1/60" style={{ width: `${Math.round(share * 100)}%` }} />
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            <span className="font-mono tabular-nums">{i.with_financials}</span> {t('with standardised financials', 'mit standardisierten Finanzdaten')}
          </p>
        </div>
      </Card>
    </li>
  )
}
