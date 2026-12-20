/* Track record ("Treffsicherheit"): how often the company-compiled consensus, the companies' own guidance and Open
 * Company Facts' signals were right. Backend: app/routers/accuracy.py; method: docs/methods/accuracy.md.
 * Below the minimum number of resolved cases no percentage is shown, only the counts. */
import { useQuery } from '@tanstack/react-query'
import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { Target } from 'lucide-react'

import { EmptyState, PageHeader, StatTile } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '#/components/ui/table'
import { type BreakdownRow, fmtShare, fmtSigned, qa, type Share, type SignalStats } from '#/lib/accuracy-api'
import { type T, tr, useT } from '#/lib/i18n'

type Origin = 'all' | 'live' | 'reconstructed'
type By = 'index' | 'sector' | 'company'
type Search = { origin?: Origin; index?: string; sector?: string; by?: By }

export const Route = createFileRoute('/accuracy')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    origin: s.origin === 'live' || s.origin === 'reconstructed' ? s.origin : undefined,
    index: typeof s.index === 'string' && /^[A-Za-z0-9]{2,12}$/.test(s.index) ? s.index.toUpperCase() : undefined,
    sector: typeof s.sector === 'string' && /^[A-Za-z]{2,4}$/.test(s.sector) ? s.sector.toUpperCase() : undefined,
    by: s.by === 'sector' || s.by === 'company' ? s.by : undefined,
  }),
  head: () => ({ meta: [{ title: tr('Track record · Open Company Facts', 'Treffsicherheit · Open Company Facts') }] }),
  component: AccuracyPage,
})

/** The share with its interval, or the counts with a note when there are too few cases. */
function ShareCell({ s, t }: { s: Share; t: T }) {
  const f = fmtShare(s)
  if (f) return <span className="font-mono">{f}</span>
  return <span className="text-muted-foreground">{t(`${s.k} of ${s.n}`, `${s.k} von ${s.n}`)}</span>
}

const pctReturn = (v: number | null) => (v == null ? '—' : fmtSigned(v * 100))

