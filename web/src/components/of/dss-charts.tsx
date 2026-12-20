/* Decision-support visuals. Colours: the validated chart tokens of the fair-value chart (chart-1 for the
   model line, chart-2 neutral for daily returns, chart-neg for VaR exceedances, always with an icon/label). */
import { useMemo, useState } from 'react'
import { TriangleAlert } from 'lucide-react'

import { type BacktestPoint, pct, type SentimentItem } from '#/lib/dss-api'
import { niceTicks, useChartWidth } from './multi-line-chart'
import { fixed } from '#/lib/format'
import { numLocale, useT } from '#/lib/i18n'

/** Half-circle meter for the total score (0–100). Text carries the value; the arc is decoration with role="img". */
export function ScoreGauge({ score, band, label }: { score: number | null; band: string | null; label: string }) {
  const t = useT()
  const r = 80
  const v = score == null ? 0 : Math.max(0, Math.min(100, score))
  const a = Math.PI * (1 - v / 100)
  const x = 100 + r * Math.cos(a)
  const y = 100 - r * Math.sin(a)
  return (
    <figure className="flex flex-col items-center">
      <svg viewBox="0 0 200 112" className="w-full max-w-[240px]" role="img" aria-label={`${label}: ${score == null ? t('not available', 'nicht verfügbar') : t(`${score.toFixed(0)} of 100, ${band}`, `${score.toFixed(0)} von 100, ${band}`)}`}>
        <path d="M20 100 A80 80 0 0 1 180 100" fill="none" className="stroke-muted" strokeWidth="14" strokeLinecap="round" />
        {score != null && v > 0 && (
          <path d={`M20 100 A80 80 0 0 1 ${x.toFixed(2)} ${y.toFixed(2)}`} fill="none" className="stroke-chart-1" strokeWidth="14" strokeLinecap="round" />
        )}
        {[50, 70].map((t) => {
          const ta = Math.PI * (1 - t / 100)
          return <line key={t} x1={100 + 66 * Math.cos(ta)} y1={100 - 66 * Math.sin(ta)} x2={100 + 94 * Math.cos(ta)} y2={100 - 94 * Math.sin(ta)} className="stroke-background" strokeWidth="2" />
        })}
        <text x="100" y="92" textAnchor="middle" className="fill-foreground font-mono text-[28px] font-semibold">{score == null ? '—' : score.toFixed(0)}</text>
        <text x="100" y="108" textAnchor="middle" className="fill-muted-foreground text-[10px]">{t('of 100', 'von 100')}</text>
      </svg>
      <figcaption className="text-sm text-muted-foreground">{label}{band ? ` · ${band}` : ''}</figcaption>
    </figure>
  )
}

/** Horizontal 0–100 meter used in each category card. */
export function ScoreBar({ score, label }: { score: number | null; label: string }) {
  const t = useT()
  return (
    <div role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={score ?? 0} aria-valuetext={score == null ? t('no data', 'keine Daten') : t(`${score.toFixed(0)} of 100`, `${score.toFixed(0)} von 100`)}
      className="h-2 w-full overflow-hidden rounded-full bg-muted">
      {score != null && <div className="h-full rounded-full bg-chart-1" style={{ width: `${Math.max(2, score)}%` }} />}
    </div>
  )
}

const H = 260
const M = { l: 48, r: 12, t: 12, b: 28 }

/** Daily returns over the backtest window with the 99% one-day VaR of the EGARCH model (line) and the parametric
 *  comparison (dashed). Days whose loss exceeded the EGARCH VaR are marked. One y-axis (daily return, %). */
