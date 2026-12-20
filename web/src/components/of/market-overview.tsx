/* Market overview per index: breadth (advancers, decliners, members above their 50- and 200-day lines, new 52-week
   highs and lows, with history), the sector heat map and the reporting dates of the week. All precomputed by
   app/market_overview.py after the prices; hidden without the optional price provider (no rows). */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { StatTile } from '#/components/of/data'
import { LineChart } from '#/components/of/line-chart'
import { PaletteStyle } from '#/components/of/multi-line-chart'
import { pct } from '#/lib/format'
import { type T, useT } from '#/lib/i18n'
import { type BreadthDay, type BreadthIndex, type Period, PERIODS, qmo, type ReportItem, type SectorReturn } from '#/lib/market-overview-api'

/** +1.2 % from a fraction, always with its sign (colour is never the only cue) */
export const signed = (x: number | null | undefined, d = 1) => (x == null ? '—' : `${x > 0 ? '+' : x < 0 ? '−' : '±'}${pct(Math.abs(x) * 100, d)}`)
const share = (x: number | null | undefined) => (x == null ? '—' : pct(x * 100, 0))

/* Diverging pair of the heat maps (same as the sensitivity heat map, validated in light and dark): the cool pole
   (categorical blue) for gains, the warm pole (chart-neg red) for losses, the card surface as the neutral midpoint.
   At most 42 % of the pole is mixed in, so text in foreground ink keeps its contrast on every cell. */
const HEAT_UP = 'var(--mc-0)'
const HEAT_DOWN = 'var(--of-chart-neg)'
const MAX_MIX = 42
/** Fixed colour range per period (a quiet day is not painted like a crash): the return that gets full colour. */
const RANGE: Record<Period, number> = { '1d': 0.03, '1w': 0.06, '1m': 0.1, ytd: 0.3, '1y': 0.3 }

export function heat(ret: number | null | undefined, period: Period): string | undefined {
  if (ret == null) return undefined
  const p = Math.round(Math.min(1, Math.abs(ret) / RANGE[period]) * MAX_MIX)
  return p === 0 ? undefined : `color-mix(in oklab, ${ret >= 0 ? HEAT_UP : HEAT_DOWN} ${p}%, var(--card))`
}

function Legend({ period }: { period: Period }) {
  const t = useT()
  const r = RANGE[period]
  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground" aria-hidden="true">
      <span className="font-mono">{signed(-r, 0)}</span>
      <span className="h-2.5 w-28 rounded-sm" style={{ background: `linear-gradient(90deg, color-mix(in oklab, ${HEAT_DOWN} ${MAX_MIX}%, var(--card)), var(--card), color-mix(in oklab, ${HEAT_UP} ${MAX_MIX}%, var(--card)))` }} />
      <span className="font-mono">{signed(r, 0)}</span>
      <span>{t('or more', 'oder mehr')}</span>
    </div>
  )
}

// ───────────────────────── breadth ─────────────────────────

/** One line for an index card on the overview: share of advancers and of members above the 200-day line. */
export function BreadthLine({ b }: { b: BreadthIndex | undefined }) {
  const t = useT()
  if (!b) return null
  return (
    <p className="text-xs text-muted-foreground" title={t(`Breadth on ${b.date}`, `Marktbreite am ${b.date}`)}>
      <span className="font-mono tabular-nums text-foreground">{share(b.advancers_share)}</span> {t('up', 'im Plus')} ·{' '}
      <span className="font-mono tabular-nums text-foreground">{share(b.above_200_share)}</span> {t('above 200-day line', 'über 200-Tage-Linie')}
    </p>
  )
}

function breadthSub(d: BreadthDay, t: T) {
  return t(`${d.advancers} up · ${d.decliners} down · ${d.unchanged} unchanged`, `${d.advancers} im Plus · ${d.decliners} im Minus · ${d.unchanged} unverändert`)
}

