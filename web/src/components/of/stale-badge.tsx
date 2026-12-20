/* "As of <date>, out of date" next to the share price chart and the news list, shown only when that data is stale
 * (prices: trading days of the company's exchange; news: the company's reading rotation). Data: the company freshness
 * (app/routers/trust.py + app/freshness.py), the same query as the freshness badge in the header (one request). */
import { useQuery } from '@tanstack/react-query'
import { Clock } from 'lucide-react'

import { qt } from '#/lib/trust-api'
import { numLocale, useT } from '#/lib/i18n'

const day = (iso: string) => new Date(iso.length === 10 ? `${iso}T12:00:00Z` : iso).toLocaleDateString(numLocale(), { dateStyle: 'medium' })

export function StaleBadge({ companyId, kind }: { companyId: string; kind: 'prices' | 'news' }) {
  const t = useT()
  const q = useQuery(qt.freshness(companyId))
  const f = q.data
  if (!f) return null
  if (kind === 'prices') {
    const p = f.prices_freshness
    if (!p || !p.stale) return null
    return (
      <Pill label={t(`As of ${day(p.as_of)}, out of date`, `Stand: ${day(p.as_of)}, veraltet`)}
        title={t(`Newest stored close ${p.as_of}, ${p.trading_days_behind} trading days behind (expected ${p.expected}). The price job may have stopped.`,
          `Jüngster gespeicherter Schlusskurs ${p.as_of}, ${p.trading_days_behind} Handelstage zurück (erwartet ${p.expected}). Der Kursabruf ist möglicherweise ausgefallen.`)} />
    )
  }
  const n = f.news_freshness
  if (!n || !n.stale || !n.last_run_at) return null
  return (
    <Pill label={t(`As of ${day(n.last_run_at)}, out of date`, `Stand: ${day(n.last_run_at)}, veraltet`)}
      title={t(`The news of this company were last read on ${day(n.last_run_at)}; they are read every ${n.expected_hours ?? 24} hours.`,
        `Die Nachrichten dieses Unternehmens wurden zuletzt am ${day(n.last_run_at)} gelesen; sie werden alle ${n.expected_hours ?? 24} Stunden gelesen.`)} />
  )
}

function Pill({ label, title }: { label: string; title: string }) {
  return (
    <span role="note" title={title} data-testid="stale-badge"
      className="inline-flex h-6 w-fit items-center gap-1 rounded-full border border-warning px-2 font-mono text-xs font-normal text-warning">
      <Clock className="size-3" aria-hidden="true" />{label}
      <span className="sr-only">. {title}</span>
    </span>
  )
}
