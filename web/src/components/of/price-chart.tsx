/* Price chart card (company Overview): range buttons, area + line, volume bars, crosshair, data table,
   market KPI tiles. Prices come from an opt-in provider and are never redistributed. */
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useId, useMemo, useState } from 'react'

import { StaleBadge } from '#/components/of/stale-badge'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { fixed } from '#/lib/format'
import { currentLang, numLocale, scale, type T, useLang, useT } from '#/lib/i18n'
import { type BenchmarkSeries, isNoPrices, type Market, type MoveEvent, type PriceBar, qp } from '#/lib/prices-api'
import { ExplainNumber, GlossaryHint } from './explain'
import { niceTicks, useChartWidth } from './multi-line-chart'
import { eventsByBar, headlineOrNone, MovesList, moveLine } from './price-moves'

const RANGES = [
  { key: '1M', days: 31, interval: '1d' as const },
  { key: '6M', days: 183, interval: '1d' as const },
  { key: '1Y', days: 366, interval: '1d' as const },
  { key: '5Y', days: 1827, interval: '1wk' as const },
  { key: 'Max', days: 0, interval: '1wk' as const },
]

const fmt = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined ? '—' : v.toLocaleString(numLocale(), { minimumFractionDigits: digits, maximumFractionDigits: digits })

function fmtBig(v: number | null, cur?: string | null) {
  if (v === null) return '—'
  const a = Math.abs(v)
  const [d, s] = a >= 1e12 ? [1e12, scale('tn')] : a >= 1e9 ? [1e9, scale('bn')] : a >= 1e6 ? [1e6, scale('m')] : [1, '']
  const n = (v / d).toLocaleString(numLocale(), { maximumFractionDigits: 1 })
  if (currentLang() === 'de') return `${n}${s ? `\u00a0${s}` : ''}${cur ? `\u00a0${cur}` : ''}`
  return `${cur ? `${cur} ` : ''}${n}${s}`
}

function fmtMetric(m: Market['metrics'][number], cur?: string | null) {
  if (m.value === null) return '—'
  if (m.unit === 'x') return `${fixed(m.value, 1)}×`
  if (m.unit === 'ratio') return `${fixed(m.value * 100, 2)}%`
  return fmtBig(m.value, cur)
}

function isoDaysAgo(days: number) {
  const d = new Date()
  d.setUTCDate(d.getUTCDate() - days)
  return d.toISOString().slice(0, 10)
}