export function VarBacktestChart({ series }: { series: BacktestPoint[] }) {
  const t = useT()
  const [hover, setHover] = useState<number | null>(null)
  const [viaKey, setViaKey] = useState(false)
  const [showTable, setShowTable] = useState(false)
  const [wrap, W] = useChartWidth<HTMLDivElement>(720)
  const n = series.length
  const { ymin, ymax } = useMemo(() => {
    const lo = Math.min(...series.map((p) => Math.min(p.return, -p.var99_egarch, -p.var99_parametric)))
    const hi = Math.max(...series.map((p) => p.return))
    // the data's own range (losses run deeper than gains), not a symmetric ±max that leaves an empty band on top
    return { ymin: Math.min(lo, 0) * 1.08, ymax: Math.max(hi, 0) * 1.08 }
  }, [series])
  if (!n) return null
  const xs = (i: number) => M.l + (i / Math.max(1, n - 1)) * (W - M.l - M.r)
  const ys = (v: number) => M.t + ((ymax - v) / (ymax - ymin)) * (H - M.t - M.b)
  const line = (f: (p: BacktestPoint) => number) => series.map((p, i) => `${i ? 'L' : 'M'}${xs(i).toFixed(1)} ${ys(f(p)).toFixed(1)}`).join('')
  const ticks = niceTicks(ymin, ymax, 4).filter((t) => t > ymin && t < ymax)
  const exceed = series.map((p, i) => ({ p, i })).filter((d) => d.p.exceed)
  // month starts from the data, thinned so labels keep at least 64px between them
  const months: { i: number; d: string }[] = []
  series.forEach((p, i) => {
    if (i > 0 && p.date.slice(0, 7) === series[i - 1].date.slice(0, 7)) return
    if (months.length && xs(i) - xs(months[months.length - 1].i) < 64) return
    months.push({ i, d: p.date })
  })
  const pick = (clientX: number, el: SVGSVGElement) => {
    setViaKey(false)
    const x = clientX - el.getBoundingClientRect().left
    setHover(Math.max(0, Math.min(n - 1, Math.round(((x - M.l) / (W - M.l - M.r)) * (n - 1)))))
  }
  const h = hover != null ? series[hover] : null
  const hx = hover != null ? xs(hover) : 0

  return (
    <figure className="space-y-2">
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-muted-foreground" aria-label={t('Legend', 'Legende')}>
        <li className="flex items-center gap-1.5"><span className="inline-block h-3 w-[3px] rounded-sm bg-chart-2" aria-hidden="true" />{t('Daily return', 'Tagesrendite')}</li>
        <li className="flex items-center gap-1.5"><span className="inline-block h-[2px] w-4 bg-chart-1" aria-hidden="true" />{t('EGARCH 99% VaR', 'EGARCH-VaR 99 %')}</li>
        <li className="flex items-center gap-1.5"><span className="inline-block w-4 border-t-2 border-dashed border-muted-foreground" aria-hidden="true" />{t('Parametric 99% VaR', 'Parametrischer VaR 99 %')}</li>
        <li className="flex items-center gap-1.5"><span className="inline-block size-2.5 rounded-full bg-chart-neg ring-2 ring-background" aria-hidden="true" />{t('Loss beyond EGARCH VaR', 'Verlust über EGARCH-VaR')} ({exceed.length})</li>
      </ul>
      <div ref={wrap} className="relative">
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block touch-pan-y rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring" role="img" tabIndex={0}
          aria-label={t(`Daily returns and 99% Value-at-Risk over ${n} trading days, ${exceed.length} exceedances. Use arrow keys to read days.`, `Tagesrenditen und 99-%-Value-at-Risk über ${n} Handelstage, ${exceed.length} Überschreitungen. Mit den Pfeiltasten lassen sich einzelne Tage ablesen.`)}
          onPointerMove={(e) => pick(e.clientX, e.currentTarget)} onPointerDown={(e) => pick(e.clientX, e.currentTarget)} onPointerLeave={(e) => { if (e.pointerType === 'mouse') setHover(null) }} onBlur={() => setHover(null)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
              e.preventDefault()
              setViaKey(true)
              setHover((v) => Math.max(0, Math.min(n - 1, (v ?? n - 1) + (e.key === 'ArrowRight' ? 1 : -1) * (e.shiftKey ? 20 : 1))))
            } else if (e.key === 'Escape') setHover(null)
          }}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={M.l} x2={W - M.r} y1={ys(t)} y2={ys(t)} className={t === 0 ? 'stroke-border-strong' : 'stroke-border'} strokeWidth="1" />
              <text x={M.l - 6} y={ys(t) + 3.5} textAnchor="end" className="fill-muted-foreground font-mono text-[11px]">{(t * 100).toLocaleString(numLocale(), { maximumFractionDigits: 1 })}%</text>
            </g>
          ))}
          {months.map((m) => <text key={m.i} x={xs(m.i)} y={H - 8} textAnchor="middle" className="fill-muted-foreground font-mono text-[11px]">{new Date(`${m.d.slice(0, 7)}-01T00:00:00Z`).toLocaleString(numLocale(), { month: 'short', year: '2-digit', timeZone: 'UTC' })}</text>)}
          {series.map((p, i) => (
            <line key={p.date} x1={xs(i)} x2={xs(i)} y1={ys(0)} y2={ys(p.return)} className="stroke-chart-2" strokeWidth="1.5" strokeLinecap="round" />
          ))}
          <path d={line((p) => -p.var99_parametric)} fill="none" className="stroke-muted-foreground" strokeWidth="1.5" strokeDasharray="4 3" />
          <path d={line((p) => -p.var99_egarch)} fill="none" className="stroke-chart-1" strokeWidth="2" strokeLinejoin="round" />
          {exceed.map(({ p, i }) => <circle key={p.date} cx={xs(i)} cy={ys(p.return)} r="4.5" className="fill-chart-neg stroke-background" strokeWidth="2" />)}
          {h && hover != null && <line x1={hx} x2={hx} y1={M.t} y2={H - M.b} className="stroke-foreground" strokeWidth="1" strokeOpacity="0.4" />}
        </svg>
        {h && hover != null && (
          <div className="pointer-events-none absolute top-2 z-10 rounded-md border bg-popover px-3 py-2 text-xs shadow-md"
            style={hx > W * 0.6 ? { right: W - hx + 8 } : { left: hx + 8 }} aria-hidden="true">
            <p className="font-mono font-medium">{h.date}</p>
            <p>{t('Return', 'Rendite')} <span className="font-mono">{pct(h.return, 2)}</span></p>
            <p>{t('EGARCH VaR 99%', 'EGARCH-VaR 99 %')} <span className="font-mono">−{pct(h.var99_egarch, 2)}</span></p>
            <p>{t('Parametric VaR 99%', 'Parametrischer VaR 99 %')} <span className="font-mono">−{pct(h.var99_parametric, 2)}</span></p>
            {h.exceed && <p className="flex items-center gap-1 font-medium"><TriangleAlert className="size-3.5 shrink-0 text-warning" aria-hidden="true" />{t('Loss exceeded the EGARCH VaR', 'Verlust überschritt den EGARCH-VaR')}</p>}
          </div>
        )}
        <p className="sr-only" aria-live="polite" aria-atomic="true">
          {viaKey && h ? `${h.date}: ${t('return', 'Rendite')} ${pct(h.return, 2)}, EGARCH-VaR −${pct(h.var99_egarch, 2)}${h.exceed ? t(', loss exceeded the VaR', ', Verlust überschritt den VaR') : ''}` : ''}
        </p>
      </div>
      <figcaption className="text-xs text-muted-foreground">
        {t('Out-of-sample backtest: model parameters estimated on the data before the window, then held fixed.', 'Out-of-Sample-Backtest: Modellparameter auf den Daten vor dem Zeitfenster geschätzt, danach unverändert.')}{' '}
        <button type="button" className="inline-flex min-h-6 items-center text-link hover:underline" onClick={() => setShowTable((v) => !v)} aria-expanded={showTable}>{showTable ? t('Hide data', 'Daten ausblenden') : t('Show data', 'Daten anzeigen')}</button>
      </figcaption>
      {showTable && (
        <div className="max-h-72 overflow-auto rounded-md border" tabIndex={0} role="region" aria-label={t('Backtest data', 'Backtest-Daten')}>
          <table className="w-full text-xs">
            <thead className="sticky top-0 bg-muted"><tr><th className="px-2 py-1 text-left">{t('Date', 'Datum')}</th><th className="px-2 py-1 text-right">{t('Return', 'Rendite')}</th><th className="px-2 py-1 text-right">{t('EGARCH VaR 99%', 'EGARCH-VaR 99 %')}</th><th className="px-2 py-1 text-right">{t('Parametric VaR 99%', 'Parametrischer VaR 99 %')}</th><th className="px-2 py-1 text-left">{t('Exceeded', 'Überschritten')}</th></tr></thead>
            <tbody className="divide-y font-mono">
              {series.map((p) => <tr key={p.date} className="[content-visibility:auto] [contain-intrinsic-size:auto_25px]"><td className="px-2 py-1">{p.date}</td><td className="px-2 py-1 text-right">{pct(p.return, 2)}</td><td className="px-2 py-1 text-right">{pct(p.var99_egarch, 2)}</td><td className="px-2 py-1 text-right">{pct(p.var99_parametric, 2)}</td><td className="px-2 py-1">{p.exceed ? t('yes', 'ja') : ''}</td></tr>)}
            </tbody>
          </table>
        </div>
      )}
    </figure>
  )
}

