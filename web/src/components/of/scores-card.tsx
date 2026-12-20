/* Scores card for the company Overview: Piotroski F (9 signals), Altman Z zone, quality score breakdown. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Check, Minus, X } from 'lucide-react'

import { fixed } from '#/lib/format'
import { useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { qk, type ScoreOut, type ScoreSignal } from '#/lib/scores-api'
import { ExplainNumber, scoreExplain } from './explain'
import { SectionTitle } from './company-sections'

const ZONE_TONE: Record<string, string> = {
  strong: 'bg-success-soft text-success', safe: 'bg-success-soft text-success', high: 'bg-success-soft text-success',
  average: 'bg-muted text-foreground', grey: 'bg-warning-soft text-warning', medium: 'bg-muted text-foreground',
  weak: 'bg-danger-soft text-danger', distress: 'bg-danger-soft text-danger', low: 'bg-danger-soft text-danger',
  'possible manipulator': 'bg-warning-soft text-warning', 'unlikely manipulator': 'bg-success-soft text-success',
}

function Zone({ zone, label }: { zone: string | null; label?: string | null }) {
  if (!zone) return null
  return <span className={cn('rounded-sm px-1.5 py-0.5 text-xs font-medium', ZONE_TONE[zone] ?? 'bg-muted')}>{label ?? zone}</span>
}

function Signal({ s }: { s: ScoreSignal }) {
  const t = useT()
  const Icon = s.pass === null ? Minus : s.pass ? Check : X
  return (
    <li className="flex items-start gap-2 text-sm">
      <Icon className={cn('mt-0.5 size-4 shrink-0', s.pass === null ? 'text-subtle' : s.pass ? 'text-success' : 'text-danger')} aria-hidden="true" />
      <span className={cn(s.pass === null && 'text-muted-foreground')}>
        <span className="sr-only">{s.pass === null ? t('Not computable: ', 'Nicht berechenbar: ') : s.pass ? t('Passed: ', 'Erfüllt: ') : t('Failed: ', 'Nicht erfüllt: ')}</span>
        {s.label}
      </span>
    </li>
  )
}

function Tile({ title, children, footer }: { title: string; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <div className="min-w-0 rounded-md border p-4">
      <h3 className="caps">{title}</h3>
      <div className="mt-2">{children}</div>
      {footer && <div className="mt-3 text-xs text-muted-foreground">{footer}</div>}
    </div>
  )
}

function fmt(s?: ScoreOut) {
  if (!s || s.value === null) return '—'
  return s.score === 'piotroski' ? `${s.value.toFixed(0)} / 9` : s.score === 'quality' ? s.value.toFixed(0) : fixed(s.value, 2)
}

/** `embedded`: inside another card (company overview) — no own heading, layout follows the container width. */
export function ScoresCard({ companyId, embedded = false }: { companyId: string; embedded?: boolean }) {
  const t = useT()
  const q = useQuery(qk.scores(companyId))
  if (q.isPending) return <Skeleton className="h-56 w-full" role="status" aria-label={t('Loading scores', 'Scores werden geladen')} />
  if (q.isError || !q.data) return null
  const by = Object.fromEntries(q.data.scores.map((s) => [s.score, s])) as Record<string, ScoreOut>
  const p = by.piotroski
  const a = by.altman
  const ql = by.quality
  const b = by.beneish
  const signals = ((p?.details?.signals as ScoreSignal[] | undefined) ?? [])
  const pillars = (ql?.details?.pillars as Record<string, number | null> | undefined) ?? {}

  return (
    <section aria-labelledby={embedded ? undefined : 'h-scores'} aria-label={embedded ? t('Score details', 'Score-Details') : undefined} className="@container space-y-3">
      {!embedded && (
        <SectionTitle id="h-scores" action={<Link to="/screener" className="text-sm text-link hover:underline">{t('Open the screener', 'Screener öffnen')}</Link>}>
          Scores <span className="font-mono text-xs font-normal text-muted-foreground">FY{q.data.fiscal_year}</span>
        </SectionTitle>
      )}
      {/* container queries: columns follow the card's own width, so the panel also works in a narrow sidebar */}
      <Card className={embedded ? 'grid gap-4 border-0 p-0 shadow-none @xl:grid-cols-2 @4xl:grid-cols-3' : 'grid gap-4 p-4 shadow-none @xl:grid-cols-2 @4xl:grid-cols-3'}>
        <Tile title="Piotroski F-Score" footer={p?.value === null ? ((p?.details?.note as string) ?? t('Not enough data', 'Zu wenige Daten')) : t(`${p?.n_inputs ?? 0} of 9 signals computable`, `${p?.n_inputs ?? 0} von 9 Signalen berechenbar`)}>
          <div className="flex items-baseline gap-2">
            {p?.value != null ? <ExplainNumber code="piotroski" label="Piotroski F-Score" year={q.data.fiscal_year} display={<span className="font-mono text-2xl">{fmt(p)}</span>} {...scoreExplain(p, q.data.filings)} /> : <span className="font-mono text-2xl">{fmt(p)}</span>}
            <Zone zone={p?.zone ?? null} label={p?.zone_label} />
          </div>
          {signals.length > 0 && <ul className="mt-3 space-y-1.5" aria-label={t('F-Score signals', 'Signale des F-Scores')}>{signals.map((s) => <Signal key={s.code} s={s} />)}</ul>}
        </Tile>
        <Tile
          title="Altman Z-Score"
          footer={!a?.applicable ? t('Not meaningful for banks and insurers.', 'Für Banken und Versicherer nicht aussagekräftig.') : a?.model?.includes('manufacturing') && !a.model.includes('non') ? t("Z' (book-value, manufacturing): distress < 1.23, safe > 2.9", "Z' (Buchwerte, Industrie): gefährdet < 1,23, sicher > 2,9") : t("Z'' (book-value, non-manufacturing): distress < 1.1, safe > 2.6", "Z'' (Buchwerte, ohne Industrie): gefährdet < 1,1, sicher > 2,6")}
        >
          <div className="flex items-baseline gap-2">
            {a?.value != null && a.applicable !== false ? <ExplainNumber code="altman" label="Altman Z-Score" year={q.data.fiscal_year} display={<span className="font-mono text-2xl">{fmt(a)}</span>} {...scoreExplain(a, q.data.filings)} /> : <span className="font-mono text-2xl">{a?.applicable === false ? t('n/a', 'k. A.') : fmt(a)}</span>}
            <Zone zone={a?.zone ?? null} label={a?.zone_label} />
          </div>
          {a?.applicable !== false && a?.value === null && <p className="mt-2 text-sm text-muted-foreground">{t('Missing inputs: ', 'Fehlende Eingaben: ')}{((a?.details?.missing as string[]) ?? []).join(', ').replaceAll('_', ' ') || '—'}</p>}
          {b && b.applicable && b.value !== null && (
            <p className="mt-3 text-sm">Beneish M: <ExplainNumber code="beneish" label="Beneish M-score" year={q.data.fiscal_year} display={<span className="font-mono">{fixed(b.value, 2)}</span>} {...scoreExplain(b, q.data.filings)} /> <Zone zone={b.zone} label={b.zone_label} /></p>
          )}
        </Tile>
        <Tile title={t('Quality score (0–100)', 'Qualitätsscore (0–100)')} footer={t('Open formula: profitability, stability, balance sheet, cash conversion (25 points each).', 'Offene Formel: Rentabilität, Stabilität, Bilanz, Cash-Conversion (je 25 Punkte).')}>
          <div className="flex items-baseline gap-2">
            {ql?.value != null ? <ExplainNumber code="quality" label="Quality score" year={q.data.fiscal_year} display={<span className="font-mono text-2xl">{fmt(ql)}</span>} {...scoreExplain(ql, q.data.filings)} /> : <span className="font-mono text-2xl">{fmt(ql)}</span>}
            <Zone zone={ql?.zone ?? null} label={ql?.zone_label} />
          </div>
          <dl className="mt-3 space-y-1.5 text-sm">
            {(['profitability', 'stability', 'balance_sheet', 'cash_conversion'] as const).map((k) => (
              <div key={k} className="flex items-center gap-2">
                <dt className="w-32 shrink-0 text-muted-foreground">{{ profitability: t('profitability', 'Rentabilität'), stability: t('stability', 'Stabilität'), balance_sheet: t('balance sheet', 'Bilanz'), cash_conversion: t('cash conversion', 'Cash-Conversion') }[k]}</dt>
                <dd className="flex min-w-0 flex-1 items-center gap-2">
                  <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-muted" aria-hidden="true">
                    <span className="block h-full bg-brand" style={{ width: `${((pillars[k] ?? 0) / 25) * 100}%` }} />
                  </span>
                  <span className="w-10 text-right font-mono text-xs">{pillars[k] === null || pillars[k] === undefined ? '—' : pillars[k]?.toFixed(0)}</span>
                </dd>
              </div>
            ))}
          </dl>
        </Tile>
      </Card>
    </section>
  )
}