export function PriceCard({ companyId }: { companyId: string }) {
  const t = useT()
  const [range, setRange] = useState('1Y')
  const r = RANGES.find((x) => x.key === range) ?? RANGES[2]
  const from = r.days ? isoDaysAgo(r.days) : undefined
  // keep the previous range on screen (dimmed) while the next one loads, instead of flashing a skeleton
  const prices = useQuery({ ...qp.prices(companyId, r.interval, from, 'auto'), placeholderData: keepPreviousData })
  const market = useQuery(qp.market(companyId))
  // abnormal moves against the benchmark, with the headline that explains them (markers in the chart, list below)
  const moves = useQuery({ ...qp.moves(companyId, from), placeholderData: keepPreviousData })
  const [relative, setRelative] = useState(false)
  const headingId = useId()

  if (prices.isError && isNoPrices(prices.error)) return null // no provider data for this company: hide the card
  const p = prices.data
  const m = market.data

  return (
    <section aria-labelledby={headingId} className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id={headingId} className="flex flex-wrap items-center gap-2 text-lg font-semibold">{t('Share price', 'Aktienkurs')}<StaleBadge companyId={companyId} kind="prices" /></h2>
          {/* the price line keeps its place while the market data load, so the title row does not grow */}
          {!m && market.isPending ? <div className="flex h-5 items-center"><Skeleton className="h-3.5 w-60" /></div> : null}
          {m && (
            <p className="text-sm text-muted-foreground">
              <span className="font-mono text-foreground">{m.currency} {fmt(m.last_close)}</span>
              {m.change_pct_1d !== null && (
                <span className={`ml-2 font-mono ${m.change_pct_1d >= 0 ? 'text-success' : 'text-danger'}`}>
                  {m.change_pct_1d >= 0 ? '+' : ''}{fixed(m.change_pct_1d * 100, 2)}%
                </span>
              )}
              <span className="ml-2">{t('close', 'Schluss')} {m.last_date} · {m.symbol}</span>
            </p>
          )}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {p?.benchmark ? (
            <button type="button" aria-pressed={relative} onClick={() => setRelative((v) => !v)}
              title={t(`Relative performance: share and ${p.benchmark.name}, both 100 at the start of the range`, `Relative Wertentwicklung: Aktie und ${p.benchmark.name}, beide 100 zu Beginn des Zeitraums`)}
              className={`inline-flex h-8 items-center rounded-md border px-2.5 text-sm transition-colors ${relative ? 'bg-accent text-accent-foreground' : 'hover:bg-muted'}`}>
              {t(`vs ${p.benchmark.name}`, `ggü. ${p.benchmark.name}`)}
            </button>
          ) : null}
          <ToggleGroup type="single" variant="outline" size="sm" value={range} onValueChange={(v) => v && setRange(v)} aria-label={t('Chart range', 'Zeitraum')}>
            {RANGES.map((x) => <ToggleGroupItem key={x.key} value={x.key} aria-label={`${t('Range', 'Zeitraum')} ${rangeLabel(x.key, t)}`}>{rangeLabel(x.key, t)}</ToggleGroupItem>)}
          </ToggleGroup>
        </div>
      </div>

      <Card className="gap-0 p-4 shadow-none">
        {prices.isPending ? (
          <div role="status" aria-label={t('Loading prices', 'Kurse werden geladen')}><Skeleton className="h-[17rem] w-full" /></div>
        ) : prices.isError ? (
          <p className="text-sm text-danger">{t('Prices could not be loaded.', 'Kurse konnten nicht geladen werden.')}</p>
        ) : p && p.bars.length > 1 ? (
          <div className={`transition-opacity ${prices.isPlaceholderData ? 'opacity-60' : ''}`} aria-busy={prices.isFetching}>
            <PriceChart bars={p.bars} currency={p.currency} benchmark={p.benchmark} relative={relative && !!p.benchmark} events={moves.data?.events} />
            {moves.data ? <MovesList events={moves.data.events} method={moves.data.method} /> : null}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{t('No prices in this range.', 'Keine Kurse in diesem Zeitraum.')}</p>
        )}
        {!m && market.isPending ? (
          // the 52-week range and the six multiples, in the grid the loaded tiles use
          <div className="mt-4 grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-x-3 gap-y-4 border-t pt-4" aria-hidden="true">
            {['r', 'a', 'b', 'c', 'd', 'e', 'f'].map((k) => (
              <div key={k} className="flex h-[58px] flex-col gap-1.5"><Skeleton className="h-3 w-20" /><Skeleton className="h-4 w-24" /><Skeleton className="h-3 w-16" /></div>
            ))}
          </div>
        ) : null}
        {m && (
          <dl className="mt-4 grid grid-cols-[repeat(auto-fill,minmax(9rem,1fr))] gap-x-3 gap-y-4 border-t pt-4" aria-label={t('Price and multiples', 'Kurs und Multiplikatoren')}>
            <Tile label={t('52-week range', '52-Wochen-Spanne')} value={`${fmt(m.low_52w)} – ${fmt(m.high_52w)}`} hint={t('lowest and highest close', 'niedrigster und höchster Schlusskurs')} />
            {m.metrics.map((x) => (
              <div key={x.code} className="min-w-0">
                <dt className="caps flex items-start gap-0.5"><span className="min-w-0 break-words">{x.label}</span><GlossaryHint code={x.code} /></dt>
                <dd className="mt-1 truncate font-mono text-sm">
                  {x.value == null ? fmtMetric(x, m.fundamentals_currency ?? m.currency) : (
                    <ExplainNumber code={x.code} label={x.label} display={fmtMetric(x, m.fundamentals_currency ?? m.currency)} formula={x.formula}
                      inputs={[{ code: 'close', label: `${t('Close', 'Schlusskurs')} ${m.last_date ?? ''}`.trim(), value: m.last_close }]}
                      note={t(
                        `Fundamentals: ${x.basis === 'ttm' ? `last four quarters, to ${x.basis_end}` : `fiscal year ${m.fundamentals_year ?? '?'}${x.basis_end ? `, to ${x.basis_end}` : ''}`}, standardised figures (see the Financials tab for each input's filing). Prices: ${m.attribution ?? 'opt-in provider'}, not exported.`,
                        `Fundamentaldaten: ${x.basis === 'ttm' ? `letzte vier Quartale, bis ${x.basis_end}` : `Geschäftsjahr ${m.fundamentals_year ?? '?'}${x.basis_end ? `, bis ${x.basis_end}` : ''}`}, standardisierte Werte (der Bericht jedes Eingangswerts steht im Reiter Finanzen). Kurse: ${m.attribution ?? 'optionaler Anbieter'}, nicht exportiert.`,
                      )} />
                  )}
                </dd>
                {x.value != null && (x.code === 'pe' || x.code === 'ev_ebitda') && x.basis_end && (
                  <dd className="mt-0.5 text-xs text-muted-foreground">{x.basis === 'ttm' ? t('last 4 quarters', 'letzte 4 Quartale') : t('fiscal year', 'Geschäftsjahr')} {t('to', 'bis')} {x.basis_end}</dd>
                )}
              </div>
            ))}
          </dl>
        )}
        <p className="mt-3 text-xs text-muted-foreground">
          {p?.attribution ?? m?.attribution}
          {m?.fundamentals_year ? m.metrics.some((x) => x.basis === 'ttm') ? t(` · P/E and EV/EBITDA use the last four quarters where shown, the rest FY${m.fundamentals_year} figures from the filings`, ` · KGV und EV/EBITDA beruhen, wo angegeben, auf den letzten vier Quartalen, die übrigen auf Werten des GJ ${m.fundamentals_year} aus den Berichten`) : t(` · multiples use FY${m.fundamentals_year} fundamentals from the filings`, ` · Multiplikatoren beruhen auf Fundamentaldaten des GJ ${m.fundamentals_year} aus den Berichten`) : ''}
          {m?.notes?.slice(1).map((n) => <span key={n} className="block">{n}</span>)}
        </p>
      </Card>
    </section>
  )
}