/** Headlines placed on a −1 … +1 sentiment axis (position encodes the score; one neutral colour). */
export function SentimentStrip({ items, score }: { items: SentimentItem[]; score: number | null }) {
  const t = useT()
  const [hover, setHover] = useState<number | null>(null)
  const x = (s: number) => 4 + ((s + 1) / 2) * 92
  return (
    <figure className="space-y-2">
      <div className="relative h-14" role="group" aria-label={t(`Sentiment of ${items.length} headlines on a scale from −1 (negative) to +1 (positive); weighted mean ${score == null ? 'not available' : fixed(score, 2)}`, `Stimmung von ${items.length} Schlagzeilen auf einer Skala von −1 (negativ) bis +1 (positiv); gewichteter Mittelwert ${score == null ? 'nicht verfügbar' : fixed(score, 2)}`)}>
        <div className="absolute inset-x-[4%] top-7 h-px bg-border-strong" />
        <div className="absolute top-5 h-4 w-px bg-border-strong" style={{ left: '50%' }} />
        {items.map((it, i) => (
          // 24px hit target around a 12px dot
          <button key={i} type="button" aria-label={`${it.title}: ${fixed(it.score, 2)}`}
            className="group absolute flex size-6 -translate-x-1/2 items-center justify-center rounded-full focus-visible:outline-2 focus-visible:outline-ring"
            style={{ left: `${x(it.score)}%`, top: `${16 + ((i % 3) - 1) * 6}px` }}
            onPointerEnter={() => setHover(i)} onPointerDown={() => setHover(i)} onPointerLeave={(e) => { if (e.pointerType === 'mouse') setHover(null) }} onFocus={() => setHover(i)} onBlur={() => setHover(null)}>
            <span aria-hidden="true" className="size-3 rounded-full bg-chart-2 ring-2 ring-background group-hover:bg-chart-1 group-focus-visible:bg-chart-1" />
          </button>
        ))}
        {score != null && <div className="absolute top-1 -translate-x-1/2 font-mono text-xs" style={{ left: `${x(score)}%` }}>▼ {fixed(score, 2)}</div>}
        <span className="absolute bottom-0 left-0 text-[11px] text-muted-foreground">{t('−1 negative', '−1 negativ')}</span>
        <span className="absolute bottom-0 right-0 text-[11px] text-muted-foreground">{t('positive +1', 'positiv +1')}</span>
      </div>
      {hover != null && items[hover] && <p className="text-xs" aria-hidden="true"><span className="font-mono">{fixed(items[hover].score, 2)}</span> · {items[hover].title}</p>}
    </figure>
  )
}
