/* News and price moves: the list under the price chart and the market panel "Notable moves today". A move is abnormal
   against the company's benchmark index and its own volatility (app/price_moves.py); headlines link to the outlet. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId, useState } from 'react'

import { Card } from '#/components/ui/card'
import { pct } from '#/lib/format'
import { type T, useT } from '#/lib/i18n'
import { type MoveEvent, type PriceBar, qp } from '#/lib/prices-api'

/** +6.0 % from a fraction */
export const signedFrac = (x: number | null | undefined, d = 1) => (x == null ? '—' : `${x > 0 ? '+' : ''}${pct(x * 100, d)}`)

/** Events per bar index: a daily bar takes its own day, a weekly bar the days of its week (bars are in date order). */
export function eventsByBar(bars: PriceBar[], events: MoveEvent[] | undefined): Map<number, MoveEvent[]> {
  const out = new Map<number, MoveEvent[]>()
  if (!events?.length || !bars.length) return out
  for (const e of events) {
    let lo = 0
    let hi = bars.length
    while (lo < hi) {
      const mid = (lo + hi) >> 1
      if (bars[mid].date < e.date) lo = mid + 1
      else hi = mid
    }
    if (lo >= bars.length) continue
    const gap = (Date.parse(bars[lo].date) - Date.parse(e.date)) / 86_400_000
    if (gap > 6) continue
    out.set(lo, [...(out.get(lo) ?? []), e])
  }
  return out
}

export function moveLine(e: MoveEvent, t: T): string {
  if (e.kind === 'news_without_move') return t(`Headline, no abnormal move (${signedFrac(e.return)})`, `Meldung ohne auffällige Bewegung (${signedFrac(e.return)})`)
  const vs = e.benchmark && e.benchmark_return != null ? t(` · ${signedFrac(e.excess_return)} vs ${e.benchmark}`, ` · ${signedFrac(e.excess_return)} ggü. ${e.benchmark}`) : ''
  const lead = e.kind === 'earnings_move' ? t('Results day', 'Quartalszahlen') : t('Move', 'Bewegung')
  return `${lead} ${signedFrac(e.return)}${vs}`
}

export function headlineOrNone(e: MoveEvent, t: T): string {
  if (e.news) return e.news.title
  if (e.kind === 'earnings_move') return e.earnings?.title || e.earnings?.label || e.label
  return e.kind === 'silent_divergence' ? t('No news found', 'Keine Nachricht gefunden') : ''
}

function Later({ e }: { e: MoveEvent }) {
  const t = useT()
  if (e.kind !== 'silent_divergence' || !e.later_news) return null
  const lag = e.later_lag_days ?? 0
  return (
    <span className="block text-xs text-muted-foreground">
      {lag === 0 ? t('Headline of the day found later: ', 'Meldung des Tages später gefunden: ') : t(`Headline ${lag} trading day(s) later: `, `Meldung ${lag} Handelstag(e) später: `)}
      <a href={e.later_news.url} target="_blank" rel="noopener noreferrer" className="text-link hover:underline">{e.later_news.title}</a>
    </span>
  )
}

function Row({ e, showCompany }: { e: MoveEvent; showCompany?: boolean }) {
  const t = useT()
  const up = (e.excess_return ?? e.return ?? 0) >= 0
  return (
    <li className="flex gap-3 py-2">
      <span aria-hidden="true" className={`mt-1.5 size-2.5 shrink-0 ${e.kind === 'earnings_move' ? 'rotate-45 rounded-[1px] bg-foreground' : e.kind === 'explained' ? 'rounded-full bg-chart-1' : e.kind === 'silent_divergence' ? 'rounded-full border-2 border-warning' : 'rounded-full bg-muted-foreground/40'}`} />
      <div className="min-w-0 text-sm">
        <p>
          <span className="font-mono text-xs text-muted-foreground">{e.date}</span>
          {showCompany && e.company_slug ? (
            <>
              {' · '}
              <Link to="/companies/$slug" params={{ slug: e.company_slug }} preload="intent" className="font-medium hover:text-link">{e.company_name}</Link>
            </>
          ) : null}
          {' · '}
          <span className={`font-mono ${up ? 'text-success' : 'text-danger'}`}>{moveLine(e, t)}</span>
        </p>
        {e.news ? (
          <a href={e.news.url} target="_blank" rel="noopener noreferrer" className="block truncate text-link hover:underline" title={e.news.title}>
            {e.news.title} <span className="text-xs text-muted-foreground">({e.news.source_name})</span>
          </a>
        ) : e.kind === 'earnings_move' && e.earnings ? (
          <span className="block text-muted-foreground">
            {e.earnings.filing_id ? (
              <Link to="/filings/$id" params={{ id: e.earnings.filing_id }} className="text-link hover:underline">{e.earnings.label ?? e.label}</Link>
            ) : (e.earnings.label ?? e.label)}
            {' · '}{e.earnings.date}
          </span>
        ) : (
          <span className="block text-muted-foreground">{e.label}</span>
        )}
        <Later e={e} />
      </div>
    </li>
  )
}

/** The abnormal moves in the chart's range, newest first; the chart marks the same days. */
export function MovesList({ events, method }: { events: MoveEvent[]; method?: string }) {
  const t = useT()
  const [all, setAll] = useState(false)
  const id = useId()
  const moves = events.filter((e) => e.kind !== 'news_without_move')
  if (!moves.length) return null
  const shown = all ? moves : moves.slice(0, 5)
  return (
    <section aria-labelledby={id} className="mt-4 border-t pt-3">
      <h3 id={id} className="caps">{t('Abnormal moves in this range', 'Auffällige Bewegungen in diesem Zeitraum')}</h3>
      <ul className="divide-y">{shown.map((e) => <Row key={`${e.date}-${e.kind}`} e={e} />)}</ul>
      {moves.length > 5 && (
        <button type="button" className="mt-1 inline-flex min-h-6 items-center text-xs text-link hover:underline" aria-expanded={all} onClick={() => setAll((a) => !a)}>
          {all ? t('Show fewer', 'Weniger anzeigen') : t(`Show all ${moves.length}`, `Alle ${moves.length} anzeigen`)}
        </button>
      )}
      {method && <p className="mt-1 text-xs text-muted-foreground">{method}</p>}
    </section>
  )
}

/** "Notable moves today": the latest day with abnormal moves across companies (hidden when there are none). */
export function MarketMovesPanel({ index }: { index?: string }) {
  const t = useT()
  const q = useQuery(qp.marketMoves(index))
  const id = useId()
  const d = q.data
  if (!d?.date || !d.events.length) return null
  const today = new Date().toISOString().slice(0, 10)
  return (
    <section aria-labelledby={id} className="mt-8">
      <h2 id={id} className="text-lg font-semibold">
        {d.date === today ? t('Notable moves today', 'Auffällige Bewegungen heute') : t(`Notable moves on ${d.date}`, `Auffällige Bewegungen am ${d.date}`)}
      </h2>
      <Card className="mt-3 gap-0 px-4 py-1 shadow-none">
        <ul className="divide-y">{d.events.map((e) => <Row key={`${e.company_id}-${e.kind}`} e={e} showCompany />)}</ul>
      </Card>
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{d.method}</p>
    </section>
  )
}
