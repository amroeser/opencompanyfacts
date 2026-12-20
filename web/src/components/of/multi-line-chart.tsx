import { useId, useMemo, useState } from 'react'

import { numLocale, useT } from '#/lib/i18n'
import { useChartWidth } from '#/lib/use-chart-width'

/**
 * Multi-series time chart (hand-built SVG). One shared y-axis, never two. Series colours come from a fixed
 * categorical order (slot 0..7) validated with the dataviz validator for light and dark surfaces. Light-mode slots
 * 3, 4 and 5 are below 3:1 against the surface, so identity never relies on colour alone: a legend for 2+ series,
 * direct end labels for up to 4, a crosshair tooltip that names every series, and a "Show data" table.
 * Projections (e.g. IMF WEO) are drawn dashed after `projectionFrom`.
 */
export interface ChartSeries {
  key: string
  label: string
  /** Short label for direct end labels and table headers. */
  short?: string
  slot: number
  points: [string, number][]
  projectionFrom?: string | null
}

const PALETTE_CSS = `
.mc-pal{--mc-0:#2a78d6;--mc-1:#eb6834;--mc-2:#1baf7a;--mc-3:#eda100;--mc-4:#e87ba4;--mc-5:#008300;--mc-6:#6250d6;--mc-7:#e34948}
@media (prefers-color-scheme: dark){:root:not(.light) .mc-pal{--mc-0:#3987e5;--mc-1:#d95926;--mc-2:#199e70;--mc-3:#c98500;--mc-4:#d55181;--mc-5:#008300;--mc-6:#9085e9;--mc-7:#e66767}}
:root.dark .mc-pal{--mc-0:#3987e5;--mc-1:#d95926;--mc-2:#199e70;--mc-3:#c98500;--mc-4:#d55181;--mc-5:#008300;--mc-6:#9085e9;--mc-7:#e66767}
@media (forced-colors: active){.mc-pal path[data-series]{stroke:CanvasText}}
`
export const seriesColor = (slot: number) => `var(--mc-${slot % 8})`
/** Defines --mc-0..7 for elements outside a chart (legend chips); wrap them in `.mc-pal`. */
export const PaletteStyle = () => <style>{PALETTE_CSS}</style>

const DAY = 86_400_000
const toMs = (p: string) => {
  const [y, m, d] = p.split('-').map(Number)
  return Date.UTC(y, (m || 1) - 1, d || 1)
}

// the width hook lives in lib; re-exported for the charts that import it from here
export { useChartWidth } from '#/lib/use-chart-width'

/** Round tick values ("nice numbers") covering lo..hi with about n steps. */
export function niceTicks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || 1
  const raw = span / n
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((s) => s * mag).find((s) => span / s <= n) ?? 10 * mag
  const out: number[] = []
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v)
  return out
}

/** Ticks that enclose [lo, hi]: one step added below and above when the data run past the nice ticks, so the axis
 *  starts and ends on a labelled tick and the extremes never touch the plot edge. */
export function niceDomain(lo: number, hi: number, n = 5): number[] {
  const t = niceTicks(lo, hi, n)
  if (t.length < 2) return t.length ? [t[0] - 1, t[0], t[0] + 1] : [lo, hi]
  const step = t[1] - t[0]
  const out = [...t]
  if (out[0] > lo + step * 1e-9) out.unshift(out[0] - step)
  if (out[out.length - 1] < hi - step * 1e-9) out.push(out[out.length - 1] + step)
  return out.map((v) => (Math.abs(v) < step * 1e-9 ? 0 : v))
}

function thin(points: [number, number][], max = 1600): [number, number][] {
  if (points.length <= max) return points
  const k = Math.ceil(points.length / max)
  return points.filter((_, i) => i % k === 0 || i === points.length - 1)
}

