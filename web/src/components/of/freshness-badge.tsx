/* Freshness badge on the company header (fix:freshness): how current the figures are, when the latest filing came
 * out, and how long the source took. A compact pill opens a popover with the details. Data: app/routers/trust.py. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Clock } from 'lucide-react'

import { Popover, PopoverContent, PopoverTrigger } from '#/components/ui/popover'
import { Skeleton } from '#/components/ui/skeleton'
import { qt, type Freshness } from '#/lib/trust-api'
import { numLocale, type T, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'

const days = (t: T, n: number | null | undefined) => (n == null ? '—' : n === 1 ? t('1 day', '1 Tag') : t(`${n.toLocaleString(numLocale())} days`, `${n.toLocaleString(numLocale())} Tage`))

export function freshnessLabel(f: Freshness, t: T): string {
  if (f.figures) return t(`Figures as of ${f.figures.period_end}`, `Zahlen per ${f.figures.period_end}`)
  if (f.latest_filing) return t(`Latest filing ${f.latest_filing.published}`, `Letzte Veröffentlichung ${f.latest_filing.published}`)
  return t('No filings yet', 'Noch keine Veröffentlichungen')
}

export function FreshnessBadge({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(qt.freshness(companyId))
  if (q.isPending) return <Skeleton className="h-6 w-40 rounded-full" role="status" aria-label={t('Loading data freshness', 'Aktualität der Daten wird geladen')} />
  if (q.isError || !q.data) return null
  const f = q.data
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" data-testid="freshness-badge"
          className={cn('inline-flex h-6 items-center gap-1.5 rounded-full border px-2 font-mono text-xs hover:border-foreground focus-visible:outline-2 focus-visible:outline-ring',
            f.stale ? 'border-warning text-warning' : 'text-muted-foreground')}
          aria-label={`${freshnessLabel(f, t)}${f.stale ? t(', a newer report may be overdue', ', ein neuerer Bericht ist möglicherweise überfällig') : ''}. ${t('Show data freshness', 'Aktualität der Daten anzeigen')}`}>
          <Clock className="size-3" aria-hidden="true" />
          {freshnessLabel(f, t)}
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-96 max-w-[calc(100vw-2rem)] text-sm" align="start">
        <p className="font-medium">{t('How current is this page?', 'Wie aktuell ist diese Seite?')}</p>
        <dl className="mt-3 space-y-3">
          <div>
            <dt className="caps text-xs text-muted-foreground">{t('Standardised figures', 'Standardisierte Zahlen')}</dt>
            {f.figures ? (
              <dd className="mt-0.5">
                {t(`FY${f.figures.fiscal_year}, period ended`, `FY${f.figures.fiscal_year}, Periodenende`)} <span className="font-mono">{f.figures.period_end}</span>
                <span className="block text-xs text-muted-foreground">
                  {t('from', 'aus')} <Link to="/filings/$id" params={{ id: f.figures.filing_id }} className="text-link hover:underline">{f.figures.filing_title}</Link>,
                  {' '}{t(`published ${f.figures.published} (${days(t, f.figures.report_lag_days)} after the fiscal year end)`, `veröffentlicht ${f.figures.published} (${days(t, f.figures.report_lag_days)} nach Geschäftsjahresende)`)}
                </span>
              </dd>
            ) : <dd className="mt-0.5 text-muted-foreground">{t('No standardised figures yet.', 'Noch keine standardisierten Zahlen.')}</dd>}
          </div>
          <div>
            <dt className="caps text-xs text-muted-foreground">{t('Latest filing', 'Letzte Veröffentlichung')}</dt>
            {f.latest_filing ? (
              <dd className="mt-0.5">
                <Link to="/filings/$id" params={{ id: f.latest_filing.filing_id }} className="text-link hover:underline">{f.latest_filing.title}</Link>
                <span className="block text-xs text-muted-foreground">
                  {t('published', 'veröffentlicht')} {f.latest_filing.published}{f.latest_filing.source ? t(` at ${f.latest_filing.source}`, ` bei ${f.latest_filing.source}`) : ''},
                  {' '}{t('on this instance', 'auf dieser Instanz')} {f.latest_filing.ingest_lag_days ? t(`${days(t, f.latest_filing.ingest_lag_days)} later`, `${days(t, f.latest_filing.ingest_lag_days)} später`) : t('the same day', 'am selben Tag')}
                </span>
              </dd>
            ) : <dd className="mt-0.5 text-muted-foreground">{t('No filings collected yet.', 'Noch keine Veröffentlichungen erfasst.')}</dd>}
          </div>
          <div>
            <dt className="caps text-xs text-muted-foreground">{t('Share prices', 'Aktienkurse')}</dt>
            <dd className="mt-0.5">{f.prices_as_of ? <>{t('last stored close', 'letzter gespeicherter Schlusskurs')} <span className="font-mono">{f.prices_as_of}</span></> : <span className="text-muted-foreground">{t('No stored prices on this instance.', 'Auf dieser Instanz sind keine Kurse gespeichert.')}</span>}</dd>
          </div>
        </dl>
        {f.stale && <p className="mt-3 text-xs text-warning" role="note">{t('The figures are more than 18 months past their fiscal year end; a newer report may not be collected yet.', 'Das Geschäftsjahresende der Zahlen liegt mehr als 18 Monate zurück; ein neuerer Bericht ist möglicherweise noch nicht erfasst.')}</p>}
        <p className="mt-3 text-xs text-muted-foreground">{t('Checked', 'Geprüft')} {f.checked_at.slice(0, 16).replace('T', ' ')} UTC.</p>
      </PopoverContent>
    </Popover>
  )
}
