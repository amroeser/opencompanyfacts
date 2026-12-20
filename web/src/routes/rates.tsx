import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { Landmark } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { MultiLineChart, niceTicks, PaletteStyle, seriesColor, useChartWidth } from '#/components/of/multi-line-chart'
import { Page } from '#/components/of/shell'
import { fixed } from '#/lib/format'
import { tr, useT, numLocale } from '#/lib/i18n'
import { type CurveDetail, type CurveList, fmtTenor, qRates } from '#/lib/rates-api'

export const Route = createFileRoute('/rates')({
  head: () => ({ meta: [{ title: tr('Rates & FX · Open Company Facts', 'Zinsen und Devisen · Open Company Facts') }, { name: 'description', content: tr('ECB euro reference rates, cross rates and government yield curves from the ECB, the Bundesbank and the US Treasury.', 'Euro-Referenzkurse der EZB, Kreuzkurse und Zinsstrukturkurven für Staatsanleihen von EZB, Bundesbank und US-Treasury.') }] }),
  component: RatesPage,
})

const MAJORS = ['USD', 'GBP', 'JPY', 'CHF', 'CNY', 'SEK', 'NOK', 'DKK', 'PLN', 'CZK', 'HUF', 'CAD', 'AUD', 'HKD', 'SGD', 'KRW', 'INR', 'BRL', 'MXN', 'ZAR', 'TRY']
const yearsAgo = (n: number) => `${new Date().getFullYear() - n}-01-01`

function RatesPage() {
  const t = useT()
  const curves = useQuery(qRates.curves())
  return (
    <Page>
      <header>
        <p className="caps">{t('Official reference rates', 'Amtliche Referenzkurse')}</p>
        <h1 className="mt-1 font-display text-headline font-semibold">{t('Rates & FX', 'Zinsen und Devisen')}</h1>
        <p className="mt-2 max-w-[70ch] text-muted-foreground">
          {t('Euro foreign exchange reference rates of the European Central Bank and government yield curves from the ECB, the Deutsche Bundesbank and the US Treasury, loaded every evening. Reference rates are fixed once a day for information; they are not trading quotes.',
            'Euro-Referenzkurse der Europäischen Zentralbank und Zinsstrukturkurven für Staatsanleihen von EZB, Deutscher Bundesbank und US-Treasury, jeden Abend geladen. Referenzkurse werden einmal täglich zur Information festgestellt; sie sind keine Handelskurse.')}
        </p>
      </header>
      <FxSection />
      <section aria-labelledby="h-curves" className="mt-12 space-y-4">
        <h2 id="h-curves" className="text-lg font-semibold">{t('Government yield curves', 'Zinsstrukturkurven für Staatsanleihen')}</h2>
        {curves.isPending && <Skeleton className="h-72" />}
        {curves.data && curves.data.filter((c) => c.latest).length === 0 && (
          <Card className="p-0 shadow-none"><EmptyState icon={<Landmark className="size-5" aria-hidden="true" />} title={t('No curves loaded yet', 'Noch keine Zinskurven geladen')} body={t('The rates job runs every evening at 23:20 UTC.', 'Der Zinsjob läuft jeden Abend um 23:20 UTC.')} /></Card>
        )}
        <div className="grid gap-4 lg:grid-cols-2">
          {curves.data?.filter((c) => c.latest).map((c) => <CurveCard key={c.id} curve={c} />)}
        </div>
      </section>
    </Page>
  )
}

