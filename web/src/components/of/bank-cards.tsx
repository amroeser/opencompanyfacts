/* Bank capital card (company overview) and disclosed customers/suppliers (ownership page). */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Network } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { useT } from '#/lib/i18n'
import { type BankEntity, HttpError, amount, pct, qBanks, sourceLabel, type SupplyEdge } from '#/lib/banks-api'

import { SectionTitle } from './company-sections'
import { OverviewCard } from './company-overview'
import { EmptyState } from './data'

const CARD_METRICS = ['cet1_ratio', 'total_capital_ratio', 'leverage_ratio', 'npl_ratio', 'rwa', 'total_assets']

/** Capital and credit quality from supervisory data. Renders nothing for companies that are not covered banks. */
export function CapitalCard({ slug }: { slug: string }) {
  const t = useT()
  const q = useQuery(qBanks.prudential(slug))
  if (q.isPending) return null
  if (q.isError || !q.data || q.data.entities.length === 0) return null
  const e = q.data.entities[0]
  return (
    <OverviewCard id="h-capital" title={t('Capital & credit quality', 'Kapital und Kreditqualität')} meta={e.ref_date}
      action={<Link to="/banks" search={{ compare: slug }} className="inline-flex min-h-6 items-center text-sm text-link hover:underline">{t('Compare banks', 'Banken vergleichen')}</Link>}>
      <EntityMetrics e={e} />
      {q.data.entities.length > 1 && (
        <p className="border-t px-4 py-2 text-xs text-muted-foreground">
          {t('Also covered:', 'Ebenfalls erfasst:')} {q.data.entities.slice(1).map((x) => `${x.entity_name} (${sourceLabel(t)[x.source]})`).join(', ')}
        </p>
      )}
      <p className="border-t px-4 py-3 text-xs text-muted-foreground">{q.data.note}</p>
    </OverviewCard>
  )
}

function EntityMetrics({ e }: { e: BankEntity }) {
  const t = useT()
  const by = Object.fromEntries(e.metrics.map((m) => [m.metric, m]))
  return (
    <div className="px-4 py-3">
      <p className="text-sm text-muted-foreground">
        {e.entity_name}
        {e.source === 'fdic' && e.holding_name ? <> · {t('insured bank of', 'Einlagenbank von')} {e.holding_name}</> : null}
      </p>
      <dl className="mt-3 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
        {CARD_METRICS.filter((k) => by[k]).map((k) => (
          <div key={k} className="min-w-0">
            <dt className="text-xs text-muted-foreground">{by[k].label}</dt>
            <dd className="font-mono text-base whitespace-nowrap tabular-nums" data-metric={k}>
              {by[k].unit === 'ratio' ? pct(by[k].value) : amount(by[k].value, by[k].unit)}
            </dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 text-xs text-muted-foreground">
        {t('Source:', 'Quelle:')} <a href={e.source_url} target="_blank" rel="noreferrer" className="text-link hover:underline">{sourceLabel(t)[e.source]}</a>
        {' '}({e.licence}).
      </p>
    </div>
  )
}

/** Customers and suppliers as disclosed in annual reports, each with its sentence and a link to the filing. */
export function SupplyChainSection({ slug, name }: { slug: string; name: string }) {
  const t = useT()
  const q = useQuery(qBanks.supplyChain(slug))
  return (
    <section aria-labelledby="h-supply" className="space-y-3">
      <SectionTitle id="h-supply">{t('Customers & suppliers (as disclosed)', 'Kunden und Lieferanten (laut Berichten)')}</SectionTitle>
      {q.isPending ? (
        // most companies show the empty state (about 14 rem), the size this slot is held at while loading
        <div role="status" aria-label={t('Loading customers and suppliers', 'Kunden und Lieferanten werden geladen')}><Skeleton className="h-56" /></div>
      ) : q.isError && !(q.error instanceof HttpError && q.error.status === 404) ? (
        <Card className="p-4 text-sm shadow-none" role="alert">{t('Customers and suppliers could not be loaded. Try again later.', 'Kunden und Lieferanten konnten nicht geladen werden. Bitte später erneut versuchen.')}</Card>
      ) : !q.data || q.data.edges.length === 0 ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<Network className="size-5" aria-hidden />} title={t('No disclosed customers or suppliers', 'Keine genannten Kunden oder Lieferanten')}
            body={t(`None of ${name}'s annual reports in this instance names a major customer or supplier, and no other company names ${name} as one.`, `Keiner der Geschäftsberichte von ${name} in dieser Instanz nennt einen wesentlichen Kunden oder Lieferanten, und kein anderes Unternehmen nennt ${name} als solchen.`)} />
        </Card>
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <EdgeList title={t('Customers', 'Kunden')} edges={q.data.edges.filter((e) => e.relation === 'customer')} />
            <EdgeList title={t('Suppliers', 'Lieferanten')} edges={q.data.edges.filter((e) => e.relation === 'supplier')} />
          </div>
          <p className="text-xs text-muted-foreground">{q.data.note}</p>
        </>
      )}
    </section>
  )
}

function EdgeList({ title, edges }: { title: string; edges: SupplyEdge[] }) {
  const t = useT()
  return (
    <Card className="gap-0 p-0 shadow-none">
      <h3 className="border-b px-4 py-3 text-sm font-semibold">{title} <span className="font-mono text-xs font-normal text-muted-foreground">{edges.length}</span></h3>
      {edges.length === 0 ? (
        <p className="px-4 py-3 text-sm text-muted-foreground">{t('None disclosed.', 'Keine genannt.')}</p>
      ) : (
        <ul className="divide-y">
          {edges.map((e, i) => (
            <li key={`${e.filing.id}-${e.char_offset}-${i}`} className="space-y-1 px-4 py-3">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                <span className="font-medium">
                  {e.counterparty ? (
                    <Link to="/companies/$slug" params={{ slug: e.counterparty.slug }} className="text-link hover:underline">{e.counterparty.name}</Link>
                  ) : (e.counterparty_name ?? <span className="text-muted-foreground">{e.relation === 'customer' ? t('Unnamed customer', 'Ungenannter Kunde') : t('Unnamed supplier', 'Ungenannter Lieferant')}</span>)}
                  {e.direction === 'named_by' && <span className="ml-2 text-xs font-normal text-muted-foreground">{t('names this company', 'nennt dieses Unternehmen')}</span>}
                </span>
                <span className="font-mono text-xs text-muted-foreground">
                  {e.share != null ? t(`${pct(e.share)} of ${e.share_basis ?? 'revenue'} · `, `${pct(e.share)} von ${e.share_basis ?? 'Umsatz'} · `) : ''}{e.fiscal_year ? `FY${e.fiscal_year}` : ''}
                </span>
              </div>
              <blockquote className="border-l-2 pl-3 text-sm text-muted-foreground">{e.sentence}</blockquote>
              <Link to="/filings/$id" params={{ id: e.filing.id }} search={e.char_offset ? { at: e.char_offset } : {}}
                className="inline-flex min-h-6 items-center text-xs text-link hover:underline">
                {e.filing.title ?? t('Source filing', 'Quelldokument')}{e.page ? t(`, page ${e.page}`, `, Seite ${e.page}`) : ''}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
