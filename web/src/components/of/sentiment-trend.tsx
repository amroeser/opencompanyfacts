import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { fixed } from '#/lib/format'
import { useT } from '#/lib/i18n'
import { k3 } from '#/lib/k3-api'
import { useChartWidth } from './multi-line-chart'

/** Weekly headline sentiment as small bars around zero (titles only, own lexicon). Hidden when there is no data.
 *  Drawn at the container's real width (no stretched bars); a per-week tooltip for pointer, touch and keyboard. */
export function SentimentTrend({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(k3.sentiment(companyId))
  const [wrap, width] = useChartWidth<HTMLDivElement>(480)
  const [active, setActive] = useState<number | null>(null)
  const [viaKey, setViaKey] = useState(false)
  const weeks = q.data?.weeks ?? []
  if (q.isPending || weeks.length === 0) return null
  const H = 56
  const band = width / weeks.length
  const bw = Math.max(2, Math.min(16, band - 3))
  const avg = weeks.reduce((s, w) => s + w.score * w.headlines, 0) / Math.max(1, weeks.reduce((s, w) => s + w.headlines, 0))
  const label = avg > 0.15 ? t('mostly positive', 'überwiegend positiv') : avg < -0.15 ? t('mostly negative', 'überwiegend negativ') : t('mixed or neutral', 'gemischt oder neutral')
  const text = (i: number) => t(`Week of ${weeks[i].week}: ${fixed(weeks[i].score, 2)} (${weeks[i].headlines} headline${weeks[i].headlines === 1 ? '' : 's'})`, `Woche ab ${weeks[i].week}: ${fixed(weeks[i].score, 2)} (${weeks[i].headlines} ${weeks[i].headlines === 1 ? 'Schlagzeile' : 'Schlagzeilen'})`)
  const pick = (clientX: number, el: SVGSVGElement) => {
    setViaKey(false)
    const i = Math.floor((clientX - el.getBoundingClientRect().left) / band)
    setActive(i >= 0 && i < weeks.length ? i : null)
  }
  const ax = active !== null ? band * active + band / 2 : 0
  return (
    <figure className="rounded-lg border p-4">
      <figcaption className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span className="font-medium">{t(`Headline tone, last ${weeks.length} week${weeks.length === 1 ? '' : 's'}`, `Tenor der Schlagzeilen, ${weeks.length === 1 ? 'letzte Woche' : `letzte ${weeks.length} Wochen`}`)}</span>
        <span className="text-muted-foreground">{label} ({t('average', 'Mittel')} {fixed(avg, 2)} {t('on −1 to 1', 'auf −1 bis 1')})</span>
      </figcaption>
      <div ref={wrap} className="relative mt-3">
        <svg width={width} height={H} viewBox={`0 0 ${width} ${H}`} role="img" tabIndex={0}
          className="block touch-pan-y rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          aria-label={t(`Weekly headline sentiment: ${label}. Use the left and right arrow keys to read each week.`, `Wöchentliche Stimmung der Schlagzeilen: ${label}. Mit den Pfeiltasten links und rechts lässt sich jede Woche lesen.`)}
          onPointerMove={(e) => pick(e.clientX, e.currentTarget)}
          onPointerDown={(e) => pick(e.clientX, e.currentTarget)}
          onPointerLeave={(e) => { if (e.pointerType === 'mouse') setActive(null) }}
          onBlur={() => setActive(null)}
          onKeyDown={(e) => {
            const last = weeks.length - 1
            if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Escape') return
            e.preventDefault()
            setViaKey(true)
            if (e.key === 'Escape') setActive(null)
            if (e.key === 'ArrowLeft') setActive((v) => Math.max(0, (v ?? last + 1) - 1))
            if (e.key === 'ArrowRight') setActive((v) => (v === null ? 0 : Math.min(last, v + 1)))
          }}>
          <g aria-hidden="true">
            {active !== null && <rect x={band * active} y={0} width={band} height={H} rx={3} className="fill-muted" />}
            <line x1="0" x2={width} y1={H / 2} y2={H / 2} className="stroke-border-strong" strokeWidth="1" shapeRendering="crispEdges" />
            {weeks.map((w, i) => {
              const h = Math.max(1, Math.abs(w.score) * (H / 2 - 3))
              return (
                <rect key={w.week} x={band * i + (band - bw) / 2} width={bw} y={w.score >= 0 ? H / 2 - h : H / 2} height={h} rx={Math.min(2, bw / 2)}
                  fill={w.score >= 0 ? 'var(--of-chart-1)' : 'var(--of-chart-neg)'} />
              )
            })}
          </g>
        </svg>
        {active !== null && (
          <div aria-hidden="true" className="pointer-events-none absolute bottom-full z-10 mb-1 whitespace-nowrap rounded-md border bg-popover px-2 py-1 text-xs shadow-pop"
            style={ax > width * 0.6 ? { right: width - ax } : { left: ax }}>
            {text(active)}
          </div>
        )}
        <p className="sr-only" aria-live="polite" aria-atomic="true">{viaKey && active !== null ? text(active) : ''}</p>
      </div>
      <details className="mt-2 text-xs text-muted-foreground">
        <summary className="inline-flex min-h-6 cursor-pointer items-center">{t('Show data and method', 'Daten und Methode anzeigen')}</summary>
        <p className="mt-1">{q.data?.method}. {t('Lexicon', 'Lexikon')}: {q.data?.lexicon}. {t('Headlines only, no article text.', 'Nur Schlagzeilen, kein Artikeltext.')}</p>
        <table className="mt-2 w-full text-left">
          <caption className="sr-only">{t('Weekly headline sentiment', 'Wöchentliche Stimmung der Schlagzeilen')}</caption>
          <thead><tr><th scope="col">{t('Week', 'Woche')}</th><th scope="col">{t('Score', 'Wert')}</th><th scope="col">{t('Headlines', 'Schlagzeilen')}</th></tr></thead>
          <tbody>{weeks.map((w) => <tr key={w.week}><td className="font-mono">{w.week}</td><td className="font-mono">{fixed(w.score, 2)}</td><td>{w.headlines}</td></tr>)}</tbody>
        </table>
      </details>
    </figure>
  )
}