export function MultiLineChart({
  title, unit, series, height = 280, footer, formatValue, formatDate,
}: {
  title: string
  unit: string
  series: ChartSeries[]
  height?: number
  footer?: React.ReactNode
  formatValue?: (v: number) => string
  formatDate?: (p: string) => string
}) {
  const tt = useT()   // not `t`: t is the time variable throughout this chart
  const id = useId()
  const [wrap, w] = useChartWidth<HTMLDivElement>(720)
  const [hover, setHover] = useState<number | null>(null)
  // Only keyboard moves are announced; pointer moves update the visual tooltip silently.
  const [viaKey, setViaKey] = useState(false)
  const [showData, setShowData] = useState(false)
  const fmt = formatValue ?? ((v: number) => `${v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}${unit === '%' ? '%' : ''}`)
  const fdate = formatDate ?? ((p: string) => p)
  const live = series.filter((s) => s.points.length > 0)
  const direct = live.length >= 1 && live.length <= 4
  const colorOf = seriesColor
  // end labels: room for the longest one (at most 14 characters at ~6.4px in 11px text), capped on narrow charts
  const endLen = Math.min(14, Math.max(0, ...live.map((s) => (s.short ?? s.label).length)))
  const endChars = w < 420 ? Math.min(endLen, 10) : endLen
  const pad = { l: 48, r: direct && live.length > 1 ? Math.round(20 + endChars * 6.4) : 16, t: 10, b: 26 }
  const endLabel = (t: string) => (t.length > endChars ? `${t.slice(0, Math.max(1, endChars - 1))}…` : t)

  const geo = useMemo(() => {
    const all = live.flatMap((s) => s.points)
    if (!all.length) return null
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
    for (const [p, v] of all) {
      const t = toMs(p)
      if (t < x0) x0 = t
      if (t > x1) x1 = t
      if (v < y0) y0 = v
      if (v > y1) y1 = v
    }
    if (x0 === x1) { x0 -= 180 * DAY; x1 += 180 * DAY }
    if (y0 === y1) { y0 -= 1; y1 += 1 }
    const yt = niceDomain(y0, y1)
    y0 = yt[0]; y1 = yt[yt.length - 1]
    const X = (t: number) => pad.l + ((t - x0) / (x1 - x0)) * (w - pad.l - pad.r)
    const Y = (v: number) => pad.t + (1 - (v - y0) / (y1 - y0)) * (height - pad.t - pad.b)
    const lines = live.map((s) => {
      const pts = s.points.map(([p, v]) => [toMs(p), v] as [number, number])
      const pf = s.projectionFrom ? toMs(s.projectionFrom) : Infinity
      const actual = thin(pts.filter(([t]) => t < pf))
      const proj = pts.filter(([t]) => t >= pf)
      if (proj.length && actual.length) proj.unshift(actual[actual.length - 1])
      const d = (ps: [number, number][]) => ps.map(([t, v], i) => `${i ? 'L' : 'M'}${X(t).toFixed(1)},${Y(v).toFixed(1)}`).join('')
      const steps = pts.slice(1).map(([t], i) => t - pts[i][0]).sort((a, b) => a - b)
      const gap = Math.max(1.6 * (steps[Math.floor(steps.length / 2)] ?? 366 * DAY), 5 * DAY)
      return { s, pts, actual: d(actual), proj: proj.length > 1 ? d(proj) : '', gap }
    })
    const dates = [...new Set(all.map(([p]) => toMs(p)))].sort((a, b) => a - b)
    const span = (x1 - x0) / (365.25 * DAY)
    const yStep = span > 30 ? 10 : span > 14 ? 5 : span > 6 ? 2 : 1
    const xt: number[] = []
    for (let y = new Date(x0).getUTCFullYear(); y <= new Date(x1).getUTCFullYear(); y++) {
      const t = Date.UTC(y, 0, 1)
      if (t >= x0 && t <= x1 && y % yStep === 0) xt.push(t)
    }
    // direct end labels, pushed apart vertically so they never overlap
    const ends = lines.map((l) => ({ key: l.s.key, y: Y(l.pts[l.pts.length - 1][1]) })).sort((a, b) => a.y - b.y)
    for (let i = 1; i < ends.length; i++) if (ends[i].y - ends[i - 1].y < 13) ends[i].y = ends[i - 1].y + 13
    return { X, Y, y0, y1, yt, xt, lines, dates, ends: new Map(ends.map((e) => [e.key, e.y])) }
  }, [series, height, pad.r, w])

  if (!geo) return <p className="text-sm text-muted-foreground">{tt(`No data for ${title}.`, `Keine Daten für ${title}.`)}</p>
  const { X, Y, lines, dates } = geo
  const hi = hover ?? null
  const at = (t: number) =>
    lines.map((l) => {
      let best: [number, number] | null = null
      for (const p of l.pts) { if (p[0] <= t) best = p; else break }
      return { l, p: best && t - best[0] <= l.gap ? best : null }
    })
  const hoverT = hi !== null ? dates[hi] : null
  const rows = hoverT !== null ? at(hoverT) : []
  const isoOf = (t: number) => new Date(t).toISOString().slice(0, 10)
  const xPx = hoverT !== null ? X(hoverT) : 0
  const flip = xPx > w * 0.6
  const latest = live.map((s) => `${s.short ?? s.label} ${fmt(s.points[s.points.length - 1][1])} (${fdate(s.points[s.points.length - 1][0])})`).join('; ')

  // wide table: newest first, one column per series
  const tableDates = [...dates].reverse()
  const lookup = live.map((s) => new Map(s.points.map(([p, v]) => [toMs(p), v])))

  const move = (clientX: number, el: SVGSVGElement) => {
    setViaKey(false)
    const r = el.getBoundingClientRect()
    const px = ((clientX - r.left) / r.width) * w
    let lo = 0, up = dates.length - 1
    while (up - lo > 1) { const mid = (lo + up) >> 1; if (X(dates[mid]) < px) lo = mid; else up = mid }
    setHover(Math.abs(X(dates[lo]) - px) <= Math.abs(X(dates[up]) - px) ? lo : up)
  }

  return (
    <figure className="mc-pal min-w-0" aria-labelledby={`${id}-cap`}>
      <style>{PALETTE_CSS}</style>
      <figcaption id={`${id}-cap`} className="text-sm font-medium">{title}</figcaption>
      {live.length > 1 && (
        <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label={tt('Legend', 'Legende')}>
          {live.map((s) => (
            <li key={s.key} className="inline-flex items-center gap-1.5">
              <svg width="18" height="8" aria-hidden="true"><line x1="0" x2="18" y1="4" y2="4" stroke={colorOf(s.slot)} strokeWidth="2.5" /></svg>
              <span className="text-foreground">{s.label}</span>
            </li>
          ))}
          {live.some((s) => s.projectionFrom) && (
            <li className="inline-flex items-center gap-1.5">
              <svg width="18" height="8" aria-hidden="true"><line x1="0" x2="18" y1="4" y2="4" className="stroke-muted-foreground" strokeWidth="2" strokeDasharray="4 3" /></svg>
              <span>{tt('Projection', 'Prognose')}</span>
            </li>
          )}
        </ul>
      )}
      {unit && <p className="mt-2 font-mono text-[11px] text-muted-foreground" aria-hidden="true">{unit}</p>}
      <div ref={wrap} className="relative mt-1">
        <svg
          width={w}
          height={height}
          viewBox={`0 0 ${w} ${height}`}
          className="block touch-pan-y rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          role="img"
          aria-label={tt(`${title}. Latest: ${latest}. Use the left and right arrow keys to read values.`, `${title}. Zuletzt: ${latest}. Mit den Pfeiltasten links und rechts lassen sich die Werte ablesen.`)}
          tabIndex={0}
          onKeyDown={(e) => {
            setViaKey(true)
            const last = dates.length - 1
            const step = e.key === 'PageUp' || e.key === 'PageDown' ? 12 : 1
            if (['ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown', 'Home', 'End'].includes(e.key)) e.preventDefault()
            if (e.key === 'ArrowLeft' || e.key === 'PageDown') setHover((v) => Math.max(0, (v ?? last) - step))
            if (e.key === 'ArrowRight' || e.key === 'PageUp') setHover((v) => Math.min(last, (v ?? last) + step))
            if (e.key === 'Home') setHover(0)
            if (e.key === 'End') setHover(last)
            if (e.key === 'Escape') setHover(null)
          }}
          onBlur={() => setHover(null)}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setHover(null) }}
          onPointerMove={(e) => move(e.clientX, e.currentTarget)}
          onPointerDown={(e) => move(e.clientX, e.currentTarget)}
        >
          <g aria-hidden="true">
            {geo.yt.map((t) => (
              <g key={t}>
                <line x1={pad.l} x2={w - pad.r} y1={Y(t)} y2={Y(t)} className={t === 0 ? 'stroke-border-strong' : 'stroke-border'} strokeWidth={1} shapeRendering="crispEdges" />
                <text x={pad.l - 6} y={Y(t) + 3.5} textAnchor="end" className="fill-muted-foreground font-mono text-[11px]">{t.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}</text>
              </g>
            ))}
            {geo.xt.map((t) => (
              <text key={t} x={X(t)} y={height - 8} textAnchor="middle" className="fill-muted-foreground font-mono text-[11px]">{new Date(t).getUTCFullYear()}</text>
            ))}
          </g>
          <g aria-hidden="true">
            {lines.map((l) => (
              <g key={l.s.key}>
                <path data-series d={l.actual} fill="none" stroke={colorOf(l.s.slot)} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                {l.proj && <path data-series d={l.proj} fill="none" stroke={colorOf(l.s.slot)} strokeWidth={2} strokeDasharray="5 4" />}
              </g>
            ))}
            {direct && live.length > 1 && lines.map((l) => {
              const last = l.pts[l.pts.length - 1]
              const ly = geo.ends.get(l.s.key) ?? Y(last[1])
              return (
                <g key={`lab-${l.s.key}`}>
                  <circle cx={X(last[0])} cy={Y(last[1])} r={3} fill={seriesColor(l.s.slot)} className="stroke-background" strokeWidth={2} />
                  <line x1={w - pad.r + 6} x2={w - pad.r + 14} y1={ly} y2={ly} stroke={seriesColor(l.s.slot)} strokeWidth={2.5} />
                  <text x={w - pad.r + 18} y={ly + 3.5} className="fill-foreground text-[11px]">{endLabel(l.s.short ?? l.s.label)}</text>
                </g>
              )
            })}
            {hoverT !== null && (
              <g>
                <line x1={xPx} x2={xPx} y1={pad.t} y2={height - pad.b} className="stroke-border-strong" />
                {rows.map(({ l, p }) => p && <circle key={l.s.key} cx={X(p[0])} cy={Y(p[1])} r={4} fill={colorOf(l.s.slot)} className="stroke-background" strokeWidth={2} />)}
              </g>
            )}
          </g>
        </svg>
        {hoverT !== null && (
          <div
            aria-hidden="true"
            className="pointer-events-none absolute top-2 z-10 min-w-40 max-w-64 rounded-md border bg-popover px-3 py-2 text-xs shadow-md"
            style={flip ? { right: `${100 - (xPx / w) * 100 + 1.5}%` } : { left: `${(xPx / w) * 100 + 1.5}%` }}
          >
            <p className="font-mono text-muted-foreground">{fdate(isoOf(hoverT))}</p>
            <ul className="mt-1 space-y-0.5">
              {rows.map(({ l, p }) => (
                <li key={l.s.key} className="flex items-center justify-between gap-3">
                  <span className="inline-flex min-w-0 items-center gap-1.5">
                    <span aria-hidden="true" className="inline-block h-0.5 w-3 shrink-0" style={{ background: colorOf(l.s.slot) }} />
                    <span className="truncate text-foreground">{l.s.short ?? l.s.label}</span>
                  </span>
                  <span className="font-mono text-foreground">{p ? fmt(p[1]) : '—'}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="sr-only" aria-live="polite" aria-atomic="true">
          {viaKey && hoverT !== null ? `${fdate(isoOf(hoverT))}: ${rows.map(({ l, p }) => `${l.s.short ?? l.s.label} ${p ? fmt(p[1]) : tt('no value', 'kein Wert')}`).join(', ')}` : ''}
        </p>
      </div>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <div className="min-w-0">{footer}</div>
        <button type="button" className="inline-flex min-h-6 items-center text-link underline" aria-expanded={showData} aria-controls={`${id}-data`} onClick={() => setShowData((v) => !v)}>
          {showData ? tt('Hide data', 'Daten ausblenden') : tt('Show data', 'Daten anzeigen')}
        </button>
      </div>
      {showData && (
        <div id={`${id}-data`} className="mt-2 max-h-72 overflow-auto rounded-md border" tabIndex={0} role="region" aria-label={tt(`${title}, data table`, `${title}, Datentabelle`)}>
          <table className="w-full text-sm">
            <caption className="sr-only">{title} ({unit}){tt(', newest first', ', neueste zuerst')}</caption>
            <thead className="sticky top-0 bg-muted">
              <tr>
                <th scope="col" className="px-3 py-1.5 text-left font-medium">{tt('Period', 'Zeitraum')}</th>
                {live.map((s) => <th key={s.key} scope="col" className="px-3 py-1.5 text-right font-medium">{s.short ?? s.label}</th>)}
              </tr>
            </thead>
            <tbody>
              {tableDates.map((t) => (
                // every period; rows off-screen are skipped by layout (content-visibility)
                <tr key={t} className="border-t [content-visibility:auto] [contain-intrinsic-size:auto_29px]">
                  <th scope="row" className="px-3 py-1 text-left font-mono font-normal">{fdate(isoOf(t))}</th>
                  {live.map((s, i) => {
                    const v = lookup[i].get(t)
                    const proj = s.projectionFrom && v !== undefined && t >= toMs(s.projectionFrom)
                    return <td key={s.key} className="px-3 py-1 text-right font-mono">{v === undefined ? '' : `${fmt(v)}${proj ? tt(' (proj.)', ' (Progn.)') : ''}`}</td>
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  )
}

/** Tiny decorative trend line for stat tiles (the tile's text carries the value). */
export function Sparkline({ points, className }: { points: [string, number][]; className?: string }) {
  const pts = points.slice(-60)
  if (pts.length < 2) return null
  const vs = pts.map((p) => p[1])
  const lo = Math.min(...vs), hi = Math.max(...vs)
  const d = pts.map(([, v], i) => `${i ? 'L' : 'M'}${((i / (pts.length - 1)) * 100).toFixed(1)},${(22 - ((v - lo) / (hi - lo || 1)) * 20).toFixed(1)}`).join('')
  return (
    <svg viewBox="0 0 100 24" preserveAspectRatio="none" className={className} aria-hidden="true">
      <path d={d} fill="none" stroke="var(--color-chart-1)" strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
    </svg>
  )
}
