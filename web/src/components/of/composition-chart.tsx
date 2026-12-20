import { useId, useMemo, useState } from 'react'

import { PaletteStyle, seriesColor } from '#/components/of/multi-line-chart'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { fixed, pct } from '#/lib/format'
import { useT } from '#/lib/i18n'
import { useChartWidth } from '#/lib/use-chart-width'

/**
 * Composition of a fund over time as stacked columns, one per quarter end (hand-built SVG, the validated palette of
 * multi-line-chart). Thin columns (<= 24px), rounded at the top and square at the baseline, a 2px surface gap between
 * segments; the seven largest parts get a hue in fixed order, the rest folds into a gray "Other". Hover or focus a
 * column to read every share in the legend beside it; click a legend entry to pick one part out; "Show data" gives
 * the table. Shares are % of net assets as reported; negatives (shorts, derivatives) are left out of the stack and named.
 */
export interface CompositionPoint { date: string; parts: Record<string, number> }
export interface Dimension { key: string; label: string; points: CompositionPoint[]; names: Record<string, string>; note?: string }

const TOP = 7

/** `dim`/`part` with their setters make the chart controlled, so a page can keep the view in its URL; without them
 *  the chart keeps the view itself. A page that controls `dim` clears the picked part in its onDimChange (one URL
 *  change, not two racing ones). */