function SignalsTable({ rows, t }: { rows: (SignalStats & { key: string; label: string; horizon?: number; origin?: string })[]; t: T }) {
  return (
    <div className="overflow-x-auto rounded-md border">
      <Table>
        <caption className="sr-only">{t('Own signals: outcomes per rule and horizon', 'Eigene Signale: Ergebnisse je Regel und Horizont')}</caption>
        <TableHeader>
          <TableRow>
            <TableHead scope="col">{t('Signal', 'Signal')}</TableHead>
            <TableHead scope="col">{t('Horizon', 'Horizont')}</TableHead>
            <TableHead scope="col">{t('Origin', 'Herkunft')}</TableHead>
            <TableHead scope="col" className="text-right">{t('Yes', 'Ja')}</TableHead>
            <TableHead scope="col" className="text-right">{t('No', 'Nein')}</TableHead>
            <TableHead scope="col" className="text-right">{t('Void', 'Ungültig')}</TableHead>
            <TableHead scope="col" className="text-right">{t('Open', 'Offen')}</TableHead>
            <TableHead scope="col">{t('Hit rate (95 % interval)', 'Trefferquote (95-%-Intervall)')}</TableHead>
            <TableHead scope="col" className="text-right">{t('Mean excess return', 'Mittlere Überrendite')}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.key}>
              <TableCell className="font-medium">{r.label}</TableCell>
              <TableCell>{r.horizon ? t(`${r.horizon} months`, `${r.horizon} Monate`) : '—'}</TableCell>
              <TableCell>{r.origin === 'live' ? t('live', 'live') : r.origin === 'reconstructed' ? t('reconstructed', 'rekonstruiert') : '—'}</TableCell>
              <TableCell className="text-right font-mono">{r.yes}</TableCell>
              <TableCell className="text-right font-mono">{r.no}</TableCell>
              <TableCell className="text-right font-mono">{r.void}</TableCell>
              <TableCell className="text-right font-mono">{r.open}</TableCell>
              <TableCell><ShareCell s={r.hit_rate} t={t} /></TableCell>
              <TableCell className="text-right font-mono">{pctReturn(r.mean_excess_return)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function Breakdown({ search, t }: { search: Search; t: T }) {
  const navigate = useNavigate({ from: '/accuracy' })
  const by: By = search.by ?? 'index'
  const q = useQuery({ ...qa.breakdown({ kind: 'signals', by, origin: search.origin, index: search.index, sector: search.sector }), retry: false })
  const label: Record<By, string> = { index: t('Index', 'Index'), sector: t('Sector', 'Sektor'), company: t('Company', 'Unternehmen') }
  return (
    <section aria-labelledby="h-breakdown" className="space-y-3">
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 id="h-breakdown" className="text-lg font-semibold tracking-tight">{t('Signals by group', 'Signale nach Gruppe')}</h2>
        <div className="flex gap-1" role="group" aria-label={t('Group by', 'Gruppieren nach')}>
          {(['index', 'sector', 'company'] as const).map((b) => (
            <Button key={b} size="sm" variant={b === by ? 'default' : 'outline'} aria-pressed={b === by}
              onClick={() => navigate({ search: (s: Search) => ({ ...s, by: b === 'index' ? undefined : b }) })}>{label[b]}</Button>
          ))}
        </div>
      </div>
      {q.isPending ? <Skeleton className="h-40 w-full" /> : !q.data?.items.length ? (
        <p className="text-sm text-muted-foreground">{t('No signals in this selection yet.', 'In dieser Auswahl gibt es noch keine Signale.')}</p>
      ) : (
        <SignalsTable t={t} rows={q.data.items.slice(0, 50).map((r: BreakdownRow) => ({ ...(r as unknown as SignalStats), key: String(r.key ?? '—'), label: String(r.label || r.key || t('unclassified', 'nicht eingeordnet')) }))} />
      )}
    </section>
  )
}

function AccuracyPage() {
  const t = useT()
  const search = Route.useSearch()
  const navigate = useNavigate({ from: '/accuracy' })
  const origin: Origin = search.origin ?? 'all'
  const q = useQuery({ ...qa.summary({ origin, index: search.index, sector: search.sector }), retry: false })
  const d = q.data
  const set = (patch: Partial<Search>) => navigate({ search: (s: Search) => ({ ...s, ...patch }) })
  const originLabel: Record<Origin, string> = { all: t('All', 'Alle'), live: t('Live', 'Live'), reconstructed: t('Reconstructed', 'Rekonstruiert') }
  return (
    <Page>
      <PageHeader
        title={t('Track record', 'Treffsicherheit')}
        lede={t('How often the consensus the companies publish, their own guidance and the signals of this site were right. Each rule is fixed before the outcome is known; a case that cannot be checked fairly is void, not a miss.',
          'Wie oft der von den Unternehmen veröffentlichte Konsens, ihre eigenen Prognosen und die Signale dieser Seite richtig lagen. Jede Regel steht fest, bevor das Ergebnis bekannt ist; ein Fall, der sich nicht fair prüfen lässt, ist ungültig, kein Fehlschlag.')}
      />
      <Card className="mb-6 flex flex-wrap items-end gap-4 p-4 shadow-none">
        <div className="space-y-1">
          <span className="block text-sm font-medium">{t('Signals', 'Signale')}</span>
          <div className="flex gap-1" role="group" aria-label={t('Origin of the signals', 'Herkunft der Signale')}>
            {(['all', 'live', 'reconstructed'] as const).map((o) => (
              <Button key={o} size="sm" variant={o === origin ? 'default' : 'outline'} aria-pressed={o === origin}
                onClick={() => set({ origin: o === 'all' ? undefined : o })}>{originLabel[o]}</Button>
            ))}
          </div>
        </div>
        <div className="space-y-1">
          <Label htmlFor="acc-index">{t('Index', 'Index')}</Label>
          <Input id="acc-index" className="w-32" placeholder="DAX" defaultValue={search.index ?? ''}
            onKeyDown={(e) => { if (e.key === 'Enter') set({ index: (e.currentTarget.value.trim().toUpperCase() || undefined) }) }}
            onBlur={(e) => set({ index: e.currentTarget.value.trim().toUpperCase() || undefined })} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="acc-sector">{t('Sector (OICS)', 'Sektor (OICS)')}</Label>
          <Input id="acc-sector" className="w-24" placeholder="HC" defaultValue={search.sector ?? ''}
            onKeyDown={(e) => { if (e.key === 'Enter') set({ sector: (e.currentTarget.value.trim().toUpperCase() || undefined) }) }}
            onBlur={(e) => set({ sector: e.currentTarget.value.trim().toUpperCase() || undefined })} />
        </div>
      </Card>

      {q.isPending ? <Skeleton className="h-96 w-full" /> : q.isError || !d ? (
        <EmptyState icon={<Target className="size-6" aria-hidden="true" />} title={t('No track record yet', 'Noch keine Treffsicherheit')}
          body={t('The track record job has not run on this instance yet.', 'Der Job für die Treffsicherheit ist auf dieser Instanz noch nicht gelaufen.')} />
      ) : (
        <div className="space-y-10">
          <p className="text-sm text-muted-foreground">{d.method.share}</p>

          <section aria-labelledby="h-signals" className="space-y-3">
            <h2 id="h-signals" className="text-lg font-semibold tracking-tight">{t('Own signals', 'Eigene Signale')}</h2>
            <p className="max-w-3xl text-sm text-muted-foreground">{d.method.signals}</p>
            {d.signals.length === 0 ? <p className="text-sm text-muted-foreground">{t('No signals recorded yet.', 'Noch keine Signale erfasst.')}</p> : (
              <SignalsTable t={t} rows={d.signals.map((s) => ({ ...s, key: `${s.signal}-${s.horizon_months}-${s.origin}`, horizon: s.horizon_months }))} />
            )}
          </section>

          <Breakdown search={search} t={t} />

          <section aria-labelledby="h-consensus" className="space-y-3">
            <h2 id="h-consensus" className="text-lg font-semibold tracking-tight">{t('Consensus against reported figures', 'Konsens gegen berichtete Zahlen')}</h2>
            <p className="max-w-3xl text-sm text-muted-foreground">{d.method.consensus}</p>
            <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 shadow-none lg:grid-cols-4">
              <StatTile size="md" label={t('Checked values', 'Geprüfte Werte')} value={String(d.consensus.overall.n)} sub={t(`${d.consensus.overall.void} void, ${d.consensus.overall.pending} pending`, `${d.consensus.overall.void} ungültig, ${d.consensus.overall.pending} offen`)} />
              <StatTile size="md" label={t('Above the consensus', 'Über dem Konsens')} value={fmtShare(d.consensus.overall.above_consensus) ?? String(d.consensus.overall.above_consensus.k)} sub={t('beyond ±1 %', 'außerhalb ±1 %')} />
              <StatTile size="md" label={t('Median surprise', 'Mittlere Überraschung (Median)')} value={fmtSigned(d.consensus.overall.median_surprise_pct)} sub={t('actual vs consensus', 'Ist gegen Konsens')} />
              <StatTile size="md" label={t('Mean absolute error', 'Mittlerer absoluter Fehler')} value={d.consensus.overall.mean_abs_pct_error == null ? '—' : fmtSigned(d.consensus.overall.mean_abs_pct_error).replace('+', '')} sub={t('of the reported figure', 'der berichteten Zahl')} />
            </Card>
            {d.consensus.by_metric.length > 0 && (
              <div className="overflow-x-auto rounded-md border">
                <Table>
                  <caption className="sr-only">{t('Consensus surprises per metric', 'Konsensüberraschungen je Kennzahl')}</caption>
                  <TableHeader>
                    <TableRow>
                      <TableHead scope="col">{t('Metric', 'Kennzahl')}</TableHead>
                      <TableHead scope="col" className="text-right">{t('Checked', 'Geprüft')}</TableHead>
                      <TableHead scope="col" className="text-right">{t('Above', 'Darüber')}</TableHead>
                      <TableHead scope="col" className="text-right">{t('Below', 'Darunter')}</TableHead>
                      <TableHead scope="col" className="text-right">{t('In line', 'Im Rahmen')}</TableHead>
                      <TableHead scope="col" className="text-right">{t('Void', 'Ungültig')}</TableHead>
                      <TableHead scope="col">{t('Share above (95 % interval)', 'Anteil darüber (95-%-Intervall)')}</TableHead>
                      <TableHead scope="col" className="text-right">{t('Median surprise', 'Median der Überraschung')}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {d.consensus.by_metric.map((m) => (
                      <TableRow key={m.metric}>
                        <TableCell className="font-medium">{m.label}</TableCell>
                        <TableCell className="text-right font-mono">{m.n}</TableCell>
                        <TableCell className="text-right font-mono">{m.counts.beat + m.counts.above}</TableCell>
                        <TableCell className="text-right font-mono">{m.counts.miss + m.counts.below}</TableCell>
                        <TableCell className="text-right font-mono">{m.counts.inline}</TableCell>
                        <TableCell className="text-right font-mono">{m.void}</TableCell>
                        <TableCell><ShareCell s={m.above_consensus} t={t} /></TableCell>
                        <TableCell className="text-right font-mono">{fmtSigned(m.median_surprise_pct)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
          </section>

          <section aria-labelledby="h-guidance" className="space-y-3">
            <h2 id="h-guidance" className="text-lg font-semibold tracking-tight">{t('Company guidance', 'Prognosen der Unternehmen')}</h2>
            <p className="max-w-3xl text-sm text-muted-foreground">{d.method.guidance}</p>
            <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 shadow-none lg:grid-cols-4">
              <StatTile size="md" label={t('Checked statements', 'Geprüfte Aussagen')} value={String(d.guidance.overall.checked)} sub={t(`${d.guidance.overall.pending} pending`, `${d.guidance.overall.pending} offen`)} />
              <StatTile size="md" label={t('Met', 'Getroffen')} value={fmtShare(d.guidance.overall.met_share) ?? String(d.guidance.overall.met)} sub={t('within the range or point', 'innerhalb von Spanne oder Punktwert')} />
              <StatTile size="md" label={t('Met or beaten', 'Getroffen oder übertroffen')} value={fmtShare(d.guidance.overall.met_or_beat_share) ?? String(d.guidance.overall.met + d.guidance.overall.beat)} sub={t('measures where more is better', 'Größen, bei denen mehr besser ist')} />
              <StatTile size="md" label={t('Missed', 'Verfehlt')} value={String(d.guidance.overall.missed)} sub={t(`${d.guidance.overall.void} void, ${d.guidance.overall.not_checkable} not checkable`, `${d.guidance.overall.void} ungültig, ${d.guidance.overall.not_checkable} nicht prüfbar`)} />
            </Card>
          </section>

          <section aria-labelledby="h-rules" className="space-y-3">
            <h2 id="h-rules" className="text-lg font-semibold tracking-tight">{t('Rules', 'Regeln')}</h2>
            <ul className="max-w-3xl space-y-2 text-sm">
              {d.method.rules.map((r) => (
                <li key={r.signal}><span className="font-medium">{r.label}:</span> {r.text}</li>
              ))}
            </ul>
            <p className="text-xs text-muted-foreground">{t(`Rule version ${d.method.rule_version}. Method: ${d.method.doc}`, `Regelversion ${d.method.rule_version}. Methode: ${d.method.doc}`)}</p>
            <p className="text-xs text-muted-foreground">{d.disclaimer}</p>
          </section>
        </div>
      )}
    </Page>
  )
}