/** 1Y, 5Y are 1J, 5J in German; the key stays the value. */
const rangeLabel = (key: string, t: T) => (key === 'Max' ? t('Max', 'Max.') : key.replace('Y', t('Y', 'J')))

function Tile({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="min-w-0">
      <dt className="caps break-words">{label}</dt>
      <dd className="mt-1 truncate font-mono text-sm">{value}</dd>
      <dd className="mt-0.5 text-xs text-muted-foreground">{hint}</dd>
    </div>
  )
}

const H = 240
const VOL_H = 44
const PAD = { l: 8, r: 60, t: 10, b: 22 }

/* Hand-built SVG at the container's real width: area + line for close, volume bars below, crosshair for pointer,
   touch and keyboard (only keyboard moves are announced), data table toggle. The line is neutral chart-1 whatever the
   direction; only the change figure in the header carries gain/loss colour. */
export function PriceChart({ bars, currency, benchmark, relative = false, events }: {
  bars: PriceBar[]; currency: string | null; benchmark?: BenchmarkSeries | null; relative?: boolean; events?: MoveEvent[]
}) {
  const t = useT()
  const [lang] = useLang()
  const [hover, setHover] = useState<number | null>(null)
  const [viaKey, setViaKey] = useState(false)
  const [showData, setShowData] = useState(false)
  const [wrap, W] = useChartWidth<HTMLDivElement>(720)
  const capId = useId()

  const geo = useMemo(() => {
    // relative mode: the share and its benchmark both start at 100 (the first bar), so the lines compare performance
    const closes = relative ? bars.map((b) => (b.close / bars[0].close) * 100) : bars.map((b) => b.close)
    const bmap = new Map((benchmark?.points ?? []).map((p) => [p.date, p.value]))
    const bench = relative ? bars.map((b) => bmap.get(b.date)) : []
    const both = [...closes, ...bench.filter((v): v is number => v !== undefined)]
    const min = Math.min(...both)
    const max = Math.max(...both)
    const span = max - min || Math.abs(max) * 0.1 || 1
    const ticks = niceTicks(min - span * 0.05, max + span * 0.05, 4)
    const lo = Math.min(min - span * 0.05, ticks[0])
    const hi = Math.max(max + span * 0.05, ticks[ticks.length - 1])
    const maxVol = Math.max(1, ...bars.map((b) => b.volume ?? 0))
    const plotH = H - PAD.t - PAD.b - VOL_H
    const x = (i: number) => PAD.l + (i / (bars.length - 1)) * (W - PAD.l - PAD.r)
    const y = (v: number) => PAD.t + (1 - (v - lo) / (hi - lo)) * plotH
    const line = closes.map((c, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(c).toFixed(1)}`).join('')
    let benchLine = ''
    bench.forEach((v, i) => {
      if (v === undefined) return
      benchLine += `${benchLine && bench[i - 1] !== undefined ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`
    })
    const area = `${line}L${x(bars.length - 1).toFixed(1)},${(PAD.t + plotH).toFixed(1)}L${x(0).toFixed(1)},${(PAD.t + plotH).toFixed(1)}Z`
    // x labels at calendar boundaries found in the data: years, or months when the range spans under two years;
    // thinned so labels keep at least 64px between them
    const spanYears = new Set(bars.map((b) => b.date.slice(0, 4))).size
    const key = (d: string) => d.slice(0, spanYears > 2 ? 4 : 7)
    const label = (d: string) => (spanYears > 2 ? d.slice(0, 4) : new Date(`${d.slice(0, 7)}-01T00:00:00Z`).toLocaleString(lang, { month: 'short', year: '2-digit', timeZone: 'UTC' }))
    const xt: { i: number; label: string }[] = []
    bars.forEach((b, i) => {
      if (i === 0 || key(b.date) === key(bars[i - 1].date)) return
      if (xt.length && x(i) - x(xt[xt.length - 1].i) < 64) return
      if (W - PAD.r - x(i) < 20) return
      xt.push({ i, label: label(b.date) })
    })
    return { x, y, line, area, benchLine, closes, bench, ticks: ticks.filter((t) => t >= lo && t <= hi), xt, maxVol, plotH }
  }, [bars, W, lang, relative, benchmark])
  const marks = useMemo(() => eventsByBar(bars, events), [bars, events])
  const hevents = hover !== null ? (marks.get(hover) ?? []) : []

  const hb = hover !== null ? bars[hover] : null
  const color = 'var(--color-chart-1)'
  const step = (d: number) => setHover((h) => Math.min(bars.length - 1, Math.max(0, (h ?? bars.length - 1) + d)))
  const move = (clientX: number, el: SVGSVGElement) => {
    setViaKey(false)
    const px = clientX - el.getBoundingClientRect().left
    const i = Math.round(((px - PAD.l) / (W - PAD.l - PAD.r)) * (bars.length - 1))
    setHover(Math.min(bars.length - 1, Math.max(0, i)))
  }
  const readout = hb ? `${hb.date} · ${t('close', 'Schluss')} ${currency ?? ''} ${fmt(hb.close)}${hb.volume ? ` · ${t('vol', 'Vol.')} ${hb.volume.toLocaleString(numLocale())}` : ''}${hevents.map((e) => ` · ${moveLine(e, t)}: ${headlineOrNone(e, t) || e.label}`).join('')}` : ''
  const hx = hover !== null ? geo.x(hover) : 0

  return (
    <figure className="m-0">
      <figcaption id={capId} className="sr-only">
        {relative
          ? t(`Share and ${benchmark?.name ?? 'benchmark'} rebased to 100 on ${bars[0].date}, to ${bars.at(-1)?.date}. Use the arrow keys to move the crosshair.`, `Aktie und ${benchmark?.name ?? 'Vergleichsindex'} auf 100 am ${bars[0].date} normiert, bis ${bars.at(-1)?.date}. Mit den Pfeiltasten das Fadenkreuz bewegen.`)
          : t(`Closing price ${bars[0].date} to ${bars.at(-1)?.date}, ${currency}. Use the arrow keys to move the crosshair.`, `Schlusskurs ${bars[0].date} bis ${bars.at(-1)?.date}, ${currency}. Mit den Pfeiltasten das Fadenkreuz bewegen.`)}
        {marks.size ? t(' Marked days: abnormal moves against the benchmark, listed below the chart.', ' Markierte Tage: auffällige Bewegungen gegenüber dem Vergleichsindex, unter dem Diagramm aufgeführt.') : ''}
      </figcaption>
      <div ref={wrap} className="relative">
        <svg
          width={W}
          height={H}
          viewBox={`0 0 ${W} ${H}`}
          className="block touch-pan-y select-none rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          role="img"
          aria-labelledby={capId}
          tabIndex={0}
          onPointerMove={(e) => move(e.clientX, e.currentTarget)}
          onPointerDown={(e) => move(e.clientX, e.currentTarget)}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setHover(null) }}
          onBlur={() => setHover(null)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowLeft') { e.preventDefault(); setViaKey(true); step(-1) }
            if (e.key === 'ArrowRight') { e.preventDefault(); setViaKey(true); step(1) }
            if (e.key === 'Escape') setHover(null)
          }}
        >
          <g aria-hidden="true">
            {geo.ticks.map((t) => (
              <g key={t}>
                <line x1={PAD.l} x2={W - PAD.r} y1={geo.y(t)} y2={geo.y(t)} className="stroke-border" strokeWidth={1} shapeRendering="crispEdges" />
                <text x={W - PAD.r + 6} y={geo.y(t) + 4} className="fill-muted-foreground font-mono text-[11px]">{t.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}</text>
              </g>
            ))}
            <path d={geo.area} fill={color} opacity="0.07" />
            {relative && geo.benchLine ? <path d={geo.benchLine} fill="none" stroke="var(--color-muted-foreground)" strokeWidth="1.5" strokeDasharray="4 3" strokeLinejoin="round" /> : null}
            <path d={geo.line} fill="none" stroke={color} strokeWidth="1.75" strokeLinejoin="round" />
            {[...marks.entries()].map(([i, evs]) => {
              const kinds = evs.map((e) => e.kind)
              if (kinds.includes('earnings_move')) {
                // reporting day: a diamond in foreground ink, so it reads apart from the news markers without colour
                const cx = geo.x(i)
                const cy = geo.y(geo.closes[i])
                return <path key={`m${i}`} d={`M${cx} ${cy - 5}L${cx + 5} ${cy}L${cx} ${cy + 5}L${cx - 5} ${cy}Z`} fill="var(--color-foreground)" stroke="var(--color-background)" strokeWidth="1.5" />
              }
              if (!kinds.includes('explained') && !kinds.includes('silent_divergence')) return null
              const silent = !kinds.includes('explained')
              return <circle key={`m${i}`} cx={geo.x(i)} cy={geo.y(geo.closes[i])} r="3.5" strokeWidth="2"
                fill={silent ? 'var(--color-background)' : color} stroke={silent ? 'var(--color-warning)' : 'var(--color-background)'} />
            })}
            {bars.map((b, i) => {
              const h = ((b.volume ?? 0) / geo.maxVol) * (VOL_H - 6)
              const w = Math.max(1, (W - PAD.l - PAD.r) / bars.length - 0.5)
              return <rect key={b.date} x={geo.x(i) - w / 2} y={H - PAD.b - h} width={w} height={h} fill="var(--color-chart-2)" opacity={hover === i ? 0.9 : 0.45} />
            })}
            {geo.xt.map(({ i, label }) => (
              <text key={i} x={geo.x(i)} y={H - 6} textAnchor="middle" className="fill-muted-foreground font-mono text-[11px]">{label}</text>
            ))}
            {hb && hover !== null && (
              <g pointerEvents="none">
                <line x1={hx} x2={hx} y1={PAD.t} y2={H - PAD.b} className="stroke-border-strong" />
                <circle cx={hx} cy={geo.y(geo.closes[hover])} r="4" fill={color} className="stroke-background" strokeWidth="2" />
              </g>
            )}
          </g>
        </svg>
        {hb && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-1 z-10 whitespace-nowrap rounded-md border bg-popover px-2 py-1 font-mono text-xs shadow-pop"
            style={hx > W * 0.6 ? { right: W - hx + 8 } : { left: hx + 8 }}
          >
            <span className="text-muted-foreground">{hb.date}</span> · {currency} {fmt(hb.close)}
            {relative && hover !== null ? (
              <span className="block text-muted-foreground">
                {t('share', 'Aktie')} {fmt(geo.closes[hover], 1)}{geo.bench[hover] !== undefined ? ` · ${benchmark?.name} ${fmt(geo.bench[hover], 1)}` : ''} {t('(start = 100)', '(Start = 100)')}
              </span>
            ) : null}
            {hb.volume ? <span className="block text-muted-foreground">{t('vol', 'Vol.')} {hb.volume.toLocaleString(numLocale())}</span> : null}
            {hevents.map((e) => (
              <span key={e.kind} className="block max-w-[22rem] truncate whitespace-nowrap font-sans">
                <span className={e.kind === 'silent_divergence' ? 'text-warning' : ''}>{moveLine(e, t)}</span>
                <span className="block truncate text-muted-foreground">{headlineOrNone(e, t) || e.label}</span>
              </span>
            ))}
          </div>
        )}
        <p className="sr-only" aria-live="polite" aria-atomic="true">{viaKey ? readout : ''}</p>
      </div>
      <button type="button" className="mt-2 inline-flex min-h-6 items-center text-xs text-link hover:underline" aria-expanded={showData} onClick={() => setShowData((s) => !s)}>
        {showData ? t('Hide data', 'Daten ausblenden') : t('Show data', 'Daten anzeigen')}
      </button>
      {showData && (
        <div className="mt-2 max-h-64 overflow-auto overscroll-contain rounded-md border" tabIndex={0} role="region" aria-label={t('Price data, scrolls', 'Kursdaten, scrollbar')}>
          <table className="w-full text-sm">
            <caption className="sr-only">{t('Daily or weekly closing prices', 'Tägliche oder wöchentliche Schlusskurse')}</caption>
            <thead className="sticky top-0 bg-muted"><tr><th scope="col" className="px-3 py-1.5 text-left">{t('Date', 'Datum')}</th><th scope="col" className="px-3 py-1.5 text-right">{t('Close', 'Schluss')}</th><th scope="col" className="px-3 py-1.5 text-right">{t('Volume', 'Volumen')}</th></tr></thead>
            <tbody>
              {[...bars].reverse().map((b) => (
                <tr key={b.date} className="border-t [content-visibility:auto] [contain-intrinsic-size:auto_29px]"><td className="px-3 py-1 font-mono">{b.date}</td><td className="px-3 py-1 text-right font-mono">{fmt(b.close)}</td><td className="px-3 py-1 text-right font-mono">{b.volume?.toLocaleString(numLocale()) ?? '—'}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  )
}
