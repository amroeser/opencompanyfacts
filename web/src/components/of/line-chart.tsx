import { useId, useMemo, useState } from 'react'

import { numLocale, useT } from '#/lib/i18n'

import { niceDomain, useChartWidth } from './multi-line-chart'

/**
 * Small accessible line chart (hand-built SVG, our chart tokens), drawn at the container's real width so the
 * 11px labels never scale. Hover, touch and arrow keys show the exact value; only keyboard moves are announced.
 * Every chart has a caption and a "Show data" table toggle for screen readers and copy-paste.
 */
export function LineChart({
  title, unit, points, height = 180, source, sourceUrl,
}: { title: string; unit: string; points: [string, number][]; height?: number; source?: string; sourceUrl?: string }) {
  const t = useT()
  const [hover, setHover] = useState<number | null>(null)
  const [viaKey, setViaKey] = useState(false)
  const [showData, setShowData] = useState(false)
  const id = useId()
  const [wrap, w] = useChartWidth<HTMLDivElement>(640)
  const pad = { l: 44, r: 12, t: 12, b: 24 }
  const { path, xs, ys, ticks, xt, min, max } = useMemo(() => {
    const vals = points.map((p) => p[1])
    let lo = Math.min(...vals)
    let hi = Math.max(...vals)
    if (lo === hi) { lo -= 1; hi += 1 }
    const ticks = niceDomain(lo, hi, 4)
    const d0 = ticks[0], d1 = ticks[ticks.length - 1]
    const x = (i: number) => pad.l + (i / Math.max(1, points.length - 1)) * (w - pad.l - pad.r)
    const y = (v: number) => pad.t + (1 - (v - d0) / (d1 - d0)) * (height - pad.t - pad.b)
    const xs = points.map((_, i) => x(i))
    const ys = points.map((p) => y(p[1]))
    // x labels at period boundaries taken from the data: each new year, or each new month when the data span
    // fewer than three years. Each label's real extent (~6.7px a character in 11px mono; the first starts at its
    // point, one near the right edge ends there) must keep 8px from the one before, else it is left out
    const years = new Set(points.map(([p]) => p.slice(0, 4))).size
    const year = (p: string) => p.slice(0, years < 3 ? 7 : 4)
    const xt: { i: number; label: string; anchor: 'start' | 'middle' | 'end' }[] = []
    let prevRight = -Infinity
    points.forEach(([p], i) => {
      if (i > 0 && year(p) === year(points[i - 1][0])) return
      const label = year(p)
      const wd = label.length * 6.7
      const anchor = i === 0 ? 'start' : xs[i] + wd / 2 > w - 2 ? 'end' : 'middle'
      const left = anchor === 'start' ? xs[i] : anchor === 'end' ? xs[i] - wd : xs[i] - wd / 2
      if (left < prevRight + 8) return
      prevRight = left + wd
      xt.push({ i, label, anchor })
    })
    return {
      path: xs.map((xv, i) => `${i ? 'L' : 'M'}${xv.toFixed(1)},${ys[i].toFixed(1)}`).join(''),
      xs, ys, ticks: ticks.map((t) => ({ t, y: y(t) })), xt, min: lo, max: hi,
    }
  }, [points, height, w])
  if (points.length === 0) return <p className="text-sm text-muted-foreground">{t(`No data for ${title}.`, `Keine Daten für ${title}.`)}</p>
  const last = points[points.length - 1]
  const fmt = (v: number) => `${v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}${unit === '%' ? '\u00a0%' : ''}`
  const h = hover ?? points.length - 1
  const move = (clientX: number, el: SVGSVGElement) => {
    setViaKey(false)
    const px = clientX - el.getBoundingClientRect().left
    let best = 0
    for (let i = 1; i < xs.length; i++) if (Math.abs(xs[i] - px) < Math.abs(xs[best] - px)) best = i
    setHover(best)
  }

  return (
    <figure className="min-w-0" aria-labelledby={`${id}-cap`}>
      {/* title on one line (full text on hover), the reading on its own line: charts side by side keep one height */}
      <figcaption id={`${id}-cap`} className="truncate text-sm font-medium" title={title}>{title}</figcaption>
      <span className="block font-mono text-sm" aria-hidden="true">{points[h][0]}: {fmt(points[h][1])}</span>
      <div ref={wrap} className="mt-2">
        <svg
          width={w}
          height={height}
          viewBox={`0 0 ${w} ${height}`}
          className="block touch-pan-y rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          role="img"
          aria-label={t(`${title}: latest ${fmt(last[1])} on ${last[0]}, range ${fmt(min)} to ${fmt(max)}. Use the left and right arrow keys to read values.`, `${title}: zuletzt ${fmt(last[1])} am ${last[0]}, Spanne ${fmt(min)} bis ${fmt(max)}. Mit den Pfeiltasten links und rechts lassen sich die Werte ablesen.`)}
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === 'Escape') return setHover(null)
            if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(e.key)) return
            e.preventDefault()
            setViaKey(true)
            if (e.key === 'ArrowLeft') setHover((v) => Math.max(0, (v ?? points.length - 1) - 1))
            if (e.key === 'ArrowRight') setHover((v) => Math.min(points.length - 1, (v ?? points.length - 1) + 1))
            if (e.key === 'Home') setHover(0)
            if (e.key === 'End') setHover(points.length - 1)
          }}
          onBlur={() => setHover(null)}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setHover(null) }}
          onPointerMove={(e) => move(e.clientX, e.currentTarget)}
          onPointerDown={(e) => move(e.clientX, e.currentTarget)}
        >
          {ticks.map(({ t, y }) => (
            <g key={t} aria-hidden="true">
              <line x1={pad.l} x2={w - pad.r} y1={y} y2={y} className={t === 0 ? 'stroke-border-strong' : 'stroke-border'} strokeWidth={1} shapeRendering="crispEdges" />
              <text x={pad.l - 6} y={y + 4} textAnchor="end" className="fill-muted-foreground font-mono text-[11px]">{t.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}</text>
            </g>
          ))}
          {xt.map(({ i, label, anchor }) => (
            <text key={i} x={xs[i]} y={height - 6} textAnchor={anchor} className="fill-muted-foreground font-mono text-[11px]" aria-hidden="true">{label}</text>
          ))}
          <path d={path} fill="none" stroke="var(--color-chart-1)" strokeWidth={2} strokeLinejoin="round" aria-hidden="true" />
          <g aria-hidden="true">
            <line x1={xs[h]} x2={xs[h]} y1={pad.t} y2={height - pad.b} className="stroke-border-strong" />
            <circle cx={xs[h]} cy={ys[h]} r={4} fill="var(--color-chart-1)" className="stroke-background" strokeWidth={2} />
          </g>
        </svg>
        <p className="sr-only" aria-live="polite" aria-atomic="true">{viaKey && hover !== null ? `${points[hover][0]}: ${fmt(points[hover][1])}` : ''}</p>
      </div>
      <div className="mt-1 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        {source ? (
          <span>{t('Source:', 'Quelle:')} {sourceUrl ? <a href={sourceUrl} target="_blank" rel="noopener noreferrer" className="text-link underline">{source}</a> : source}</span>
        ) : <span />}
        <button type="button" className="inline-flex min-h-6 items-center text-link underline" aria-expanded={showData} onClick={() => setShowData((v) => !v)}>
          {showData ? t('Hide data', 'Daten ausblenden') : t('Show data', 'Daten anzeigen')}
        </button>
      </div>
      {showData && (
        <div className="mt-2 max-h-56 overflow-auto overscroll-contain rounded-md border" tabIndex={0} role="region" aria-label={t(`${title} data`, `${title} – Daten`)}>
          <table className="w-full text-sm">
            <caption className="sr-only">{title}</caption>
            <thead><tr><th scope="col" className="px-3 py-1.5 text-left">{t('Period', 'Zeitraum')}</th><th scope="col" className="px-3 py-1.5 text-right">{t('Value', 'Wert')}{unit ? ` (${unit})` : ''}</th></tr></thead>
            {/* every period, newest first; rows off-screen are not laid out (content-visibility), so long daily series stay cheap */}
            <tbody>{[...points].reverse().map(([p, v]) => <tr key={p} className="border-t [content-visibility:auto] [contain-intrinsic-size:auto_29px]"><td className="px-3 py-1 font-mono">{p}</td><td className="px-3 py-1 text-right font-mono">{fmt(v)}</td></tr>)}</tbody>
          </table>
        </div>
      )}
    </figure>
  )
}
