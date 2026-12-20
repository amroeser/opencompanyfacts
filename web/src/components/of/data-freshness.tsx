/* Data > Data status: how fresh each kind of data is (fetch age and content age against what is expected) and how
 * the news channels are doing. Data: GET /v1/health/data (app/routers/health_data.py, app/freshness.py, app/news_health.py). */
import { useQuery } from '@tanstack/react-query'

import { Skeleton } from '#/components/ui/skeleton'
import { type DataHealth, type DataHealthStatus, qt } from '#/lib/trust-api'
import { numLocale, type T, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'

const tone: Record<DataHealthStatus, string> = {
  OK: 'text-success', AGING: 'text-muted-foreground', FUTURE_DATED: 'text-warning', STALE: 'text-warning', CRITICAL: 'text-danger', EMPTY: 'text-warning',
  NOT_YET_RUN: 'text-muted-foreground', DISABLED: 'text-muted-foreground',
}
const hours = (h: number | null, t: T) =>
  h == null ? '—' : h < 48 ? t(`${Math.round(h)} h ago`, `vor ${Math.round(h)} h`) : t(`${Math.round(h / 24)} days ago`, `vor ${Math.round(h / 24)} Tagen`)
const feedText = (t: T): Record<string, string> => ({
  OK: 'OK', STALE: t('newest item older than 30 days', 'neuester Eintrag älter als 30 Tage'), EMPTY: t('never had items', 'noch nie Einträge'),
  SILENT_ZERO: t('answers, but stays empty', 'antwortet, bleibt aber leer'), FAILING: t('no answer', 'keine Antwort'), DEAD: t('dead', 'tot'),
})
const reasonText = (t: T): Record<string, string> => ({
  no_answer: t('no usable answer', 'keine verwertbare Antwort'), challenge_page: t('bot check or access-denied page', 'Bot-Prüfung oder Zugriffssperre'),
  html_instead_of_feed: t('web page instead of the feed', 'Webseite statt Feed'), no_entries: t('feed without entries', 'Feed ohne Einträge'),
  no_items: t('no items', 'keine Einträge'),
})

function contentAge(c: DataHealth['datasets'][number]['content'], t: T) {
  const future = c.future ? t(` · ${c.future} dated in the future`, ` · ${c.future} mit Datum in der Zukunft`) : ''
  if (c.newest == null) return future ? future.slice(3) : '—'
  if (c.unit === 'trading_days') return t(`${c.newest} (${c.age} trading days)`, `${c.newest} (${c.age} Handelstage)`) + future
  return `${c.newest.slice(0, 10)} (${t(`${c.age} days`, `${c.age} Tage`)})${future}`
}

export function DataFreshness() {
  const t = useT()
  const q = useQuery(qt.dataHealth())
  if (q.isPending) return <div role="status" aria-label={t('Loading data freshness', 'Aktualität der Daten wird geladen')}><Skeleton className="h-40" /></div>
  if (q.isError || !q.data) return null
  const d = q.data
  const feeds = d.news_feeds
  const fx = feedText(t)
  const rx = reasonText(t)
  const head = [t('Data', 'Daten'), t('Status', 'Status'), t('Last run', 'Letzter Lauf'), t('Newest data', 'Jüngste Daten')]
  return (
    <section aria-labelledby="ds-fresh" className="space-y-3">
      <h2 id="ds-fresh" className="text-lg font-semibold">{t('Data freshness', 'Aktualität der Daten')}</h2>
      <p className="max-w-[65ch] text-sm text-muted-foreground">
        {t('When each job last ran and how old its newest data point is, each against what is expected. Share prices count in trading days. Checked ',
          'Wann jeder Auftrag zuletzt lief und wie alt sein jüngster Datenpunkt ist, jeweils gemessen an der Erwartung. Kurse zählen in Handelstagen. Geprüft ')}
        {new Date(d.checked_at).toLocaleString(numLocale(), { dateStyle: 'medium', timeStyle: 'short' })}.
      </p>
      <div className="overflow-x-auto" tabIndex={0} role="group" aria-label={t('Data freshness', 'Aktualität der Daten')}>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left">{head.map((h) => <th key={h} scope="col" className="py-2 pr-4 font-medium">{h}</th>)}</tr>
          </thead>
          <tbody>
            {d.datasets.map((x) => (
              <tr key={x.key} className="border-b align-top">
                <td className="py-2 pr-4">{x.label}{x.note ? <span className="block text-xs text-muted-foreground">{x.note}</span> : null}</td>
                <td className={cn('py-2 pr-4 font-mono text-xs', tone[x.status])}>{x.status}<span className="block font-sans text-muted-foreground">{x.status_text}</span></td>
                <td className="py-2 pr-4">{hours(x.fetch.age_hours, t)}</td>
                <td className="py-2 pr-4">{contentAge(x.content, t)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {feeds.available && (
        <div className="space-y-2 pt-4">
          <h3 className="font-medium">{t('News channels', 'Nachrichtenkanäle')}</h3>
          <p className="text-sm text-muted-foreground">
            {Object.entries(feeds.counts).filter(([, n]) => n > 0).map(([k, n]) => `${k} ${n.toLocaleString(numLocale())}`).join(' · ') || t('No channel read yet.', 'Noch kein Kanal gelesen.')}
          </p>
          {feeds.problems.length > 0 && (
            <ul className="space-y-1 text-sm">
              {feeds.problems.slice(0, 20).map((p) => (
                <li key={p.slug + p.channel} className="break-words">
                  <span className="font-medium">{p.name}</span>: <span className="font-mono text-xs">{p.channel}</span>{' '}
                  <span className="text-warning">{fx[p.status] ?? p.status}{p.reason ? ` (${rx[p.reason] ?? p.reason})` : ''}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  )
}
