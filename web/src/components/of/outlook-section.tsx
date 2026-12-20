/* Outlook: the company's own guidance from its forecast report and earnings releases. Every statement shows its sentence
 * and opens the passage in the viewer (or the SEC exhibit for earnings releases). Where the year has been reported, a
 * check says met, beat or missed and states the rule; a small chart puts the guided range next to the actual figure. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Compass, ExternalLink } from 'lucide-react'
import { useState } from 'react'

import { EmptyState } from '#/components/of/data'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { type GuidanceItem, formatActual, formatGuidance, qg } from '#/lib/guidance-api'
import { type T, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'

const PERIOD = (t: T): Record<string, string> => ({ FY: t('Full year', 'Gesamtjahr'), mid_term: t('Mid-term', 'Mittelfristig'), unstated: t('Period not stated', 'Zeitraum nicht genannt') })
const BASIS = (t: T): Record<string, string> => ({ organic: t('organic', 'organisch'), comparable: t('comparable', 'vergleichbar'), constant_currency: t('constant currency', 'währungsbereinigt'), reported: t('reported', 'berichtet') })

function periodLabel(g: GuidanceItem, t: T) {
  const p = PERIOD(t)[g.fiscal_period] ?? g.fiscal_period
  return g.fiscal_year ? `${p} ${g.fiscal_year}` : p
}

function CheckBadge({ g }: { g: GuidanceItem }) {
  const t = useT()
  const c = g.check
  if (!c) return null
  if (c.status === 'pending') return <span className="text-xs text-muted-foreground">{t('Not reported yet', 'Noch nicht berichtet')}</span>
  if (c.status === 'not_checkable') return <span className="text-xs text-muted-foreground" title={c.reason}>{t('Not checkable', 'Nicht prüfbar')}</span>
  const tone = c.label === 'met' ? 'text-success' : c.label === 'beat' ? 'text-success' : c.label === 'missed' ? 'text-danger' : 'text-foreground'
  return (
    <span className={cn('text-xs font-medium', tone)} title={c.rule}>
      {c.label === 'met' ? t('Met', 'Erreicht') : c.label === 'beat' ? t('Beat', 'Übertroffen') : c.label === 'missed' ? t('Missed', 'Verfehlt') : c.label === 'above' ? t('Above', 'Darüber') : t('Below', 'Darunter')}
      {formatActual(g, t) && <span className="font-normal text-muted-foreground"> · {t('actual', 'Ist')} {formatActual(g, t)}</span>}
    </span>
  )
}

/** Guided range (bar) and actual (dot) on one scale per checked statement. */
function TrackChart({ items }: { items: GuidanceItem[] }) {
  const t = useT()
  const rows = items.filter((g) => g.check && ['within', 'above', 'below'].includes(g.check.status) && g.kind !== 'direction'
    && (g.low != null || g.high != null) && g.check.actual != null)
  if (!rows.length) return null
  const W = 320
  return (
    <figure className="space-y-2" aria-labelledby="track-cap">
      <figcaption id="track-cap" className="text-sm font-medium">{t('Track record: guided range and reported figure', 'Bilanz der Prognosen: prognostizierte Spanne und berichteter Wert')}</figcaption>
      <ul className="space-y-3">
        {rows.map((g) => {
          const chk = g.check ?? { status: 'pending' }
          const a = chk.actual ?? 0
          const lo = g.low ?? g.high ?? 0
          const hi = g.high ?? g.low ?? 0
          const min = Math.min(lo, a) - Math.abs(hi - lo || Math.abs(a) * 0.1) * 0.6
          const max = Math.max(hi, a) + Math.abs(hi - lo || Math.abs(a) * 0.1) * 0.6
          const x = (v: number) => ((v - min) / (max - min || 1)) * W
          const label = t(`${g.metric_label} ${periodLabel(g, t)}: guided ${formatGuidance(g, t)}, reported ${formatActual(g, t)}, ${chk.label}`, `${g.metric_label} ${periodLabel(g, t)}: Prognose ${formatGuidance(g, t)}, berichtet ${formatActual(g, t)}, ${chk.label}`)
          return (
            <li key={g.id} className="grid gap-1 sm:grid-cols-[12rem_1fr] sm:items-center">
              <span className="text-xs text-muted-foreground">{g.metric_label} · {g.fiscal_year}</span>
              <svg viewBox={`0 0 ${W} 18`} className="h-5 w-full max-w-[22rem]" role="img" aria-label={label}>
                <line x1="0" x2={W} y1="9" y2="9" stroke="var(--of-border, currentColor)" strokeOpacity="0.3" />
                <rect x={x(lo)} y="4" width={Math.max(2, x(hi) - x(lo))} height="10" rx="2" fill="var(--of-accent-soft)" stroke="var(--of-accent)" />
                <circle cx={x(a)} cy="9" r="4.5" fill={chk.label === 'missed' ? 'var(--of-danger)' : 'var(--of-accent)'} />
              </svg>
            </li>
          )
        })}
      </ul>
    </figure>
  )
}