/** Breadth of one index: tiles for the latest day and the share above the 200-day line over a year. */
export function BreadthCard({ code }: { code: string }) {
  const t = useT()
  const q = useQuery(qmo.breadth(code))
  const [line, setLine] = useState<'200' | '50' | 'adv'>('200')
  const id = useId()
  const d = q.data?.latest
  if (!d) return null
  const pick = (x: BreadthDay) => (line === '200' ? x.above_200_share : line === '50' ? x.above_50_share : x.advancers_share)
  const points = (q.data?.history ?? []).filter((x) => pick(x) != null).map((x) => [x.date, (pick(x) as number) * 100] as [string, number])
  const lines: { k: typeof line; en: string; de: string }[] = [
    { k: '200', en: 'Above 200-day line', de: 'Über 200-Tage-Linie' }, { k: '50', en: 'Above 50-day line', de: 'Über 50-Tage-Linie' },
    { k: 'adv', en: 'Advancers', de: 'Gewinner' },
  ]
  const cur = lines.find((l) => l.k === line) ?? lines[0]
  return (
    <section aria-labelledby={id} className="mt-6">
      <h2 id={id} className="text-lg font-semibold">{t('Market breadth', 'Marktbreite')} <span className="font-mono text-sm font-normal text-muted-foreground">{d.date}</span></h2>
      <Card className="mt-3 grid grid-cols-2 gap-0 divide-x divide-y p-0 shadow-none sm:grid-cols-4 sm:divide-y-0">
        <StatTile label={t('Advancers', 'Gewinner')} value={share(d.advancers_share)} sub={breadthSub(d, t)} />
        <StatTile label={t('Above 50-day line', 'Über 50-Tage-Linie')} value={share(d.above_50_share)} sub={t(`${d.above_50} of ${d.with_50}`, `${d.above_50} von ${d.with_50}`)} />
        <StatTile label={t('Above 200-day line', 'Über 200-Tage-Linie')} value={share(d.above_200_share)} sub={t(`${d.above_200} of ${d.with_200}`, `${d.above_200} von ${d.with_200}`)} />
        <StatTile label={t('52-week highs / lows', '52-Wochen-Hochs / -Tiefs')} value={`${d.new_highs} / ${d.new_lows}`} sub={t(`of ${d.with_52w} with a year of prices`, `von ${d.with_52w} mit einem Jahr Kursen`)} />
      </Card>
      {points.length > 1 && (
        <Card className="mt-3 gap-3 p-4 shadow-none">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{t(`${cur.en}, share of members`, `${cur.de}, Anteil der Mitglieder`)}</h3>
            <div role="group" aria-label={t('Breadth measure', 'Maß der Marktbreite')} className="flex flex-wrap gap-1">
              {lines.map((l) => (
                <Button key={l.k} size="sm" variant={line === l.k ? 'default' : 'outline'} aria-pressed={line === l.k} onClick={() => setLine(l.k)}>{t(l.en, l.de)}</Button>
              ))}
            </div>
          </div>
          <LineChart title={t(`${cur.en} (${q.data?.name ?? code})`, `${cur.de} (${q.data?.name ?? code})`)} unit="%" points={points} height={180} />
        </Card>
      )}
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{q.data?.method}</p>
    </section>
  )
}

// ───────────────────────── sector heat map ─────────────────────────

const PERIOD_SHORT: Record<Period, [string, string]> = { '1d': ['1D', '1T'], '1w': ['1W', '1W'], '1m': ['1M', '1M'], ytd: ['YTD', 'lfd. J.'], '1y': ['1Y', '1J'] }

function ret(s: SectorReturn, w: 'cap' | 'equal') {
  return w === 'cap' && s.return_cap != null ? s.return_cap : s.return_equal
}