function FxSection() {
  const t = useT()
  const [base, setBase] = useState('EUR')
  const [pair, setPair] = useState('USD')
  const [amount, setAmount] = useState('100')
  const latest = useQuery(qRates.fxLatest(base))
  const hist = useQuery({ ...qRates.fx(pair, base, yearsAgo(5)), placeholderData: keepPreviousData })
  const rates = latest.data?.rates ?? {}
  const codes = Object.keys(rates).sort((a, b) => (MAJORS.indexOf(a) + 1 || 99) - (MAJORS.indexOf(b) + 1 || 99) || a.localeCompare(b))
  const amt = Number(amount.replace(',', '.'))
  return (
    <section aria-labelledby="h-fx" className="mt-8 space-y-4">
      <h2 id="h-fx" className="text-lg font-semibold">{t('Exchange rates', 'Wechselkurse')} {latest.data && <span className="font-normal text-muted-foreground">· {latest.data.date}</span>}</h2>
      <div className="flex flex-wrap items-end gap-4">
        <div className="space-y-1">
          <Label htmlFor="fx-base">{t('Base currency', 'Basiswährung')}</Label>
          <select id="fx-base" value={base} onChange={(e) => setBase(e.target.value)} className="h-9 rounded-md border bg-background px-2 text-sm">
            {['EUR', ...codes.filter((c) => c !== 'EUR')].map((c) => <option key={c}>{c}</option>)}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="fx-amount">{t(`Amount in ${base}`, `Betrag in ${base}`)}</Label>
          <Input id="fx-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} className="w-36" />
        </div>
        {latest.data?.note && <p className="max-w-[60ch] text-xs text-muted-foreground">{latest.data.note}</p>}
      </div>
      {latest.isPending ? (
        // header row and at least one row per major currency (every one of them is an ECB reference currency), 37 px each
        <Skeleton role="status" aria-label={t('Loading exchange rates', 'Wechselkurse werden geladen')} style={{ height: `${(MAJORS.length + 1) * 37}px` }} />
      ) : latest.isError ? (
        <Card className="p-0 shadow-none"><EmptyState icon={<Landmark className="size-5" aria-hidden="true" />} title={t('No exchange rates loaded yet', 'Noch keine Wechselkurse geladen')} body={t('The rates job loads the ECB reference rates every evening.', 'Der Zinsjob lädt die EZB-Referenzkurse jeden Abend.')} /></Card>
      ) : (
        <Card className="gap-0 overflow-x-auto p-0 shadow-none">
          <table className="w-full min-w-[520px] text-sm">
            <caption className="sr-only">{t(`ECB reference rates against ${base} on ${latest.data.date}`, `EZB-Referenzkurse gegenüber ${base} am ${latest.data.date}`)}</caption>
            <thead className="bg-muted"><tr>
              <th scope="col" className="caps px-4 py-2 text-left font-medium">{t('Currency', 'Währung')}</th>
              <th scope="col" className="caps px-4 py-2 text-right font-medium">{t(`Per 1 ${base}`, `Je 1 ${base}`)}</th>
              <th scope="col" className="caps px-4 py-2 text-right font-medium">{Number.isFinite(amt) ? amt : 0} {base} =</th>
              <th scope="col" className="caps px-4 py-2 text-right font-medium">{t('History', 'Verlauf')}</th>
            </tr></thead>
            <tbody className="divide-y">
              {codes.map((c) => (
                <tr key={c} className={c === pair ? 'bg-accent/40' : undefined}>
                  <th scope="row" className="px-4 py-1.5 text-left font-mono font-normal">{c}</th>
                  <td className="px-4 py-1.5 text-right font-mono">{rates[c].toPrecision(6)}</td>
                  <td className="px-4 py-1.5 text-right font-mono">{Number.isFinite(amt) ? (amt * rates[c]).toLocaleString(numLocale(), { maximumFractionDigits: 2 }) : '—'}</td>
                  <td className="px-4 py-1.5 text-right"><button type="button" className="inline-flex min-h-6 items-center text-link hover:underline" onClick={() => setPair(c)} aria-pressed={c === pair}>{t(`${c} chart`, `${c}-Chart`)}</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
      {hist.isPending && <Skeleton className="h-[22rem]" />}
      {hist.data && (
        <Card className={`p-5 shadow-none transition-opacity ${hist.isPlaceholderData ? 'opacity-60' : ''}`} aria-busy={hist.isFetching}>
          <MultiLineChart title={t(`${pair} per ${base}, last five years`, `${pair} je ${base}, letzte fünf Jahre`)} unit={hist.data.unit}
            series={[{ key: pair, label: t(`${pair} per ${base}`, `${pair} je ${base}`), slot: 0, points: hist.data.observations }]}
            formatValue={(v) => v.toPrecision(5)} />
          <p className="mt-2 text-xs text-muted-foreground">{t('Source:', 'Quelle:')} <a className="text-link hover:underline" href={hist.data.source.url} target="_blank" rel="noopener noreferrer">{hist.data.source.name}</a>. {hist.data.source.licence}. {hist.data.note}</p>
        </Card>
      )}
    </section>
  )
}

function CurveCard({ curve }: { curve: CurveList }) {
  const t = useT()
  const d = useQuery(qRates.curve(curve.id))
  return (
    <Card className="p-5 shadow-none">
      <h3 className="text-sm font-medium">{curve.label}</h3>
      <p className="text-xs text-muted-foreground">{t(`${curve.kind} rates`, `Zinsen (${curve.kind})`)}, {curve.currency} · {curve.latest?.date}</p>
      {d.data ? <CurveChart c={d.data} /> : <Skeleton className="mt-3 h-48" />}
      <p className="mt-2 text-xs text-muted-foreground">{t('Source:', 'Quelle:')} <a className="text-link hover:underline" href={curve.source_url} target="_blank" rel="noopener noreferrer">{curve.source}</a>. {curve.licence}.</p>
    </Card>
  )
}

/** Yield against maturity (x on a square-root scale so the short end stays readable). The y-axis spans the data
 *  (zero has no special meaning for yields), with round ticks; a crosshair reads the nearest tenor; a table carries the numbers. */
function CurveChart({ c }: { c: CurveDetail }) {
  const tx = useT()
  const [wrap, W] = useChartWidth<HTMLDivElement>(420)
  const [hover, setHover] = useState<number | null>(null)
  const [viaKey, setViaKey] = useState(false)
  const lines = [{ label: c.date, points: c.points, slot: 0 }, ...c.compare.map((s, i) => ({ label: tx(`${s.date} (${s.shift} earlier)`, `${s.date} (${s.shift} früher)`), points: s.points, slot: i + 1 }))]
  const all = lines.flatMap((l) => l.points)
  if (all.length === 0) return null
  const maxT = Math.max(...all.map((p) => p.tenor_months))
  const minT = Math.min(...all.map((p) => p.tenor_months))
  const vLo = Math.min(...all.map((p) => p.value))
  const vHi = Math.max(...all.map((p) => p.value))
  const padV = (vHi - vLo || Math.abs(vHi) || 1) * 0.08
  const yt = niceTicks(vLo - padV, vHi + padV, 4)
  const lo = Math.min(vLo - padV, yt[0]), hi = Math.max(vHi + padV, yt[yt.length - 1])
  const H = 200, L = 40, R = 12, T = 8, B = 22
  // square-root maturity axis starting at the shortest tenor, so the curve uses the full width from the left axis
  const x = (t: number) => L + ((Math.sqrt(t) - Math.sqrt(minT)) / (Math.sqrt(maxT) - Math.sqrt(minT) || 1)) * (W - L - R)
  const y = (v: number) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - B - T)
  const tenors = [...new Set(all.map((p) => p.tenor_months))].sort((a, b) => a - b)
  // x labels: the tenors in the data, skipping any that would sit closer than 36px to the previous label
  const xt: number[] = []
  for (const t of tenors) if (!xt.length || x(t) - x(xt[xt.length - 1]) >= 36) xt.push(t)
  const ht = hover !== null ? tenors[hover] : null
  const rows = ht !== null ? lines.map((l) => ({ l, p: l.points.find((p) => p.tenor_months === ht) ?? null })) : []
  const readout = ht !== null ? `${fmtTenor(ht)}: ${rows.map(({ l, p }) => `${l.label} ${p ? `${fixed(p.value, 2)}%` : tx('no value', 'kein Wert')}`).join(', ')}` : ''
  const move = (clientX: number, el: SVGSVGElement) => {
    setViaKey(false)
    const px = clientX - el.getBoundingClientRect().left
    let best = 0
    for (let i = 1; i < tenors.length; i++) if (Math.abs(x(tenors[i]) - px) < Math.abs(x(tenors[best]) - px)) best = i
    setHover(best)
  }
  const xPx = ht !== null ? x(ht) : 0
  return (
    <figure className="mc-pal mt-3">
      <PaletteStyle />
      <p className="font-mono text-[11px] text-muted-foreground" aria-hidden="true">{tx('Yield, %', 'Rendite, %')}</p>
      <div ref={wrap} className="relative mt-1">
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block touch-pan-y rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          role="img" tabIndex={0}
          aria-label={tx(`${c.label} on ${c.date}, yield in percent by maturity. Use the left and right arrow keys to read values.`, `${c.label} am ${c.date}, Rendite in Prozent nach Laufzeit. Mit den Pfeiltasten links und rechts lassen sich Werte ablesen.`)}
          onPointerMove={(e) => move(e.clientX, e.currentTarget)}
          onPointerDown={(e) => move(e.clientX, e.currentTarget)}
          // a finger lifting off fires pointerleave: the read value stays until the next touch; a mouse leaving clears it
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setHover(null) }}
          onBlur={() => setHover(null)}
          onKeyDown={(e) => {
            const last = tenors.length - 1
            if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) { e.preventDefault(); setViaKey(true) }
            if (e.key === 'ArrowLeft') setHover((v) => Math.max(0, (v ?? 0) - 1))
            if (e.key === 'ArrowRight') setHover((v) => (v === null ? 0 : Math.min(last, v + 1)))
            if (e.key === 'Home') setHover(0)
            if (e.key === 'End') setHover(last)
            if (e.key === 'Escape') setHover(null)
          }}>
          <g aria-hidden="true">
            {yt.map((v) => (
              <g key={v}>
                <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v === 0 ? 'stroke-border-strong' : 'stroke-border'} strokeWidth={1} shapeRendering="crispEdges" />
                <text x={L - 6} y={y(v) + 3.5} textAnchor="end" className="fill-muted-foreground font-mono text-[11px]">{v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}</text>
              </g>
            ))}
            {xt.map((t) => <text key={t} x={x(t)} y={H - 6} textAnchor="middle" className="fill-muted-foreground font-mono text-[11px]">{fmtTenor(t)}</text>)}
            {lines.map((l) => (
              <polyline key={l.label} fill="none" stroke={seriesColor(l.slot)} strokeWidth={l.slot === 0 ? 2 : 1.5} strokeDasharray={l.slot === 0 ? undefined : '4 3'} strokeLinejoin="round"
                points={l.points.map((p) => `${x(p.tenor_months).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ')} />
            ))}
            {ht !== null && (
              <g>
                <line x1={xPx} x2={xPx} y1={T} y2={H - B} className="stroke-border-strong" />
                {rows.map(({ l, p }) => p && <circle key={l.label} cx={xPx} cy={y(p.value)} r={4} fill={seriesColor(l.slot)} className="stroke-background" strokeWidth={2} />)}
              </g>
            )}
          </g>
        </svg>
        {ht !== null && (
          <div aria-hidden="true" className="pointer-events-none absolute top-1 z-10 min-w-36 rounded-md border bg-popover px-3 py-2 text-xs shadow-md"
            style={xPx > W * 0.6 ? { right: W - xPx + 8 } : { left: xPx + 8 }}>
            <p className="font-mono text-muted-foreground">{fmtTenor(ht)}</p>
            <ul className="mt-1 space-y-0.5">
              {rows.map(({ l, p }) => (
                <li key={l.label} className="flex items-center justify-between gap-3">
                  <span className="inline-flex items-center gap-1.5"><span aria-hidden="true" className="inline-block h-0.5 w-3" style={{ background: seriesColor(l.slot) }} /><span className="text-foreground">{l.label.split(' ')[0]}</span></span>
                  <span className="font-mono text-foreground">{p ? `${fixed(p.value, 2)}%` : '—'}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="sr-only" aria-live="polite" aria-atomic="true">{viaKey ? readout : ''}</p>
      </div>
      <figcaption className="mt-1 flex flex-wrap gap-3 text-xs text-muted-foreground">
        {lines.map((l) => (
          <span key={l.label} className="inline-flex items-center gap-1">
            <svg width="16" height="6" aria-hidden="true"><line x1="0" x2="16" y1="3" y2="3" stroke={seriesColor(l.slot)} strokeWidth="2" strokeDasharray={l.slot === 0 ? undefined : '4 3'} /></svg>
            {l.label}
          </span>
        ))}
      </figcaption>
      <details className="mt-2 text-xs">
        <summary className="inline-flex min-h-6 cursor-pointer items-center text-link hover:underline">{tx('Show data (%)', 'Daten anzeigen (%)')}</summary>
        <table className="mt-2 w-full font-mono">
          <thead><tr><th scope="col" className="text-left">{tx('Tenor', 'Laufzeit')}</th>{lines.map((l) => <th key={l.label} scope="col" className="text-right">{l.label.split(' ')[0]}</th>)}</tr></thead>
          <tbody>{tenors.map((t) => (
            <tr key={t}><th scope="row" className="text-left font-normal">{fmtTenor(t)}</th>
              {lines.map((l) => <td key={l.label} className="text-right">{l.points.find((p) => p.tenor_months === t)?.value.toLocaleString(numLocale(), { minimumFractionDigits: 3, maximumFractionDigits: 3 }) ?? '—'}</td>)}</tr>
          ))}</tbody>
        </table>
      </details>
    </figure>
  )
}
