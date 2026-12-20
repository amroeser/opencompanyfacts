/* Trend radar: rising themes as numbered dots.
   - distance from the centre: how widely a theme is named (the centre is "everyone names it"); the rings are fixed
     shares of the companies (given by the server) or, without them, the thirds of the themes in view
   - slice: what the theme is about (a segment), or where it rises most (a sector, or a group inside a sector)
   - a faint trail runs from where the theme stood at the start of the window, so the movement inward is visible
   The number on a dot is its rank in the list next to it; a filled dot is a significant rise, an open dashed one a rise
   not yet beyond chance; colour never carries meaning alone. Pointer, touch and keyboard
   (arrow keys, Enter, Escape) read the same values; the list is the accessible twin. Dots glide when the view changes;
   with reduced motion they move without travelling and the entrance is a plain fade. */
import { useCallback, useId, useMemo, useState } from 'react'

import { frac } from '#/lib/format'
import { useT, type T } from '#/lib/i18n'
import { pts, type Stage, type Trend } from '#/lib/trends-api'
import { cn } from '#/lib/utils'
import { useChartWidth } from '#/lib/use-chart-width'

/** English stage names (kept for pages that read them directly); stageLabel(t) gives them in the site language. */
export const STAGE_LABEL: Record<Stage, string> = { established: 'Established', growing: 'Growing', emerging: 'Emerging', fading: 'Fading' }
export const stageLabel = (t: T): Record<Stage, string> => ({
  established: t('Established', 'Etabliert'), growing: t('Growing', 'Wachsend'), emerging: t('Emerging', 'Aufkommend'), fading: t('Fading', 'Abklingend'),
})
const DOT = 11
const INNER = 0.13                                   // hole in the middle, as a share of the radius

interface Placed { t: Trend; rank: number; x: number; y: number; gx: number | null; gy: number | null; slice: number }
interface Slice { name: string; scope: string | null; a0: number; a1: number }

/** What a slice groups: by default where the theme rises most (an industry); the page can group by megatrend instead. */
export type SliceBy = (t: Trend) => { name: string; key: string | null }
/** A slice's key letter (A, B, …): ties a slice to its name in the key on narrow screens. Pure. */
const sliceKey = (i: number) => String.fromCharCode(65 + (i % 26))
const byIndustry = (tx: T): SliceBy => (t) => ({ name: t.strongest_in?.name ?? tx('Across the board', 'Branchenübergreifend'), key: t.strongest_in?.scope ?? null })

/** Radius for a share: square-root scale, the most widely named theme in view sits next to the centre. Pure. */
const radius = (share: number, max: number, R: number) => R * (INNER + (1 - INNER) * (1 - Math.sqrt(Math.min(1, share / (max || 1)))))

