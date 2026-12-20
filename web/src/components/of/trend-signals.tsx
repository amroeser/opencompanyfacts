/* Outside the reports: a topic's early signals in research (arXiv sample) and in tech and business news, its phase on the
   attention cycle with the conditions that put it there, and the papers and headlines matched to it. Early signals, not
   evidence: the count in the annual reports stays the measure. Two small charts on the same months instead of one
   chart with two scales. */
import { useQuery } from '@tanstack/react-query'
import { Check, X } from 'lucide-react'

import { Skeleton } from '#/components/ui/skeleton'
import { type Evidence, PHASE_LABEL, type Phase, type SignalMonth, qt } from '#/lib/trends-api'
import { fixed } from '#/lib/format'
import { useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { LineChart } from './line-chart'

const MIN_ITEMS = 10                       // fewer papers or headlines in 24 months: a sentence instead of a chart of noise

/** The five phases as steps; the current one filled. Steps, not the hype curve: the data place a topic in a phase, not
    at a point on a curve. */
function PhaseSteps({ phases, current }: { phases: Phase[]; current: Phase }) {
  const t = useT()
  return (
    <ol className="grid grid-cols-5 gap-1" aria-label={t('Phase on the attention cycle', 'Phase im Aufmerksamkeitszyklus')}>
      {phases.map((p) => {
        const on = p === current
        return (
          <li key={p} aria-current={on ? 'step' : undefined}
            className={cn('rounded-md border px-1.5 py-1.5 text-center text-[11px] leading-tight',
              on ? 'border-chart-1 bg-chart-1 font-semibold text-background' : 'text-muted-foreground', current === 'unknown' && 'border-dashed')}>
            {PHASE_LABEL[p]}
          </li>
        )
      })}
    </ol>
  )
}

function EvidenceList({ title, items }: { title: string; items: Evidence[] }) {
  const t = useT()
  if (!items.length) return null
  return (
    <section>
      <h4 className="text-xs font-semibold text-muted-foreground">{title}</h4>
      <ul className="mt-1.5 space-y-1.5">
        {items.slice(0, 5).map((e) => (
          <li key={e.ref} className="grid grid-cols-[minmax(0,1fr)_4.5rem] items-start gap-3 text-sm">
            <div className="min-w-0">
              <a href={e.url} target="_blank" rel="noreferrer noopener" className="text-pretty hover:underline">{e.title}</a>
              <p className="text-xs text-muted-foreground">{e.source} · {e.published.slice(0, 7)}</p>
            </div>
            <span className="flex items-center justify-end gap-1.5 pt-0.5 font-mono text-xs tabular-nums text-muted-foreground" title={t('Closeness in meaning to the topic (cosine)', 'Inhaltliche Nähe zum Thema (Kosinus)')}>
              <span className="h-1.5 rounded-full bg-chart-1" style={{ width: `${Math.max(2, e.similarity * 28)}px` }} aria-hidden="true" />
              {fixed(e.similarity, 2)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Series({ title, unit, months, pick, count, what }: {
  title: string; unit: string; months: SignalMonth[]; pick: (m: SignalMonth) => number | null; count: number; what: string
}) {
  const t = useT()
  if (count < MIN_ITEMS) return <p className="text-sm text-muted-foreground">{title.split(" · ")[0]}: {t(`${count} ${what} in 24 months, too few to show a course.`, `${count} ${what} in 24 Monaten, zu wenige für einen Verlauf.`)}</p>
  const pts = months.filter((m) => !m.partial && pick(m) !== null).map((m) => [m.month, (pick(m) ?? 0) * 100] as [string, number])
  return <LineChart title={title} unit={unit} points={pts} height={140} />
}

export function TrendSignals({ id }: { id: number }) {
  const t = useT()
  const q = useQuery(qt.signals(id))
  if (q.isPending) return <div role="status" aria-label={t('Loading early signals', 'Frühsignale werden geladen')} className="space-y-2"><Skeleton className="h-6 w-1/2" /><Skeleton className="h-10" /><Skeleton className="h-32" /></div>
  if (q.isError || !q.data) return null
  const d = q.data
  const last24 = d.series.slice(-24)
  const papers = last24.reduce((n, m) => n + m.research, 0)
  const headlines = last24.reduce((n, m) => n + m.media, 0)
  const phase = d.phase?.name ?? 'unknown'
  const reasons = d.phase?.reasons ?? []
  const held = reasons.filter((r) => r.holds === true).length
  const tested = reasons.filter((r) => r.holds !== null).length
  return (
    <section className="space-y-4 rounded-md border p-4" aria-labelledby={`sig-${id}`}>
      <header>
        <h3 id={`sig-${id}`} className="text-sm font-semibold">{t('Outside the reports', 'Außerhalb der Berichte')} <span className="font-normal text-muted-foreground">· {t('research and news', 'Forschung und Nachrichten')}</span></h3>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">{t('Early signals, not evidence of a trend: the count in the annual reports above is the measure; research and news show where attention may be heading.', 'Frühsignale, kein Beleg für einen Trend: Maßstab ist die Zählung in den Geschäftsberichten oben; Forschung und Nachrichten zeigen, wohin sich die Aufmerksamkeit bewegen könnte.')}</p>
      </header>
      <div>
        <PhaseSteps phases={d.phases} current={phase} />
        <p className="mt-2 text-sm">
          {phase === 'unknown'
            ? <>{t('Phase unknown', 'Phase unbekannt')}{reasons[0]?.text ? <>: <span className="text-muted-foreground">{reasons[0].text}</span></> : null}</>
            : <><span className="font-semibold">{PHASE_LABEL[phase]}</span> <span className="text-muted-foreground">· {t(`${held} of ${tested} conditions hold`, `${held} von ${tested} Bedingungen erfüllt`)}</span></>}
        </p>
        {phase !== 'unknown' && reasons.length > 0 && (
          <ul className="mt-1.5 space-y-1 text-xs">
            {reasons.filter((r) => r.holds !== null).map((r) => (
              <li key={r.text} className="flex gap-1.5">
                {r.holds ? <Check className="mt-px size-3.5 shrink-0 text-success" aria-label={t('holds', 'erfüllt')} /> : <X className="mt-px size-3.5 shrink-0 text-muted-foreground" aria-label={t('does not hold', 'nicht erfüllt')} />}
                <span className={r.holds ? '' : 'text-muted-foreground'}>{r.text}</span>
              </li>
            ))}
          </ul>
        )}
        {d.megatrend && <p className="mt-2 text-xs text-muted-foreground">{t('Megatrend', 'Megatrend')} {d.megatrend.label}: {PHASE_LABEL[d.megatrend.phase]}</p>}
      </div>
      <div className="grid gap-4 @lg:grid-cols-2">
        <Series title={t('Research · % of the arXiv sample', 'Forschung · % der arXiv-Stichprobe')} unit="%" months={last24} pick={(m) => m.research_share} count={papers} what={t('papers in the sample', 'Aufsätze in der Stichprobe')} />
        <Series title={t('News · % of headlines', 'Nachrichten · % der Schlagzeilen')} unit="%" months={last24} pick={(m) => m.media_share} count={headlines} what={t('headlines', 'Schlagzeilen')} />
      </div>
      {(d.evidence.papers.length > 0 || d.evidence.headlines.length > 0) && (
        <div className="grid gap-4 @lg:grid-cols-2">
          <EvidenceList title={t('Papers', 'Aufsätze')} items={d.evidence.papers} />
          <EvidenceList title={t('Headlines', 'Schlagzeilen')} items={d.evidence.headlines} />
        </div>
      )}
      <p className="text-xs text-muted-foreground">{t('Matched by meaning, so weak matches appear too: the number is the closeness, judge them yourself.', 'Nach Bedeutung zugeordnet, daher erscheinen auch schwache Treffer: Die Zahl ist die Nähe, die Bewertung liegt bei Ihnen.')}</p>
      <details className="text-xs text-muted-foreground">
        <summary className="cursor-pointer select-none">{t('Method and sources', 'Methode und Quellen')}</summary>
        <p className="mt-1.5 leading-relaxed">{d.method}</p>
        <p className="mt-1.5">{d.sources.map((s, i) => <span key={s.name}>{i ? ' · ' : ''}<a href={s.url} target="_blank" rel="noreferrer noopener" className="hover:underline">{s.name}</a> ({s.license})</span>)}</p>
        {d.sources.find((s) => s.note) && <p className="mt-1">{d.sources.find((s) => s.note)?.note}</p>}
      </details>
    </section>
  )
}
