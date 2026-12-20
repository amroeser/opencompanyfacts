/* "Consensus (licensed)": analyst estimates from the provider the operator licenses (LSEG, FactSet, Financial
 * Modeling Prep, Finnhub). Hidden behind an empty state until a provider is set on Settings > Data sources.
 * Every value shows its provider: the data are licensed to this instance and never exported. */
import { useQuery } from '@tanstack/react-query'
import { KeyRound, Users } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '#/components/ui/table'
import { SectionTitle } from '#/components/of/company-sections'
import { EmptyState, StatTile } from '#/components/of/data'
import { type Estimates, EstimatesError, estimatesQuery, type Ratings } from '#/lib/estimates-api'
import { fixed } from '#/lib/format'
import { type T, useT } from '#/lib/i18n'

const METRIC_LABEL = (t: T): Record<string, string> => ({ eps: t('EPS', 'Ergebnis je Aktie'), revenue: t('Revenue', 'Umsatz'), ebitda: 'EBITDA', ebit: 'EBIT', net_income: t('Net income', 'Jahresüberschuss'), dps: t('Dividend per share', 'Dividende je Aktie') })

function num(t: T, v: number | null | undefined, metric?: string): string {
  if (v === null || v === undefined) return '—'
  const a = Math.abs(v)
  if (metric !== 'eps' && metric !== 'dps' && a >= 1e9) return `${fixed(v / 1e9, 2)} ${t('bn', 'Mrd.')}`
  if (metric !== 'eps' && metric !== 'dps' && a >= 1e6) return `${fixed(v / 1e6, 1)} ${t('m', 'Mio.')}`
  return fixed(v, 2)
}

function RatingBar({ r }: { r: Ratings }) {
  const t = useT()
  const parts = [
    { k: t('Strong buy', 'Starker Kauf'), v: r.strong_buy ?? 0, cls: 'bg-[var(--of-accent)]' },
    { k: t('Buy', 'Kaufen'), v: r.buy ?? 0, cls: 'bg-[var(--of-accent)]/60' },
    { k: t('Hold', 'Halten'), v: r.hold ?? 0, cls: 'bg-muted-foreground/40' },
    { k: t('Sell', 'Verkaufen'), v: r.sell ?? 0, cls: 'bg-foreground/50' },
    { k: t('Strong sell', 'Starker Verkauf'), v: r.strong_sell ?? 0, cls: 'bg-foreground/80' },
  ]
  const total = parts.reduce((s, p) => s + p.v, 0)
  if (!total) return null
  return (
    <div>
      <div className="flex h-3 w-full overflow-hidden rounded-full" role="img"
        aria-label={parts.map((p) => `${p.k} ${p.v}`).join(', ')}>
        {parts.map((p) => p.v > 0 && <div key={p.k} className={p.cls} style={{ width: `${(p.v / total) * 100}%` }} />)}
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {parts.map((p) => <li key={p.k}><span className="font-mono text-foreground">{p.v}</span> {p.k.toLowerCase()}</li>)}
      </ul>
    </div>
  )
}