/** Sector returns of an index as a raster of tiles (largest sector first); a tile opens its members with links. */
export function SectorHeatmap({ code }: { code: string }) {
  const t = useT()
  const [period, setPeriod] = useState<Period>('1d')
  const [weight, setWeight] = useState<'cap' | 'equal'>('cap')
  const [open, setOpen] = useState<string | null>(null)
  const q = useQuery(qmo.sectors(code, period))
  const id = useId()
  const d = q.data
  if (!d?.total) return null   // no prices for this index (or no price provider on this instance)
  const sel = d.sectors.find((s) => s.code === open)
  const capMissing = weight === 'cap' && d.sectors.some((s) => s.cap_members < s.with_return)
  return (
    <section aria-labelledby={id} className="mt-6 mc-pal">
      <PaletteStyle />
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id={id} className="text-lg font-semibold">{t('Sectors', 'Sektoren')} <span className="text-sm font-normal text-muted-foreground">{d.period_label} · {d.base_date} → {d.as_of}</span></h2>
          {d.total && <p className="text-sm text-muted-foreground">{t('Whole index', 'Gesamter Index')}: <span className="font-mono text-foreground">{signed(ret(d.total, weight))}</span></p>}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <div role="group" aria-label={t('Period', 'Zeitraum')} className="flex gap-1">
            {PERIODS.map((p) => (
              <Button key={p} size="sm" variant={period === p ? 'default' : 'outline'} aria-pressed={period === p} onClick={() => setPeriod(p)}>{t(...PERIOD_SHORT[p])}</Button>
            ))}
          </div>
          <div role="group" aria-label={t('Weighting', 'Gewichtung')} className="flex gap-1">
            <Button size="sm" variant={weight === 'cap' ? 'default' : 'outline'} aria-pressed={weight === 'cap'} onClick={() => setWeight('cap')}>{t('By market cap', 'Nach Börsenwert')}</Button>
            <Button size="sm" variant={weight === 'equal' ? 'default' : 'outline'} aria-pressed={weight === 'equal'} onClick={() => setWeight('equal')}>{t('Equal', 'Gleich')}</Button>
          </div>
        </div>
      </div>
      <div className="mt-2"><Legend period={period} /></div>
      <ul className="mt-3 grid grid-cols-2 gap-0.5 sm:grid-cols-3 lg:grid-cols-4">
        {d.sectors.map((s) => {
          const r = ret(s, weight)
          return (
            <li key={s.code}>
              <button type="button" aria-expanded={open === s.code} onClick={() => setOpen(open === s.code ? null : s.code)}
                className="flex h-full min-h-20 w-full flex-col items-start justify-between rounded-sm border p-3 text-left hover:border-border-strong focus-visible:outline-2"
                style={{ background: heat(r, period) }}
                title={t(`${s.name}: ${signed(r, 2)} (${s.with_return} of ${s.members} members with a return, ${s.advancers} up, ${s.decliners} down)`,
                  `${s.name}: ${signed(r, 2)} (${s.with_return} von ${s.members} Mitgliedern mit Rendite, ${s.advancers} im Plus, ${s.decliners} im Minus)`)}>
                <span className="text-sm font-medium">{s.name}</span>
                <span className="font-mono text-lg tabular-nums">{signed(r)}</span>
                <span className="text-xs text-muted-foreground">{t(`${s.members} members · ${s.advancers}↑ ${s.decliners}↓`, `${s.members} Mitglieder · ${s.advancers}↑ ${s.decliners}↓`)}</span>
              </button>
            </li>
          )
        })}
      </ul>
      {sel && (
        <Card className="mt-3 gap-2 p-4 shadow-none">
          <h3 className="text-sm font-semibold">{t(`${sel.name}: members`, `${sel.name}: Mitglieder`)}</h3>
          <ul className="grid gap-0.5 sm:grid-cols-2 lg:grid-cols-3">
            {sel.companies.map((c) => (
              <li key={c.company_id} className="flex items-center justify-between gap-2 rounded-sm px-2 py-1 text-sm" style={{ background: heat(c.return, period) }}>
                <Link to="/companies/$slug" params={{ slug: c.slug }} preload="intent" className="truncate hover:text-link hover:underline">{c.name}</Link>
                <span className="font-mono tabular-nums">{signed(c.return)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">
        {capMissing ? t('Members without a market cap are left out of the cap-weighted figure. ', 'Mitglieder ohne Börsenwert fehlen in der kapitalgewichteten Zahl. ') : ''}{d.method}
      </p>
    </section>
  )
}

// ───────────────────────── reporting week ─────────────────────────

function ReportRow({ r }: { r: ReportItem }) {
  const t = useT()
  const mv = r.move
  return (
    <li className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2 text-sm">
      <span className="w-24 shrink-0 font-mono text-xs text-muted-foreground">{r.date}</span>
      <Link to="/companies/$slug" params={{ slug: r.slug }} preload="intent" className="font-medium hover:text-link">{r.name}</Link>
      <span className="text-muted-foreground">
        {r.status === 'reported' && r.filing_id ? (
          <Link to="/filings/$id" params={{ id: r.filing_id }} className="text-link hover:underline">{r.label}</Link>
        ) : r.label}
        {' · '}
        {r.status === 'reported' ? t('published', 'veröffentlicht') : t('expected (estimate)', 'erwartet (Schätzung)')}
      </span>
      {mv && (
        <span className="font-mono text-xs">
          {t('Results day', 'Quartalszahlen')} {signed(mv.return)}{mv.benchmark && mv.excess_return != null ? t(` (${signed(mv.excess_return)} vs ${mv.benchmark})`, ` (${signed(mv.excess_return)} ggü. ${mv.benchmark})`) : ''}
        </span>
      )}
      {r.indices.length > 0 && <span className="font-mono text-xs text-subtle" translate="no">{r.indices.join(' · ')}</span>}
    </li>
  )
}

/** "Reporting dates this week" of the members of one index (or of every index): releases and estimates. */
export function ReportsWeek({ index }: { index?: string }) {
  const t = useT()
  const q = useQuery(qmo.reports(index))
  const [all, setAll] = useState(false)
  const id = useId()
  const d = q.data
  if (!d?.items.length) return null
  const shown = all ? d.items : d.items.slice(0, 12)
  return (
    <section aria-labelledby={id} className="mt-8">
      <h2 id={id} className="text-lg font-semibold">{t('Reporting dates this week', 'Berichtstermine diese Woche')} <span className="font-mono text-sm font-normal text-muted-foreground">{d.from} – {d.to}</span></h2>
      <Card className="mt-3 gap-0 px-4 py-1 shadow-none">
        <ul className="divide-y">{shown.map((r) => <ReportRow key={`${r.company_id}-${r.status}-${r.date}`} r={r} />)}</ul>
      </Card>
      {d.items.length > 12 && (
        <button type="button" className="mt-1 inline-flex min-h-6 items-center text-xs text-link hover:underline" aria-expanded={all} onClick={() => setAll((a) => !a)}>
          {all ? t('Show fewer', 'Weniger anzeigen') : t(`Show all ${d.items.length}`, `Alle ${d.items.length} anzeigen`)}
        </button>
      )}
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{d.note}</p>
    </section>
  )
}