function layout(themes: Trend[], year: number | null, R: number, by: SliceBy, order?: string[], thresholds?: { growing: number; established: number }) {
  const sliceOf = (t: Trend) => by(t).name
  const count = new Map<string, number>()
  for (const t of themes) count.set(sliceOf(t), (count.get(sliceOf(t)) ?? 0) + 1)
  const pos = (n: string) => { const i = order?.indexOf(n) ?? -1; return i < 0 ? 99 : i }
  const names = [...count.keys()].sort((a, b) => pos(a) - pos(b) || (count.get(b) ?? 0) - (count.get(a) ?? 0) || a.localeCompare(b))
  const step = (2 * Math.PI) / Math.max(1, names.length)
  const slices: Slice[] = names.map((name, i) => ({
    name, scope: (() => { const t = themes.find((u) => sliceOf(u) === name); return t ? by(t).key : null })(),
    a0: -Math.PI / 2 + i * step, a1: -Math.PI / 2 + (i + 1) * step,
  }))
  const max = Math.max(...themes.map((t) => t.share ?? 0), 0.01)
  const placed: (Placed & { a0: number; a1: number })[] = []
  themes.forEach((t, rank) => {
    const si = names.indexOf(sliceOf(t))
    const { a0, a1 } = slices[si]
    const peers = themes.filter((u) => sliceOf(u) === sliceOf(t))
    const k = peers.indexOf(t)
    const a = a0 + ((k + 0.5) / peers.length) * (a1 - a0)
    const r = radius(t.share ?? 0, max, R)
    // at the start of the window, among the same companies (the panel), so the trail shows the change and not a change in coverage
    const prev = year ? t.series.find((s) => s.year === year - 1) : undefined
    const pr = t.panel && t.panel_before != null ? radius(t.panel_before / t.panel, max, R) : prev?.base ? radius(prev.companies / prev.base, max, R) : null
    placed.push({ t, rank: rank + 1, x: r * Math.cos(a), y: r * Math.sin(a), gx: pr, gy: null, slice: si, a0, a1 })
  })
  for (let it = 0; it < 120; it++) {               // push overlapping dots apart, inside their slice
    let moved = false
    for (let i = 0; i < placed.length; i++) {
      for (let j = i + 1; j < placed.length; j++) {
        const p = placed[i], q = placed[j]
        const dx = q.x - p.x, dy = q.y - p.y
        const d = Math.hypot(dx, dy) || 0.01
        const min = DOT * 2 + 3
        if (d < min) {
          const push = (min - d) / 2
          p.x -= (dx / d) * push; p.y -= (dy / d) * push
          q.x += (dx / d) * push; q.y += (dy / d) * push
          moved = true
        }
      }
    }
    for (const p of placed) {
      let a = Math.atan2(p.y, p.x)
      while (a < p.a0) a += 2 * Math.PI
      while (a > p.a0 + 2 * Math.PI) a -= 2 * Math.PI
      const r = Math.min(R - DOT, Math.max(R * INNER + DOT, Math.hypot(p.x, p.y)))
      const pad = Math.min((p.a1 - p.a0) / 2, (DOT + 2) / r)
      a = Math.min(p.a1 - pad, Math.max(p.a0 + pad, a))
      p.x = r * Math.cos(a); p.y = r * Math.sin(a)
    }
    if (!moved) break
  }
  for (const p of placed) {                          // the trail starts at last year's distance on the same bearing
    if (p.gx === null) continue
    const a = Math.atan2(p.y, p.x)
    const r = Math.min(R, p.gx)
    p.gx = r * Math.cos(a); p.gy = r * Math.sin(a)
  }
  // ring radii: the share where established and growing begin (thirds of the themes in view)
  const minOf = (s: Stage) => Math.min(...themes.filter((t) => t.stage === s).map((t) => t.share ?? 1), 1)
  const at = (s: 'growing' | 'established') => thresholds ? radius(thresholds[s], max, R) : radius(minOf(s), max, R) + DOT + 2
  const rings = [
    { stage: 'established' as Stage, r: themes.some((t) => t.stage === 'established') ? at('established') : null },
    { stage: 'growing' as Stage, r: themes.some((t) => t.stage === 'growing') ? at('growing') : null },
    { stage: 'emerging' as Stage, r: R },
  ]
  return { placed, slices, rings }
}