export function ConsensusBody({ d }: { d: Estimates }) {
  const t = useT()
  const metricLabel = METRIC_LABEL(t)
  const pt = d.price_target
  const r = d.ratings
  return (
    <div className="space-y-5">
      <Card className="grid grid-cols-2 gap-0 divide-x p-0 py-0 shadow-none lg:grid-cols-4">
        <StatTile size="md" label={t('Recommendation', 'Empfehlung')} value={r?.label ?? '—'} sub={r?.mean != null ? t(`mean ${fixed(r.mean, 2)} on 1–5`, `Mittel ${fixed(r.mean, 2)} auf 1–5`) : t('no ratings', 'keine Einstufungen')} mono={false} />
        <StatTile size="md" label={t('Price target', 'Kursziel')} value={pt?.mean != null ? `${num(t, pt.mean)}${pt.currency ? ` ${pt.currency}` : ''}` : '—'} sub={pt?.n ? t(`mean of ${pt.n} analysts`, `Mittel von ${pt.n} Analysten`) : t('not in this plan', 'nicht in diesem Tarif')} />
        <StatTile size="md" label={t('Target range', 'Zielspanne')} value={pt?.low != null && pt?.high != null ? `${num(t, pt.low)}–${num(t, pt.high)}` : '—'} sub={t('low – high', 'niedrig – hoch')} />
        <StatTile size="md" label={t('As of', 'Stand')} value={(r?.as_of ?? pt?.as_of ?? d.fetched_at).slice(0, 10)} sub={d.cached ? t('from the cache', 'aus dem Zwischenspeicher') : t('just fetched', 'gerade abgerufen')} />
      </Card>
      {r && <RatingBar r={r} />}
      {r?.mean != null && <p className="text-xs text-muted-foreground">{t('Recommendation scale: 1 = strong buy, 3 = hold, 5 = strong sell.', 'Empfehlungsskala: 1 = starker Kauf, 3 = halten, 5 = starker Verkauf.')}</p>}
      {d.consensus.length > 0 && (
        <div className="overflow-x-auto rounded-md border">
          <Table>
            <caption className="sr-only">{t('Consensus estimates per fiscal year', 'Konsensschätzungen je Geschäftsjahr')}</caption>
            <TableHeader>
              <TableRow>
                <TableHead scope="col">{t('Metric', 'Kennzahl')}</TableHead>
                <TableHead scope="col">{t('Fiscal year', 'Geschäftsjahr')}</TableHead>
                <TableHead scope="col" className="text-right">{t('Mean', 'Mittel')}</TableHead>
                <TableHead scope="col" className="text-right">{t('Low', 'Tief')}</TableHead>
                <TableHead scope="col" className="text-right">{t('High', 'Hoch')}</TableHead>
                <TableHead scope="col" className="text-right">{t('Analysts', 'Analysten')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {d.consensus.map((c) => (
                <TableRow key={`${c.metric}-${c.fiscal_period}`}>
                  <TableCell>{metricLabel[c.metric] ?? c.metric}{c.currency ? <span className="text-muted-foreground"> ({c.currency})</span> : null}</TableCell>
                  <TableCell className="font-mono">{c.fiscal_period}</TableCell>
                  <TableCell className="text-right font-mono">{num(t, c.mean, c.metric)}</TableCell>
                  <TableCell className="text-right font-mono">{num(t, c.low, c.metric)}</TableCell>
                  <TableCell className="text-right font-mono">{num(t, c.high, c.metric)}</TableCell>
                  <TableCell className="text-right font-mono">{c.n ?? '—'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <p className="text-xs text-muted-foreground" data-testid="estimates-attribution">
        {d.attribution} {t('Queried as', 'Abgefragt als')} <span className="font-mono">{d.instrument}</span>. {t('Analyst estimates are third-party opinions, not investment advice.', 'Analystenschätzungen sind Meinungen Dritter, keine Anlageberatung.')}
        {d.notes.length > 0 && <> {d.notes.join(' ')}</>}
      </p>
    </div>
  )
}

export function ConsensusPanel({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(estimatesQuery(companyId))
  return (
    <section aria-labelledby="h-consensus" className="space-y-3">
      <SectionTitle id="h-consensus">{t('Consensus (licensed)', 'Konsens (lizenziert)')}</SectionTitle>
      {q.isPending ? (
        <div role="status" aria-label={t('Loading analyst estimates', 'Analystenschätzungen werden geladen')} className="space-y-3"><Skeleton className="h-24" /><Skeleton className="h-40" /></div>
      ) : q.error instanceof EstimatesError && q.error.message.includes('No estimates provider') ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<KeyRound className="size-5" aria-hidden="true" />} title={t('No analyst data connected', 'Keine Analystendaten angebunden')}
            body={t('Analyst consensus, ratings and price targets are licensed data. If your institution licenses LSEG, FactSet, Financial Modeling Prep or Finnhub, the instance administrator can connect it.', 'Analystenkonsens, Einstufungen und Kursziele sind lizenzierte Daten. Hat Ihre Institution LSEG, FactSet, Financial Modeling Prep oder Finnhub lizenziert, kann die Administration der Instanz den Zugang anbinden.')}
            action={<a href="/settings/data-sources" className="text-sm font-medium text-link underline-offset-2 hover:underline">{t('Settings › Data sources & API keys', 'Einstellungen › Datenquellen & API-Schlüssel')}</a>} />
        </Card>
      ) : q.error ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<Users className="size-5" aria-hidden="true" />} title={t('No estimates for this company', 'Keine Schätzungen für dieses Unternehmen')}
            body={q.error.message} />
        </Card>
      ) : q.data ? <ConsensusBody d={q.data} /> : null}
    </section>
  )
}