export function OutlookSection({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(qg.company(companyId))
  const [scope, setScope] = useState<'group' | 'all'>('group')

  if (q.isPending) {
    return (
      <section aria-labelledby="outlook-h" id="outlook" className="space-y-3">
        <h2 id="outlook-h" className="text-xl font-semibold tracking-tight">{t('Outlook', 'Ausblick')}</h2>
        <Skeleton className="h-24 w-full" />
      </section>
    )
  }
  if (q.isError || !q.data) {
    return (
      <section aria-labelledby="outlook-h" id="outlook" className="space-y-3">
        <h2 id="outlook-h" className="text-xl font-semibold tracking-tight">{t('Outlook', 'Ausblick')}</h2>
        <p className="text-sm text-danger" role="alert">{t('The outlook could not be loaded.', 'Der Ausblick konnte nicht geladen werden.')}</p>
      </section>
    )
  }
  const d = q.data
  const items = scope === 'group' ? d.items.filter((g) => g.scope === 'group') : d.items
  const track = d.track_record

  return (
    <section aria-labelledby="outlook-h" id="outlook" className="space-y-5" data-testid="outlook">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1">
          <h2 id="outlook-h" className="text-xl font-semibold tracking-tight">{t('Outlook', 'Ausblick')}</h2>
          <p className="max-w-prose text-sm text-muted-foreground">
            {t('What the company itself expects, quoted from its forecast report and earnings releases. Not analyst estimates.', 'Was das Unternehmen selbst erwartet, zitiert aus Prognosebericht und Ergebnismitteilungen. Keine Analystenschätzungen.')}
          </p>
        </div>
        {d.items.some((g) => g.scope !== 'group') && (
          <ToggleGroup type="single" size="sm" variant="outline" value={scope} onValueChange={(v) => v && setScope(v as 'group' | 'all')}
            aria-label={t('Show statements for', 'Aussagen anzeigen für')}>
            <ToggleGroupItem value="group">{t('Group', 'Konzern')}</ToggleGroupItem>
            <ToggleGroupItem value="all">{t('Group and segments', 'Konzern und Segmente')}</ToggleGroupItem>
          </ToggleGroup>
        )}
      </div>

      {!d.items.length ? (
        <EmptyState size="compact" icon={<Compass className="size-5" aria-hidden="true" />} title={t('No outlook found', 'Kein Ausblick gefunden')}
          body={t("No forecast section or earnings-release guidance was found in this company's stored documents. Annual reports without a readable forecast report, and guidance published only in tables or calls, are not covered.", 'In den gespeicherten Dokumenten dieses Unternehmens wurde weder ein Prognosebericht noch eine Prognose in Ergebnismitteilungen gefunden. Geschäftsberichte ohne lesbaren Prognosebericht und Prognosen, die nur in Tabellen oder Telefonkonferenzen veröffentlicht werden, sind nicht erfasst.')} />
      ) : (
        <>
          {track && track.checked > 0 && (
            <p className="text-sm">
              <span className="font-medium">{t('Track record:', 'Bilanz der Prognosen:')}</span>{' '}
              {t(`${track.checked} checked against reported figures — ${track.met} met, ${track.beat} beat, ${track.missed} missed`,
                `${track.checked} mit berichteten Werten abgeglichen – ${track.met} erreicht, ${track.beat} übertroffen, ${track.missed} verfehlt`)}
              {track.above + track.below ? t(`, ${track.above + track.below} above or below a cost guide`, `, ${track.above + track.below} über oder unter einer Kostenprognose`) : ''}.
            </p>
          )}
          <TrackChart items={d.items} />
          <ul className="divide-y rounded-lg border">
            {items.map((g) => (
              <li key={g.id} className="grid gap-2 p-4 sm:grid-cols-[minmax(12rem,16rem)_1fr]">
                <div className="space-y-1">
                  <p className="font-medium">{g.metric_label}</p>
                  <p className="font-mono text-sm tabular-nums">{formatGuidance(g, t)}</p>
                  <p className="text-xs text-muted-foreground">
                    {periodLabel(g, t)}{g.scope !== 'group' ? ` · ${g.scope}` : ''}{g.basis ? ` · ${BASIS(t)[g.basis] ?? g.basis}` : ''}
                  </p>
                  <CheckBadge g={g} />
                </div>
                <div className="space-y-2">
                  <blockquote className="border-l-2 pl-3 text-sm text-muted-foreground">{t('“', '„')}{g.sentence}{t('”', '“')}</blockquote>
                  <p className="text-xs text-muted-foreground">
                    {g.source_kind === 'annual_report' ? (
                      <Link to={g.viewer_path as '/'} className="text-link underline-offset-2 hover:underline">
                        {g.filing.title ?? t('Annual report', 'Geschäftsbericht')}{g.page ? t(`, p. ${g.page}`, `, S. ${g.page}`) : ''}
                      </Link>
                    ) : g.source_url ? (
                      <a href={g.source_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-link underline-offset-2 hover:underline">
                        {t('Earnings release (SEC 8-K, Exhibit 99.1)', 'Ergebnismitteilung (SEC 8-K, Exhibit 99.1)')}<ExternalLink className="size-3" aria-hidden="true" />
                      </a>
                    ) : t('Earnings release', 'Ergebnismitteilung')}
                    {g.published_at ? t(` · published ${g.published_at.slice(0, 10)}`, ` · veröffentlicht ${g.published_at.slice(0, 10)}`) : ''}
                    {g.check?.rule ? t(` · rule: ${g.check.rule}`, ` · Regel: ${g.check.rule}`) : g.check?.reason ? ` · ${g.check.reason}` : ''}
                  </p>
                </div>
              </li>
            ))}
          </ul>
          {!items.length && <p className="text-sm text-muted-foreground">{t('Only segment statements were found. Switch to “Group and segments”.', 'Es wurden nur Aussagen zu Segmenten gefunden. Wechseln Sie zu „Konzern und Segmente“.')}</p>}
        </>
      )}
      <p className="text-xs text-muted-foreground">{d.disclaimer} {t('Method:', 'Methode:')} {d.method.rules}</p>
    </section>
  )
}