export function TrendRadar({ themes, year, active, onActive, onOpen, onSlice, query, caption, sliceBy: sliceByProp, phaseOf, order, thresholds }: {
  sliceBy?: SliceBy
  /** slice names in this order (e.g. the segments), the rest after them */
  order?: string[]
  /** shares of the companies where the growing and the established ring begin */
  thresholds?: { growing: number; established: number }
  /** the theme's phase on the attention cycle, when known (from research and news) */
  phaseOf?: (id: number) => string | undefined
  themes: Trend[]
  year: number | null
  active: number | null
  onActive: (id: number | null) => void
  onOpen: (id: number) => void
  /** open a slice (its scope); omitted when the slices cannot be opened */
  onSlice?: (scope: string) => void
  /** themes whose label or phrases contain this light up, the others step back */
  query?: string
  caption: string
}) {
  const tx = useT()
  const stages = stageLabel(tx)
  const industry = useMemo(() => byIndustry(tx), [tx])
  const sliceBy = sliceByProp ?? industry
  const id = useId()
  const [wrap, W] = useChartWidth<HTMLDivElement>(560, 280)
  const [viaKey, setViaKey] = useState(false)
  const [hotSlice, setHotSlice] = useState<number | null>(null)
  const [tipH, setTipH] = useState(160)
  const tipRef = useCallback((el: HTMLDivElement | null) => { if (el) setTipH(el.offsetHeight) }, [])
  const S = Math.min(W, 640)
  const narrow = S < 440
  const M = narrow ? 30 : 70
  const R = S / 2 - M
  const { placed, slices, rings } = useMemo(() => layout(themes, year, R, sliceBy, order, thresholds), [themes, year, R, sliceBy, order, thresholds])
  const cur = placed.find((p) => p.t.id === active) ?? null
  const idx = cur ? placed.indexOf(cur) : -1
  const q = query?.trim().toLowerCase() ?? ''
  const hit = (t: Trend) => !q || t.label.toLowerCase().includes(q) || t.phrases.some((p) => p.includes(q))
  const hits = q ? placed.filter((p) => hit(p.t)).length : null

  const key = (e: React.KeyboardEvent) => {
    if (!placed.length) return
    const next = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? idx + 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? idx - 1
      : e.key === 'Home' ? 0 : e.key === 'End' ? placed.length - 1 : null
    if (next !== null) {
      e.preventDefault()
      setViaKey(true)
      onActive(placed[(next + placed.length) % placed.length].t.id)
    } else if ((e.key === 'Enter' || e.key === ' ') && cur) {
      e.preventDefault()
      onOpen(cur.t.id)
    } else if (e.key === 'Escape') onActive(null)
  }
  const wedge = (s: Slice) => {
    const r0 = R * INNER
    const large = s.a1 - s.a0 > Math.PI ? 1 : 0
    return `M${r0 * Math.cos(s.a0)},${r0 * Math.sin(s.a0)}L${R * Math.cos(s.a0)},${R * Math.sin(s.a0)}A${R},${R} 0 ${large} 1 ${R * Math.cos(s.a1)},${R * Math.sin(s.a1)}L${r0 * Math.cos(s.a1)},${r0 * Math.sin(s.a1)}A${r0},${r0} 0 ${large} 0 ${r0 * Math.cos(s.a0)},${r0 * Math.sin(s.a0)}Z`
  }
  const focusSlice = cur ? cur.slice : hotSlice
  const c = S / 2
  return (
    <figure className="m-0">
      <div ref={wrap} className="relative mx-auto w-full" style={{ maxWidth: 640 }}>
        <svg
          key={`${themes.length}-${year}`}                // a new view replays the entrance
          width={S} height={S} viewBox={`0 0 ${S} ${S}`} role="group" tabIndex={0} aria-labelledby={`${id}-c`}
          aria-describedby={`${id}-k`} onKeyDown={key} onBlur={() => setViaKey(false)}
          className="mx-auto block touch-pan-y select-none overflow-visible rounded-lg outline-none focus-visible:ring-2 focus-visible:ring-ring"
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') { onActive(null); setHotSlice(null) } }}
        >
          <defs>
            <radialGradient id={`${id}-bg`}>
              <stop offset="0%" stopColor="var(--color-chart-1)" stopOpacity={0.14} />
              <stop offset="55%" stopColor="var(--color-chart-1)" stopOpacity={0.05} />
              <stop offset="100%" stopColor="var(--color-chart-1)" stopOpacity={0} />
            </radialGradient>
            <linearGradient id={`${id}-sw`} x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stopColor="var(--color-chart-1)" stopOpacity={0} />
              <stop offset="100%" stopColor="var(--color-chart-1)" stopOpacity={0.22} />
            </linearGradient>
          </defs>
          <g transform={`translate(${c},${c})`}>
            <circle r={R} fill={`url(#${id}-bg)`} />
            {slices.map((s, i) => (
              <path key={s.name} d={wedge(s)} className={cn('transition-[fill-opacity] duration-200', onSlice && s.scope && 'cursor-zoom-in')}
                fill="var(--color-chart-1)" fillOpacity={focusSlice === i ? 0.07 : 0}
                onPointerEnter={(e) => { if (e.pointerType === 'mouse') setHotSlice(i) }}
                onClick={() => { if (onSlice && s.scope) onSlice(s.scope) }} />
            ))}
            {rings.map((g) => g.r !== null && (
              <circle key={g.stage} r={g.r} fill="none" stroke="var(--color-border-strong)" strokeOpacity={0.9}
                strokeDasharray={g.stage === 'emerging' ? undefined : '2 5'} className="pointer-events-none" />
            ))}
            <circle r={R * INNER} fill="var(--background)" stroke="var(--border)" className="pointer-events-none" />
            {slices.length > 1 && slices.map((s) => (
              <line key={s.name} x1={R * INNER * Math.cos(s.a0)} y1={R * INNER * Math.sin(s.a0)} x2={R * Math.cos(s.a0)} y2={R * Math.sin(s.a0)}
                stroke="var(--border)" className="pointer-events-none" />
            ))}
            {rings.map((g, i) => {
              if (g.r === null) return null
              const inner = i === 0 ? R * INNER : rings.slice(0, i).reverse().find((x) => x.r !== null)?.r ?? R * INNER
              return <text key={g.stage} x={4} y={-(inner + g.r) / 2} dy="0.35em" className="pointer-events-none fill-muted-foreground text-[11px]" aria-hidden="true"
                stroke="var(--background)" strokeWidth={3} strokeLinejoin="round" paintOrder="stroke">{stages[g.stage]}</text>
            })}
            {/* one sweep of the radar beam when a view appears */}
            <path d={`M0,0L${R},0A${R},${R} 0 0 1 ${R * Math.cos(0.5)},${R * Math.sin(0.5)}Z`} fill={`url(#${id}-sw)`}
              className="radar-sweep pointer-events-none" aria-hidden="true" />
            {slices.map((s, i) => {
              const a = (s.a0 + s.a1) / 2
              const x = (R + 10) * Math.cos(a), y = (R + 10) * Math.sin(a)
              const anchor = Math.abs(Math.cos(a)) < 0.25 ? 'middle' : Math.cos(a) > 0 ? 'start' : 'end'
              const words = s.name.split(' ')
              const two = !narrow && s.name.length > 14 && words.length > 1
              // narrow: the slice's letter at the edge, its name in the key below the chart
              const lines = narrow ? [sliceKey(i)] : two ? [words.slice(0, Math.ceil(words.length / 2)).join(' '), words.slice(Math.ceil(words.length / 2)).join(' ')] : [s.name]
              const dy = Math.sin(a) > 0.25 ? 10 : Math.sin(a) < -0.25 ? -4 - (lines.length - 1) * 13 : 4 - (lines.length - 1) * 6
              return (
                <text key={s.name} x={x} y={y + dy} textAnchor={anchor} aria-hidden="true"
                  className={cn('text-[11px] transition-colors', focusSlice === i ? 'fill-foreground font-medium' : 'fill-muted-foreground')}>
                  {lines.map((l, k) => <tspan key={l} x={x} dy={k ? 13 : 0}>{l}</tspan>)}
                </text>
              )
            })}
            {placed.map((p) => p.gx !== null && p.gy !== null && Math.hypot(p.gx - p.x, p.gy - p.y) > DOT && (
              <g key={`g${p.t.id}`} className="pointer-events-none" opacity={active === p.t.id ? 0.9 : focusSlice === p.slice || active === null ? 0.35 : 0.12}>
                <line x1={p.gx} y1={p.gy} x2={p.x} y2={p.y} stroke="var(--color-chart-1)" strokeWidth={1.5} strokeDasharray="1 3" strokeLinecap="round" />
                <circle cx={p.gx} cy={p.gy} r={2.5} fill="var(--color-chart-1)" />
              </g>
            ))}
            {placed.map((p) => {
              const on = p.t.id === active
              const dim = (active !== null && !on) || (q !== '' && !hit(p.t)) || (active === null && hotSlice !== null && hotSlice !== p.slice)
              const ring = Math.max(0, ['established', 'growing', 'emerging'].indexOf(p.t.stage))
              return (
                <g key={p.t.id} style={{ transform: `translate(${p.x}px, ${p.y}px)` }}
                  className="cursor-pointer transition-[transform,opacity] duration-500 ease-[cubic-bezier(0.2,0.8,0.2,1)]"
                  opacity={dim ? 0.28 : 1}
                  onPointerEnter={(e) => { if (e.pointerType === 'mouse') { setViaKey(false); onActive(p.t.id) } }}
                  onPointerDown={(e) => { if (e.pointerType !== 'mouse') onActive(p.t.id) }}
                  onClick={() => onOpen(p.t.id)}>
                  <g className="radar-pop" style={{ animationDelay: `${120 + ring * 140 + (p.rank % 7) * 25}ms` }}>
                    <circle r={DOT + 7} fill="transparent" />
                    {on && <circle r={DOT + 7} fill="var(--color-chart-1)" fillOpacity={0.15} className="radar-pulse" />}
                    <circle r={on ? DOT + 2 : DOT} fill={p.t.significant ? 'var(--color-chart-1)' : 'var(--background)'} stroke="var(--color-chart-1)" strokeWidth={2}
                      strokeDasharray={p.t.significant ? undefined : '3 2.5'}
                      className="transition-[r] duration-150" />
                    {(on || (q !== '' && hit(p.t))) && <circle r={DOT + 5} fill="none" stroke="var(--foreground)" strokeWidth={1.5} />}
                    <text textAnchor="middle" dy="0.35em" className={cn('pointer-events-none font-mono text-[10px] font-semibold tabular-nums', p.t.significant ? 'fill-background' : 'fill-foreground')}>{p.rank}</text>
                  </g>
                </g>
              )
            })}
          </g>
        </svg>
        {cur && (
          <div role="presentation"
            className="pointer-events-none absolute z-10 w-72 rounded-lg border bg-popover p-3 text-xs text-popover-foreground shadow-lg animate-in fade-in-0 zoom-in-95 duration-150"
            ref={tipRef}
            style={{
              // beside the dot, on the side with room, never over it
              left: Math.min(Math.max(0, (W - S) / 2 + c + cur.x + (cur.x > 0 ? -18 - 288 : 18)), Math.max(0, W - 288)),
              top: Math.max(0, Math.min(S - tipH, c + cur.y - 24)),
            }}>
            <p className="text-sm font-semibold leading-snug">{cur.rank}. {cur.t.label}</p>
            {cur.t.summary && <p className="mt-1 leading-snug text-foreground/80">{cur.t.summary}</p>}
            <p className="mt-1.5 text-muted-foreground">{tx('Named by', 'Genannt von')} <span className="font-medium text-foreground tabular-nums">{frac(cur.t.share, 0)}</span> · {cur.t.panel_now != null ? tx(`${cur.t.panel_now} of ${cur.t.panel}`, `${cur.t.panel_now} von ${cur.t.panel}`) : tx(`${cur.t.companies} of ${cur.t.base}`, `${cur.t.companies} von ${cur.t.base}`)}</p>
            <p className="text-muted-foreground"><span className="font-medium text-foreground tabular-nums">{pts(cur.t.change)}</span> {tx('since', 'seit')} FY{cur.t.base_year ?? (year ?? 0) - 1}{cur.t.excess !== null && cur.t.change !== null && Math.abs(cur.t.change - cur.t.excess) >= 0.005 ? <>, <span className="tabular-nums text-foreground">{pts(cur.t.excess)}</span> {tx('beyond the general take-up', 'über dem allgemeinen Zuwachs')}</> : null}</p>
            {cur.t.strongest_in && <p className="text-muted-foreground">{tx('Rising most in', 'Am stärksten steigend in')} {cur.t.strongest_in.name}</p>}
            {phaseOf?.(cur.t.id) && <p className="text-muted-foreground">{tx('Research and news:', 'Forschung und Nachrichten:')} {phaseOf(cur.t.id)}</p>}
            {!cur.t.significant && <p className="mt-1 font-medium text-foreground">{tx('Not yet significant: could still be chance', 'Noch nicht signifikant: könnte noch Zufall sein')}</p>}
            <p className="mt-1.5 text-subtle">{viaKey ? tx('Enter to read the passages', 'Enter zeigt die Textstellen') : tx('Click to read the passages', 'Klick zeigt die Textstellen')}</p>
          </div>
        )}
      </div>
      {narrow && slices.length > 0 && (
        <ul className="mt-2 grid grid-cols-2 gap-x-4 gap-y-0.5 text-xs text-muted-foreground" aria-hidden="true">
          {slices.map((s, i) => <li key={s.name} className="truncate"><span className="font-mono font-semibold text-foreground">{sliceKey(i)}</span> {s.name}</li>)}
        </ul>
      )}
      <figcaption id={`${id}-c`} className="mt-3 text-center text-xs text-muted-foreground">{caption}</figcaption>
      <p id={`${id}-k`} className="sr-only">{tx('Arrow keys move between themes, Enter opens the passages that count them, Escape leaves.', 'Pfeiltasten wechseln zwischen Themen, Enter öffnet die zugrunde liegenden Textstellen, Escape verlässt die Grafik.')}</p>
      <p aria-live="polite" className="sr-only">
        {cur && viaKey ? tx(`${cur.rank}. ${cur.t.label}, ${stages[cur.t.stage]}, named by ${frac(cur.t.share, 0)}, ${pts(cur.t.change)} since FY${cur.t.base_year ?? (year ?? 0) - 1}.`, `${cur.rank}. ${cur.t.label}, ${stages[cur.t.stage]}, genannt von ${frac(cur.t.share, 0)}, ${pts(cur.t.change)} seit FY${cur.t.base_year ?? (year ?? 0) - 1}.`) : hits !== null ? tx(`${hits} themes match.`, `${hits} Themen passen.`) : ''}
      </p>
      {onSlice && slices.some((s) => s.scope) && (
        <div className="mt-3 flex flex-wrap justify-center gap-1.5">
          {slices.filter((s) => s.scope).map((s) => (
            <button key={s.name} type="button" onClick={() => s.scope && onSlice(s.scope)}
              onPointerEnter={(e) => { if (e.pointerType === 'mouse') setHotSlice(slices.indexOf(s)) }} onPointerLeave={() => setHotSlice(null)}
              onFocus={() => setHotSlice(slices.indexOf(s))} onBlur={() => setHotSlice(null)}
              className="h-7 rounded-full border px-2.5 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground pointer-coarse:h-9">
              {s.name} <span aria-hidden="true">→</span>
            </button>
          ))}
        </div>
      )}
    </figure>
  )
}