export function CompositionChart({ dimensions, dim: dimProp, onDimChange, part, onPartChange }: {
  dimensions: Dimension[]
  dim?: string
  onDimChange?: (key: string) => void
  part?: string | null
  onPartChange?: (key: string | null) => void
}) {
  const id = useId()
  const t = useT()
  const usable = dimensions.filter((d) => d.points.length >= 2)
  const telling = (x: Dimension) => Object.values(x.points[x.points.length - 1]?.parts ?? {}).filter((v) => v >= 1).length
  const [ownDim, setOwnDim] = useState(() => [...usable].sort((a, b) => telling(b) - telling(a))[0]?.key ?? '')
  const [ownPick, setOwnPick] = useState<string | null>(null)
  const dim = dimProp ?? ownDim
  const pick = part !== undefined ? part : ownPick
  const setDim = (k: string) => (onDimChange ?? setOwnDim)(k)
  const setPick = (k: string | null) => (onPartChange ?? setOwnPick)(k)
  const [said, setSaid] = useState('')
  const [hover, setHover] = useState<number | null>(null)
  const [table, setTable] = useState(false)
  const d = usable.find((x) => x.key === dim) ?? usable[0]
  // drawn in real pixels, so the 11px labels stay 11px in a narrow card and on a wide screen
  const [box, w] = useChartWidth<HTMLDivElement>(720, 280)

  const model = useMemo(() => {
    if (!d) return null
    const total: Record<string, number> = {}
    // the filed 'other' code goes into the same gray rest as the small parts
    for (const p of d.points) for (const [k, v] of Object.entries(p.parts)) if (k.toLowerCase() !== 'other' && v > 0) total[k] = (total[k] ?? 0) + v
    const keys = Object.entries(total).sort((a, b) => b[1] - a[1]).slice(0, TOP).map(([k]) => k)
    const rows = d.points.map((p) => {
      const vals = keys.map((k) => Math.max(0, p.parts[k] ?? 0))
      const rest = Math.max(0, Object.entries(p.parts).filter(([k, v]) => !keys.includes(k) && v > 0).reduce((s, [, v]) => s + v, 0))
      return { date: p.date, vals: [...vals, rest], neg: Object.entries(p.parts).filter(([, v]) => v < 0) }
    })
    // what the split does not cover (e.g. sectors exist only for shares of covered companies) is drawn as its own
    // faint segment up to 100 %, so a column never seems to stop short for no reason
    const gaps = rows.map((r) => Math.max(0, 100 - r.vals.reduce((a, b) => a + b, 0)))
    const withGap = gaps.some((g) => g >= 0.5)
    const all = withGap ? rows.map((r, i) => ({ ...r, vals: [...r.vals, gaps[i]] })) : rows
    const max = Math.max(100, ...all.map((r) => r.vals.reduce((a, b) => a + b, 0)))
    return { keys: [...keys, '__rest', ...(withGap ? ['__gap'] : [])], rows: all, max }
  }, [d])

  if (!d || !model) return null
  const h = 280, pad = { l: 40, r: 12, t: 10, b: 26 }
  const n = model.rows.length
  // columns sit on a calendar grid of quarters: a quarter without a report stays an empty gap, not squeezed shut
  const qn = (date: string) => Number(date.slice(0, 4)) * 4 + Math.floor((Number(date.slice(5, 7)) - 1) / 3)
  const q0 = qn(model.rows[0].date)
  const span = qn(model.rows[n - 1].date) - q0 + 1
  const slot = (w - pad.l - pad.r) / span
  const bw = Math.min(24, slot * 0.7)                       // thin columns: the band's leftover stays air
  const cx = (i: number) => pad.l + slot * (qn(model.rows[i].date) - q0 + 0.5)
  const nearest = (x: number) => model.rows.reduce((b, _, i) => (Math.abs(cx(i) - x) < Math.abs(cx(b) - x) ? i : b), 0)
  const Y = (v: number) => pad.t + (1 - v / model.max) * (h - pad.t - pad.b)
  const base = Y(0)
  const name = (k: string) => (k === '__rest' ? t('Other', 'Sonstige') : k === '__gap' ? t('Not classified', 'Nicht zugeordnet') : d.names[k] ?? k)
  const faint = (k: string) => (k === '__rest' ? 0.25 : k === '__gap' ? 0.08 : 1)
  const hi = hover ?? n - 1
  const row = model.rows[hi]
  // year labels at the year boundaries of the quarter grid (the first, partial year at the plot's left edge); a label
  // closer than 36px to the one before it is dropped, and so is a partial first year squeezed against the next one
  const yearLabels: { y: number; x: number }[] = []
  const y0 = Math.floor(q0 / 4), y1 = Math.floor((q0 + span - 1) / 4)
  for (let y = y0; y <= y1; y++) {
    const x = Math.max(pad.l, pad.l + slot * (y * 4 - q0))
    const prev = yearLabels[yearLabels.length - 1]
    if (prev && x - prev.x < 36) {
      if (yearLabels.length === 1 && prev.x === pad.l) yearLabels[0] = { y, x }   // drop the partial first year
      continue
    }
    yearLabels.push({ y, x })
  }
  const fill = (k: string, s: number) => (k === '__rest' || k === '__gap' ? 'currentColor' : seriesColor(s))
  const column = (i: number) => {
    const top = Y(model.rows[i].vals.reduce((a, b) => a + b, 0))
    const x = cx(i) - bw / 2, r = Math.min(4, bw / 2, base - top)
    // rounded data end on top, square at the baseline
    return `M${x},${base}V${top + r}Q${x},${top} ${x + r},${top}H${x + bw - r}Q${x + bw},${top} ${x + bw},${top + r}V${base}Z`
  }
  const label = (i: number) => `${model.rows[i].date}: ${model.keys.map((k, s) => `${name(k)} ${fixed(model.rows[i].vals[s], 1)} %`).join(', ')}`

  return (
    <div className="mc-pal">
      <PaletteStyle />
      <div className="flex flex-wrap items-center gap-2">
        {/* options of one view: the segmented control, the level-3 selection style */}
        <ToggleGroup type="single" variant="outline" size="sm" value={d.key} aria-label={t('Show the split by', 'Aufteilung nach')}
          onValueChange={(v) => { if (v) { setDim(v); if (!onDimChange) setPick(null) } }}>
          {usable.map((x) => <ToggleGroupItem key={x.key} value={x.key}>{x.label}</ToggleGroupItem>)}
        </ToggleGroup>
        <button type="button" aria-expanded={table} onClick={() => setTable((t) => !t)} className="ml-auto h-8 rounded-md px-2 text-sm text-link underline-offset-2 hover:underline">{table ? t('Hide data', 'Daten ausblenden') : t('Show data', 'Daten anzeigen')}</button>
      </div>
      <div className="mt-3 grid gap-4 lg:grid-cols-[minmax(0,1fr)_17rem]">
        <div ref={box} className="min-w-0">
        <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="block max-w-full touch-pan-y rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          role="img" aria-labelledby={`${id}-t`} tabIndex={0}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setHover(null) }} onBlur={() => setHover(null)}
          onPointerMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect()
            setHover(nearest(((e.clientX - r.left) / r.width) * w))
          }}
          onPointerDown={(e) => {
            // a tap on touch reads the column under the finger; the reading stays until the chart loses focus
            const r = e.currentTarget.getBoundingClientRect()
            setHover(nearest(((e.clientX - r.left) / r.width) * w))
          }}
          onKeyDown={(e) => {
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End', 'Escape'].includes(e.key)) return
            e.preventDefault()
            const cur = hover ?? n - 1
            const next = e.key === 'ArrowLeft' ? Math.max(0, cur - 1) : e.key === 'ArrowRight' ? Math.min(n - 1, cur + 1) : e.key === 'Home' ? 0 : e.key === 'End' ? n - 1 : null
            setHover(next)
            if (next !== null) setSaid(label(next))          // announced for the keyboard only, never on mouse moves
          }}>
          <title id={`${id}-t`}>{t(`${d.label} of the fund at each quarter end, in % of net assets. Use the left and right arrow keys to read each quarter.`, `${d.label} des Fonds zu jedem Quartalsende, in % des Nettovermögens. Mit den Pfeiltasten links und rechts lässt sich jedes Quartal ablesen.`)}</title>
          <defs>
            {model.rows.map((r, i) => <clipPath key={r.date} id={`${id}-c${i}`}><path d={column(i)} /></clipPath>)}
          </defs>
          {[0, 25, 50, 75, 100].filter((v) => v <= model.max).map((v) => (
            <g key={v} aria-hidden="true"><line x1={pad.l} x2={w - pad.r} y1={Y(v)} y2={Y(v)} className="stroke-border" /><text x={pad.l - 6} y={Y(v) + 4} fontSize={11} textAnchor="end" className="fill-muted-foreground">{v}%</text></g>
          ))}
          {model.rows.map((r, i) => {
            let cum = 0
            const last = r.vals.reduce((t, v, s) => (v > 0 ? s : t), -1)
            return (
              <g key={r.date} clipPath={`url(#${id}-c${i})`} opacity={hover !== null && hover !== i ? 0.55 : 1}>
                {model.keys.map((k, s) => {
                  const v = r.vals[s]
                  const y1 = Y(cum + v), y0 = Y(cum)
                  cum += v
                  const hgt = y0 - y1 - (s === last ? 0 : 2)        // 2px surface gap to the segment above
                  if (v <= 0 || hgt <= 0.3) return null
                  return <rect key={k} data-series={k} x={cx(i) - bw / 2} y={y0 - hgt} width={bw} height={hgt}
                    fill={fill(k, s)} fillOpacity={k.startsWith('__') ? faint(k) : pick && pick !== k ? 0.2 : 1} />
                })}
              </g>
            )
          })}
          <line x1={pad.l} x2={w - pad.r} y1={base} y2={base} className="stroke-border-strong" aria-hidden="true" />
          {yearLabels.map(({ y, x }) => (
            <g key={y} aria-hidden="true">
              <line x1={x} x2={x} y1={base} y2={base + 4} className="stroke-border-strong" />
              <text x={x + 3} y={h - 8} fontSize={11} textAnchor="start" className="fill-muted-foreground">{y}</text>
            </g>
          ))}
        </svg>
        </div>
        <div className="text-sm">
          <span className="sr-only" aria-live="polite">{said}</span>
          <div className="font-mono text-xs text-muted-foreground">{row.date}</div>
          <ul className="mt-2 space-y-0.5">
            {model.keys.map((k, s) => [k, s] as const).reverse().map(([k, s]) => (row.vals[s] < 0.05 && pick !== k ? null :
              <li key={k}>
                <button type="button" onClick={() => setPick(pick === k ? null : k)} aria-pressed={pick === k}
                  className={`flex min-h-6 w-full items-center gap-2 rounded px-1 text-left hover:bg-muted ${pick && pick !== k ? 'opacity-50' : ''}`}>
                  <span className="size-2.5 shrink-0 rounded-sm" style={{ background: fill(k, s), opacity: faint(k) }} aria-hidden="true" />
                  <span className="min-w-0 flex-1 text-pretty">{name(k)}</span>
                  <span className="font-mono font-medium tabular-nums">{pct(row.vals[s])}</span>
                </button>
              </li>
            ))}
            {row.neg.map(([k, v]) => <li key={k} className="px-1 text-xs text-muted-foreground">{d.names[k] ?? k}: {pct(v)} {t('(negative, not stacked)', '(negativ, nicht gestapelt)')}</li>)}
          </ul>
          {d.note ? <p className="mt-2 text-xs text-muted-foreground">{d.note}</p> : null}
        </div>
      </div>
      {table ? (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[640px] text-xs">
            <caption className="sr-only">{t(`${d.label} over time`, `${d.label} im Zeitverlauf`)}</caption>
            <thead><tr><th scope="col" className="px-2 py-1 text-left">{t('Date', 'Datum')}</th>{model.keys.map((k) => <th key={k} scope="col" className="px-2 py-1 text-right">{name(k)}</th>)}</tr></thead>
            <tbody className="divide-y">{model.rows.map((r) => <tr key={r.date}><th scope="row" className="px-2 py-1 text-left font-mono font-normal">{r.date}</th>{r.vals.map((v, s) => <td key={model.keys[s]} className="px-2 py-1 text-right font-mono">{fixed(v, 1)}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : null}
    </div>
  )
}
