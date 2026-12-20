/* Historical multiples (fix:history): P/E, EV/EBITDA and P/B per week from stored prices and the annual figures
 * published by then. One multiple at a time on one axis, with its own median, low and high over the period.
 * Prices are opt-in on each instance and never exported; without them the empty state says so. */
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { numLocale, useT, type T } from '#/lib/i18n'
import { type MultiplesHistory as MH, type MultiplesReason, qt } from '#/lib/trust-api'
import { GlossaryHint } from './explain'
import { MultiLineChart } from './multi-line-chart'

type Key = 'pe' | 'ev_ebitda' | 'pb'
const LABEL = (t: T): Record<Key, string> => ({ pe: t('P/E', 'KGV'), ev_ebitda: 'EV/EBITDA', pb: t('P/B', 'KBV') })
const KEYS: Key[] = ['pe', 'ev_ebitda', 'pb']

const EMPTY = (t: T): Record<Exclude<MultiplesReason, null>, string> => ({
  no_prices: t('This instance has no stored share prices for the company. Prices are an opt-in download (python -m app.prices); the chart appears once they are loaded.', 'Diese Instanz hat keine gespeicherten Aktienkurse für das Unternehmen. Kurse sind ein optionaler Download (python -m app.prices); das Diagramm erscheint, sobald sie geladen sind.'),
  no_figures: t('No standardised annual figures yet, so no multiple can be computed.', 'Noch keine standardisierten Jahreszahlen, daher lässt sich kein Multiplikator berechnen.'),
  missing_inputs: t('Prices are stored, but the figures lack a share count, EPS or EBITDA, so no multiple can be computed.', 'Kurse sind gespeichert, aber den Kennzahlen fehlen Aktienanzahl, Ergebnis je Aktie oder EBITDA, daher lässt sich kein Multiplikator berechnen.'),
  implausible: t('Prices and per-share figures do not match (a stock split or another share class), so the multiples are left out.', 'Kurse und Je-Aktie-Kennzahlen passen nicht zusammen (Aktiensplit oder andere Aktiengattung), daher entfallen die Multiplikatoren.'),
  no_overlap: t('Stored prices do not overlap with any published annual report yet.', 'Die gespeicherten Kurse überschneiden sich noch mit keinem veröffentlichten Geschäftsbericht.'),
})

function median(xs: number[]): number | null {
  if (!xs.length) return null
  const s = [...xs].sort((a, b) => a - b)
  const m = Math.floor(s.length / 2)
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2
}

const fx = (v: number | null) => (v == null ? '—' : `${v.toLocaleString(numLocale(), { maximumFractionDigits: 1 })}×`)

export function stats(d: MH, k: Key) {
  const vals = d.points.map((p) => p[k]).filter((v): v is number => v != null && Number.isFinite(v))
  return { n: vals.length, last: vals.at(-1) ?? null, median: median(vals), low: vals.length ? Math.min(...vals) : null, high: vals.length ? Math.max(...vals) : null }
}

export function MultiplesHistory({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(qt.multiples(companyId))
  const [k, setK] = useState<Key>('pe')
  return (
    <section aria-labelledby="mh-h" className="space-y-3" data-testid="multiples-history">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="mh-h" className="text-base font-semibold tracking-tight">{t('Multiples over time', 'Multiplikatoren im Zeitverlauf')}</h2>
        {q.data?.currency && <span className="font-mono text-xs text-muted-foreground">{q.data.currency} · {t('weekly', 'wöchentlich')}</span>}
      </div>
      {q.isPending && <Skeleton className="h-72 w-full" role="status" aria-label={t("Loading multiples history", "Multiplikator-Historie wird geladen")} />}
      {q.isError && <Card className="p-4 text-sm text-muted-foreground shadow-none" role="status">{t('The multiples history could not be loaded. Try again later.', 'Die Multiplikator-Historie konnte nicht geladen werden. Bitte später erneut versuchen.')}</Card>}
      {q.data && (q.data.points.length === 0 ? (
        <Card className="p-4 text-sm text-muted-foreground shadow-none" role="status" data-testid="multiples-empty">
          {EMPTY(t)[q.data.reason ?? 'no_overlap']}
          {q.data.notes.slice(1).map((n) => <span key={n} className="mt-1 block text-xs text-muted-foreground">{n}</span>)}
        </Card>
      ) : (
        <Body d={q.data} k={k} setK={setK} />
      ))}
    </section>
  )
}

function Body({ d, k, setK }: { d: MH; k: Key; setK: (k: Key) => void }) {
  const t = useT()
  const label = LABEL(t)
  const st = stats(d, k)
  const pts = d.points.filter((p) => p[k] != null).map((p) => [p.date, p[k] as number] as [string, number])
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <ToggleGroup type="single" variant="outline" value={k} onValueChange={(v) => v && setK(v as Key)} aria-label={t("Multiple", "Multiplikator")}>
          {KEYS.map((x) => <ToggleGroupItem key={x} value={x}>{label[x]}</ToggleGroupItem>)}
        </ToggleGroup>
        <GlossaryHint code={k} />
      </div>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4" aria-label={t(`${label[k]} summary`, `${label[k]} – Übersicht`)}>
        {([[t('Latest', 'Aktuell'), st.last], [t('Median', 'Median'), st.median], [t('Low', 'Tief'), st.low], [t('High', 'Hoch'), st.high]] as const).map(([l, v]) => (
          <div key={l}><dt className="text-muted-foreground">{l}</dt><dd className="font-mono">{fx(v)}</dd></div>
        ))}
      </dl>
      {st.n === 0 ? (
        <Card className="p-4 text-sm text-muted-foreground shadow-none" role="status">
          {t(`${label[k]} cannot be computed for this company (for example negative earnings or EBITDA, or a missing input). Try another multiple.`, `${label[k]} lässt sich für dieses Unternehmen nicht berechnen (etwa bei negativem Ergebnis oder EBITDA oder fehlender Eingangsgröße). Bitte einen anderen Multiplikator wählen.`)}
        </Card>
      ) : (
        <MultiLineChart title={t(`${label[k]} per week`, `${label[k]} je Woche`)} unit="×" height={260}
          series={[{ key: k, label: label[k], slot: 0, points: pts }]}
          formatValue={(v) => `${v.toLocaleString(numLocale(), { maximumFractionDigits: 1 })}×`} />
      )}
      <p className="text-xs text-muted-foreground"><span className="font-medium">{t('Formula:', 'Formel:')}</span> {d.formulas[k]}. {d.basis}. {t('Fiscal years used:', 'Verwendete Geschäftsjahre:')} {d.fiscal_years.join(', ')}.</p>
      {d.notes.map((n) => <p key={n} className="text-xs text-muted-foreground">{n}</p>)}
    </>
  )
}
