/* Small accessible bar chart (own SVG at the container's real width). Context bars in chart-2, the latest period in
   chart-1, negative values below the baseline in chart-neg. A y-axis with round ticks, direct labels on the latest bar
   and the extreme, a per-bar tooltip for pointer, touch and keyboard (keyboard moves announced), and a "Show data" table. */
import { useId, useState } from 'react'

import { numLocale, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { niceDomain, useChartWidth } from './multi-line-chart'

/** `partial`: a period still being reported, drawn faint and named so in the tooltip and table. */
export interface BarDatum { label: string; value: number | null; partial?: boolean }

/** Bar with a 4px rounded data end; the baseline end stays square. */
function barPath(x: number, w: number, yBase: number, yEnd: number) {
  const r = Math.min(4, w / 2, Math.abs(yEnd - yBase))
  if (yEnd <= yBase) return `M${x},${yBase}V${yEnd + r}Q${x},${yEnd} ${x + r},${yEnd}H${x + w - r}Q${x + w},${yEnd} ${x + w},${yEnd + r}V${yBase}Z`
  return `M${x},${yBase}V${yEnd - r}Q${x},${yEnd} ${x + r},${yEnd}H${x + w - r}Q${x + w},${yEnd} ${x + w},${yEnd - r}V${yBase}Z`
}

export function BarChart({ title, unit, data, format, axisFormat, className, highlight }: {
  title: string
  unit: string
  data: BarDatum[]
  /** index of the period in focus (default: the latest with a value) */
  highlight?: number
  format: (v: number) => string
  /** Tick labels; defaults to plain (compact for large spans) numbers in the unit shown in the caption. */
  axisFormat?: (v: number) => string
  className?: string
}) {
  const id = useId()
  const t = useT()
  const [wrap, W] = useChartWidth<HTMLDivElement>(480)
  const [active, setActive] = useState<number | null>(null)
  const [viaKey, setViaKey] = useState(false)
  const [showData, setShowData] = useState(false)

  const vals = data.map((d) => d.value ?? 0)
  const ticks = niceDomain(Math.min(0, ...vals), Math.max(0, ...vals), 3)
  const d0 = ticks[0]
  const d1 = ticks[ticks.length - 1]
  const axisFmt = axisFormat ?? ((v: number) => v.toLocaleString(numLocale(), { maximumFractionDigits: 2, notation: Math.abs(d1 - d0) >= 1e4 ? 'compact' : 'standard' }))
  const L = Math.max(...ticks.map((v) => axisFmt(v).length)) * 7 + 10
  const R = 4, T = 18, H = 168, B = 22
  const y = (v: number) => T + ((d1 - v) / (d1 - d0 || 1)) * (H - T - B)
  const band = (W - L - R) / Math.max(1, data.length)
  const bw = Math.max(2, Math.min(48, band * 0.64))
  const cx = (i: number) => L + band * i + band / 2
  const lastIdx = highlight != null && data[highlight]?.value != null ? highlight : data.reduce((acc, d, i) => (d.value == null ? acc : i), -1)
  const present = data.map((d, i) => ({ v: d.value, i })).filter((d): d is { v: number; i: number } => d.v != null)
  const extreme = present.length ? present.reduce((a, b) => (Math.abs(b.v) > Math.abs(a.v) ? b : a)) : null
  const labelled = new Set([lastIdx, extreme?.i ?? -1].filter((i) => i >= 0))
  // x labels: width of the longest label in 11px mono (~6.7px a character) plus air; counted from the latest period,
  // so the newest is always labelled and the spacing stays even
  const lw = Math.max(...data.map((d) => d.label.length)) * 6.7 + 8
  const every = Math.max(1, Math.ceil(lw / band))
  // the first label starts at the plot edge, half a band left of its centre: dropped when it would touch the next one
  const xLabelled = (i: number) =>
    (data.length - 1 - i) % every === 0 && !(i === 0 && band < lw && every * band < lw + (lw - band) / 2)
  const xAnchor = (i: number) => (band >= lw ? 'middle' : i === 0 ? 'start' : i === data.length - 1 ? 'end' : 'middle')
  const xAt = (i: number) => (band >= lw ? cx(i) : i === 0 ? L : i === data.length - 1 ? W - R : cx(i))
  const fill = (d: BarDatum, i: number) => ((d.value ?? 0) < 0 ? 'var(--color-chart-neg)' : i === lastIdx ? 'var(--color-chart-1)' : 'var(--color-chart-2)')
  const cur = active !== null ? data[active] : null
  const tipText = (d: BarDatum) => `${d.label}: ${d.value == null ? t('not reported', 'nicht berichtet') : format(d.value)}${d.partial ? t(' (reports still coming in)', ' (Berichte gehen noch ein)') : ''}`
  const pick = (clientX: number, el: SVGSVGElement) => {
    setViaKey(false)
    const px = clientX - el.getBoundingClientRect().left
    const i = Math.floor((px - L) / band)
    setActive(i >= 0 && i < data.length ? i : null)
  }
  const ax = active !== null ? cx(active) : 0

  return (
    <figure className={cn('min-w-0', className)} aria-labelledby={`${id}-cap`}>
      <figcaption id={`${id}-cap`} className="flex items-baseline justify-between gap-2">
        <span className="text-sm font-medium">{title}</span>
        {/* the unit once: not again when the title already names it */}
        {unit && !title.includes(unit) ? <span className="font-mono text-xs text-muted-foreground">{unit}</span> : null}
      </figcaption>
      <div ref={wrap} className="relative mt-2">
        <svg
          width={W}
          height={H}
          viewBox={`0 0 ${W} ${H}`}
          className="block touch-pan-y rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          role="img"
          tabIndex={0}
          aria-label={`${title}${unit && !title.includes(unit) ? ` (${unit})` : ''}. ${present.length ? `${t('Latest', 'Zuletzt')} ${tipText(data[lastIdx])}.` : ''} ${t('Use the left and right arrow keys to read each period.', 'Mit den Pfeiltasten links und rechts lässt sich jede Periode lesen.')}`}
          onPointerMove={(e) => pick(e.clientX, e.currentTarget)}
          onPointerDown={(e) => pick(e.clientX, e.currentTarget)}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setActive(null) }}
          onBlur={() => setActive(null)}
          onKeyDown={(e) => {
            const last = data.length - 1
            if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) { e.preventDefault(); setViaKey(true) }
            if (e.key === 'ArrowLeft') setActive((v) => Math.max(0, (v ?? last + 1) - 1))
            if (e.key === 'ArrowRight') setActive((v) => (v === null ? 0 : Math.min(last, v + 1)))
            if (e.key === 'Home') setActive(0)
            if (e.key === 'End') setActive(last)
            if (e.key === 'Escape') setActive(null)
          }}
        >
          <g aria-hidden="true">
            {ticks.map((v) => (
              <g key={v}>
                <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} className={v === 0 ? 'stroke-border-strong' : 'stroke-border'} strokeWidth={1} shapeRendering="crispEdges" />
                <text x={L - 6} y={y(v) + 3.5} textAnchor="end" className="fill-muted-foreground font-mono text-[11px]">{axisFmt(v)}</text>
              </g>
            ))}
            {active !== null && <rect x={L + band * active} y={T - 4} width={band} height={H - T - B + 4} className="fill-muted" rx={4} />}
            {data.map((d, i) => d.value == null ? null : (
              <path key={d.label} d={barPath(cx(i) - bw / 2, bw, y(0), y(d.value) === y(0) ? y(0) - 1 : y(d.value))} fill={fill(d, i)} fillOpacity={d.partial ? 0.4 : undefined} />
            ))}
            {data.map((d, i) => d.value != null && labelled.has(i) && (
              <text key={`v${d.label}`} x={cx(i)} y={d.value >= 0 ? y(d.value) - 5 : y(d.value) + 13} textAnchor={i === data.length - 1 && band < 60 ? 'end' : 'middle'}
                className="fill-foreground font-mono text-[11px]">{format(d.value)}</text>
            ))}
            {data.map((d, i) => xLabelled(i) && (
              <text key={`x${d.label}`} x={xAt(i)} y={H - 6} textAnchor={xAnchor(i)} className="fill-muted-foreground font-mono text-[11px]">{d.label}</text>
            ))}
          </g>
        </svg>
        {cur && (
          <div aria-hidden="true" className="pointer-events-none absolute top-0 z-10 whitespace-nowrap rounded-md border bg-popover px-2 py-1 text-xs shadow-pop"
            style={ax > W * 0.6 ? { right: W - ax + bw / 2 + 6 } : { left: ax + bw / 2 + 6 }}>
            <span className="text-muted-foreground">{cur.label}</span> <span className="font-mono">{cur.value == null ? t('not reported', 'nicht berichtet') : format(cur.value)}</span>
          </div>
        )}
        <p className="sr-only" aria-live="polite" aria-atomic="true">{viaKey && cur ? tipText(cur) : ''}</p>
      </div>
      <button type="button" className="mt-1 inline-flex min-h-6 items-center text-xs text-link hover:underline" aria-expanded={showData} aria-controls={`${id}-data`} onClick={() => setShowData((s) => !s)}>
        {showData ? t('Hide data', 'Daten ausblenden') : t('Show data', 'Daten anzeigen')}
      </button>
      {showData && (
        <div id={`${id}-data`} className="mt-1 overflow-x-auto rounded-md border">
          <table className="w-full text-sm">
            <caption className="sr-only">{title}{unit ? ` (${unit})` : ''}</caption>
            <thead className="bg-muted"><tr><th scope="col" className="px-3 py-1.5 text-left font-medium">{t('Period', 'Periode')}</th><th scope="col" className="px-3 py-1.5 text-right font-medium">{t('Value', 'Wert')}{unit ? ` (${unit})` : ''}</th></tr></thead>
            <tbody>
              {data.map((d) => (
                <tr key={d.label} className="border-t"><th scope="row" className="px-3 py-1 text-left font-mono font-normal">{d.label}</th><td className="px-3 py-1 text-right font-mono">{d.value == null ? t('not reported', 'nicht berichtet') : format(d.value)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  )
}
