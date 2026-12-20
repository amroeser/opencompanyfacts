/* Company overview cards. The overview is a snapshot: every card answers one question in a few lines and
 * links to the section that holds the detail. Data: existing endpoints only (key-figures, scores, data-status,
 * filings, news, prices/market). */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { ArrowRight, ChevronDown, FileQuestion } from 'lucide-react'
import type * as React from 'react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { fixed } from '#/lib/format'
import { type T, useT, numLocale } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { type Company, documentUrl, q, qb, qn } from '#/lib/api'
import { qk, type ScoreOut } from '#/lib/scores-api'
import { qp } from '#/lib/prices-api'
import { EmptyState } from './data'
import { useDataStatus } from './data-pending'
import { FilingRow } from './filing-row'
import { NewsRow } from './news'
import { ScoresCard } from './scores-card'
import { CompanySidebar } from './company-sections'
import { compactMoney } from './company-header'
import { ExplainNumber, type ExplainInput, GlossaryHint, scoreExplain } from './explain'

/** Card with a heading row (title + one link to the section that holds the detail). */
export function OverviewCard({ id, title, meta, action, children, className }: {
  id: string; title: string; meta?: React.ReactNode; action?: React.ReactNode; children: React.ReactNode; className?: string
}) {
  return (
    <section aria-labelledby={id} className={cn('min-w-0', className)}>
      <Card className="h-full gap-0 overflow-hidden p-0 shadow-none">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b px-4 py-3">
          <h2 id={id} className="text-base font-semibold tracking-tight">
            {title}
            {meta && <span className="ml-2 font-mono text-xs font-normal text-muted-foreground">{meta}</span>}
          </h2>
          {action}
        </div>
        {children}
      </Card>
    </section>
  )
}

/** Placeholder rows at the height the loaded rows will have (measured: a filing row 75px, a score row 62px), so the
 *  card does not grow under the reader when its data arrives. `heights` are Tailwind height classes, one per row. */
export function RowsSkeleton({ heights, label }: { heights: string[]; label: string }) {
  return (
    <div role="status" aria-label={label} className="divide-y">
      {heights.map((h, n) => ({ h, k: `row-${n}` })).map(({ h, k }) => <div key={k} className={cn('flex items-center px-4', h)}><Skeleton className="h-4 w-3/4" /></div>)}
    </div>
  )
}

export function SectionLink({ to, slug, children, search }: { to: string; slug: string; children: React.ReactNode; search?: Record<string, unknown> }) {
  return (
    <Link to={to as '/companies/$slug'} params={{ slug }} search={search as never} className="inline-flex items-center gap-1 text-sm text-link hover:underline">
      {children} <ArrowRight className="size-3.5" aria-hidden="true" />
    </Link>
  )
}

const pct = (v: number | null) => (v == null || !Number.isFinite(v) ? '—' : `${(v * 100).toLocaleString(numLocale(), { maximumFractionDigits: 1 })}%`)

/** Six headline figures of the latest fiscal year, computed from the standardised key figures. */
export function MetricsStrip({ company: c }: { company: Company }) {
  const t = useT()
  const kf = useQuery(qb.keyFigures(c.id))
  const status = useDataStatus(c.id)
  if (kf.isPending) {
    // the heading row and the six tiles in the same grid as the loaded strip (one row on xl, two on sm, three below)
    return (
      <section role="status" aria-label={t('Loading key figures', 'Kennzahlen werden geladen')}>
        <div className="mb-2 flex h-12 items-start pt-0.5 sm:h-6"><Skeleton className="h-5 w-72 max-w-full" /></div>
        <Card className="gap-0 overflow-hidden p-0 shadow-none">
          <div className="-mr-px -mb-px grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 [&>*]:border-r [&>*]:border-b">
            {['a', 'b', 'c', 'd', 'e', 'f'].map((k) => (
              <div key={k} className="h-[107px] space-y-2 p-4"><Skeleton className="h-4 w-24" /><Skeleton className="h-6 w-20" /><Skeleton className="h-3 w-28" /></div>
            ))}
          </div>
        </Card>
      </section>
    )
  }
  if (kf.isError || !kf.data || kf.data.items.length === 0) {
    const s = status.data
    const msg = !s ? t('No standardised figures yet.', 'Noch keine standardisierten Kennzahlen.')
      : s.state === 'queued' ? t(`An XBRL report was found and waits in the extraction queue (position ${s.jobs.extract_facts.position?.toLocaleString(numLocale()) ?? '?'}). Figures appear here by themselves.`, `Ein XBRL-Bericht wurde gefunden und wartet in der Warteschlange zur Auslesung (Position ${s.jobs.extract_facts.position?.toLocaleString(numLocale()) ?? '?'}). Die Kennzahlen erscheinen hier von selbst.`)
        : s.state === 'running' ? t('The XBRL report is being extracted right now; figures appear in a minute or two.', 'Der XBRL-Bericht wird gerade ausgelesen; die Kennzahlen erscheinen in ein bis zwei Minuten.')
          : s.explain
    return (
      <Card className="flex-row flex-wrap items-center justify-between gap-3 p-4 shadow-none" data-testid="metrics-empty" role="status">
        <p className="max-w-[70ch] text-sm text-muted-foreground">{msg}</p>
        <SectionLink to="/companies/$slug/filings" slug={c.slug}>{t('Read the reports', 'Berichte lesen')}</SectionLink>
      </Card>
    )
  }
  const d = kf.data
  const v = Object.fromEntries(d.items.map((i) => [i.code, i.value])) as Record<string, number | undefined>
  const ratio = (a?: number, b?: number) => (a != null && b ? a / b : null)
  // provenance for "explain this number": every key figure names its filing, method and page
  const fy = String(d.fiscal_year)
  const sources = { [fy]: Object.fromEntries(d.items.map((i) => [i.code, {
    value: i.value, label: i.label, filing_id: i.source_filing_id, method: i.method ?? null, page: i.page ?? null,
    concept: i.concept || null, period_end: d.period_end,
  }])) }
  const inp = (...codes: string[]): ExplainInput[] => codes.map((c) => ({ code: c, value: v[c] ?? null }))
  const tiles: { code: string; label: string; value: string; sub: string; formula?: string; inputs: ExplainInput[] }[] = [
    { code: 'revenue', label: t('Revenue', 'Umsatz'), value: v.revenue != null ? compactMoney(v.revenue, d.currency) : '—', sub: `FY${d.fiscal_year}`, inputs: inp('revenue') },
    { code: 'operating_margin', label: t('Operating margin', 'Operative Marge'), value: pct(ratio(v.operating_income, v.revenue)), sub: v.operating_income != null ? `EBIT ${compactMoney(v.operating_income, null)}` : t('operating income missing', 'Betriebsergebnis fehlt'), formula: 'operating_income / revenue', inputs: inp('operating_income', 'revenue') },
    { code: 'net_margin', label: t('Net margin', 'Nettomarge'), value: pct(ratio(v.net_income, v.revenue)), sub: v.net_income != null ? t(`net income ${compactMoney(v.net_income, null)}`, `Jahresüberschuss ${compactMoney(v.net_income, null)}`) : t('net income missing', 'Jahresüberschuss fehlt'), formula: 'net_income / revenue', inputs: inp('net_income', 'revenue') },
    { code: 'free_cash_flow', label: t('Free cash flow', 'Freier Cashflow'), value: v.free_cash_flow != null ? compactMoney(v.free_cash_flow, d.currency) : '—', sub: t(`FCF margin ${pct(ratio(v.free_cash_flow, v.revenue))}`, `FCF-Marge ${pct(ratio(v.free_cash_flow, v.revenue))}`), inputs: inp('free_cash_flow', 'revenue') },
    { code: 'cash_conversion', label: t('Cash conversion', 'Cash Conversion'), value: pct(ratio(v.operating_cash_flow, v.net_income)), sub: t('operating cash flow / net income', 'operativer Cashflow / Jahresüberschuss'), formula: 'operating_cash_flow / net_income', inputs: inp('operating_cash_flow', 'net_income') },
    { code: 'equity_ratio', label: t('Equity ratio', 'Eigenkapitalquote'), value: pct(ratio(v.total_equity, v.total_assets)), sub: v.total_assets != null ? t(`assets ${compactMoney(v.total_assets, null)}`, `Bilanzsumme ${compactMoney(v.total_assets, null)}`) : t('total assets missing', 'Bilanzsumme fehlt'), formula: 'total_equity / total_assets', inputs: inp('total_equity', 'total_assets') },
  ]
  return (
    <section aria-labelledby="h-metrics">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 id="h-metrics" className="text-base font-semibold tracking-tight">
          {t(`Fiscal ${d.fiscal_year}`, `Geschäftsjahr ${d.fiscal_year}`)}
          <span className="ml-2 font-mono text-xs font-normal text-muted-foreground">{d.currency} · {t('period ended', 'Periodenende')} {d.period_end}</span>
        </h2>
        <SectionLink to="/companies/$slug/financials" slug={c.slug}>{t('All statements', 'Alle Abschlüsse')}</SectionLink>
      </div>
      <Card className="gap-0 overflow-hidden p-0 shadow-none">
        {/* -mr-px/-mb-px hide the outer edge of each tile's right/bottom border behind the card's own border */}
        <dl className="-mr-px -mb-px grid grid-cols-2 sm:grid-cols-3 xl:grid-cols-6 [&>*]:border-r [&>*]:border-b">
          {tiles.map((tile) => (
            <div key={tile.code} className="min-w-0 p-4">
              <dt className="flex items-center gap-0.5 text-sm text-muted-foreground">{tile.label}<GlossaryHint code={tile.code} /></dt>
              <dd className="mt-1 truncate font-mono text-lg" title={tile.value}>
                {tile.value === '—' ? tile.value : <ExplainNumber code={tile.code} label={tile.label} year={d.fiscal_year} display={tile.value}
                  formula={tile.formula} inputs={tile.inputs} sources={sources} />}
              </dd>
              <dd className="mt-0.5 truncate text-xs text-subtle" title={tile.sub}>{tile.sub}</dd>
            </div>
          ))}
        </dl>
      </Card>
    </section>
  )
}

/** Compact score line; the full breakdown opens in place. */
export function ScoresSummary({ company: c }: { company: Company }) {
  const t = useT()
  const s = useQuery(qk.scores(c.id))
  if (s.isPending) {
    return (
      <OverviewCard id="h-scores" title={t('Scores', 'Scores')}>
        <RowsSkeleton label={t('Loading scores', 'Scores werden geladen')} heights={['h-[62px]', 'h-[62px]', 'h-[62px]', 'h-[62px]', 'h-[45px]']} />
      </OverviewCard>
    )
  }
  if (s.isError || !s.data || s.data.scores.length === 0) return null
  const by = Object.fromEntries(s.data.scores.map((x) => [x.score, x])) as Record<string, ScoreOut | undefined>
  const filings = s.data.filings
  const rows: { key: 'piotroski' | 'quality' | 'altman' | 'beneish'; label: string; value: string; zone: string | null; hint: string }[] = [
    { key: 'piotroski', label: 'Piotroski F-score', value: by.piotroski?.value != null ? `${by.piotroski.value} / 9` : '—', zone: by.piotroski?.zone_label ?? by.piotroski?.zone ?? null, hint: t('financial strength, 9 yes/no signals', 'Finanzkraft, 9 Ja/Nein-Signale') },
    { key: 'quality', label: t('Quality score', 'Qualitäts-Score'), value: by.quality?.value != null ? `${Math.round(by.quality.value)} / 100` : '—', zone: by.quality?.zone_label ?? by.quality?.zone ?? null, hint: t('profitability, stability, balance sheet, cash', 'Rentabilität, Stabilität, Bilanz, Liquidität') },
    { key: 'altman', label: 'Altman Z′', value: by.altman?.value != null ? fixed(by.altman.value, 2) : '—', zone: by.altman?.zone_label ?? by.altman?.zone ?? null, hint: t('distress risk (book-value variant)', 'Insolvenzrisiko (Buchwert-Variante)') },
    { key: 'beneish', label: 'Beneish M-score', value: by.beneish?.value != null ? fixed(by.beneish.value, 2) : '—', zone: by.beneish?.zone_label ?? by.beneish?.zone ?? null, hint: t('earnings-manipulation screen', 'Test auf Bilanzmanipulation') },
  ]
  return (
    <OverviewCard id="h-scores" title={t('Scores', 'Scores')} meta={s.data.fiscal_year ? `FY${s.data.fiscal_year}` : undefined}
      action={<Link to="/screener" className="inline-flex items-center gap-1 text-sm text-link hover:underline">{t('Compare in the screener', 'Im Screener vergleichen')} <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
      <dl className="divide-y">
        {rows.map((r) => (
          <div key={r.label} className="flex items-baseline justify-between gap-4 px-4 py-2.5">
            <dt className="min-w-0">
              <span className="inline-flex items-center gap-0.5 text-sm">{r.label}<GlossaryHint code={r.key} /></span>
              <span className="block truncate text-xs text-subtle">{r.hint}</span>
            </dt>
            <dd className="shrink-0 text-right">
              {r.value === '—' || !by[r.key] ? <span className="font-mono">{r.value}</span>
                : <ExplainNumber code={r.key} label={r.label} year={s.data.fiscal_year} display={<span className="font-mono">{r.value}</span>}
                    {...scoreExplain(by[r.key] as ScoreOut, filings)} />}
              {r.zone && <span className="ml-2 rounded-sm bg-muted px-1.5 text-xs text-muted-foreground">{r.zone}</span>}
            </dd>
          </div>
        ))}
      </dl>
      <details className="group border-t">
        <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-4 text-sm text-link [&::-webkit-details-marker]:hidden">
          <ChevronDown className="size-4 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
          {t('How the scores are computed', 'So werden die Scores berechnet')}
        </summary>
        <div className="p-4 pt-0"><ScoresCard companyId={c.id} embedded /></div>
      </details>
    </OverviewCard>
  )
}

export function LatestFilings({ company: c }: { company: Company }) {
  const t = useT()
  const filings = useQuery({ ...q.companyFilings(c.id), enabled: !!c.id })
  const recent = filings.data?.slice(0, 3) ?? []
  const latestAR = filings.data?.find((f) => f.id === c.latest_annual_report_id)
  return (
    <OverviewCard id="h-recent" title={t('Latest filings', 'Neueste Veröffentlichungen')} meta={t(`${c.filings_count.toLocaleString(numLocale())} in total`, `${c.filings_count.toLocaleString(numLocale())} insgesamt`)}
      action={<SectionLink to="/companies/$slug/filings" slug={c.slug}>{t('All filings', 'Alle Veröffentlichungen')}</SectionLink>}>
      {latestAR && (
        <div className="border-b bg-muted/50 px-4 py-3">
          <p className="text-xs text-muted-foreground">{t('Latest annual report', 'Neuester Geschäftsbericht')}</p>
          <div className="mt-0.5 flex flex-wrap items-baseline justify-between gap-2">
            <Link to="/filings/$id" params={{ id: latestAR.id }} className="font-medium text-link hover:underline">{latestAR.title}</Link>
            <span className="font-mono text-xs text-muted-foreground">FY{latestAR.fiscal_year} · {latestAR.released_at.slice(0, 10)}</span>
          </div>
        </div>
      )}
      {filings.isPending ? (
        // the annual-report line (when the company has one) and three filing rows
        <RowsSkeleton label={t('Loading filings', 'Veröffentlichungen werden geladen')} heights={[...(c.latest_annual_report_id ? ['h-[115px] sm:h-[67px] bg-muted/50'] : []), 'h-[75px]', 'h-[75px]', 'h-[75px]']} />
      ) : filings.isError ? (
        <p className="p-4 text-sm text-danger">{t('Filings could not be loaded. Reload the page to try again.', 'Die Veröffentlichungen konnten nicht geladen werden. Laden Sie die Seite neu, um es erneut zu versuchen.')}</p>
      ) : recent.length === 0 ? (
        <EmptyState icon={<FileQuestion className="size-5" aria-hidden="true" />} title={t('No filings yet', 'Noch keine Veröffentlichungen')} body={t('Nothing from this company has been loaded on this server yet. The host can add it to the coverage queue.', 'Von diesem Unternehmen wurde auf diesem Server noch nichts geladen. Der Betreiber kann es in die Warteschlange der Abdeckung aufnehmen.')} />
      ) : (
        // narrower card: the type-info button gets the 24px minimum target (WCAG 2.5.8) so it never crowds its neighbours
        <ul className="divide-y [&_button]:min-h-6 [&_button]:min-w-6">
          {recent.map((f) => (
            <FilingRow key={f.id} id={f.id} title={f.title} typeName={f.type_name ?? t('Unclassified', 'Nicht zugeordnet')} typeDefinition={f.type_description ?? undefined}
              period={f.fiscal_period === 'FY' && f.fiscal_year ? `FY${f.fiscal_year}` : f.period_end} date={f.released_at.slice(0, 10)}
              href={`/filings/${f.id}`} downloadHref={f.has_text ? documentUrl(f.id) : f.source_url} fileFormat={f.file_format} fileSize={f.file_size} />
          ))}
        </ul>
      )}
    </OverviewCard>
  )
}

export function LatestNews({ company: c }: { company: Company }) {
  const t = useT()
  const news = useQuery(qn.companyNews(c.id, 3))
  return (
    <OverviewCard id="h-news" title={t('News', 'Nachrichten')} action={<SectionLink to="/companies/$slug/news" slug={c.slug}>{t('All news', 'Alle Nachrichten')}</SectionLink>}>
      {news.isPending ? (
        <RowsSkeleton label={t('Loading news', 'Nachrichten werden geladen')} heights={['h-[68px]']} />
      ) : !news.data || news.data.items.length === 0 ? (
        <p className="p-4 text-sm text-muted-foreground">{t('No headlines for this company yet. News is collected from public feeds once a day.', 'Noch keine Schlagzeilen zu diesem Unternehmen. Nachrichten werden einmal täglich aus öffentlichen Feeds gesammelt.')}</p>
      ) : (
        <ul className="divide-y">{news.data.items.map((n) => <NewsRow key={n.id} item={n} compact />)}</ul>
      )}
    </OverviewCard>
  )
}

const STATE_LABEL = (t: T): Record<string, string> => ({
  ready: t('Available', 'Verfügbar'), running: t('Extracting now', 'Wird gerade ausgelesen'), queued: t('In the extraction queue', 'In der Warteschlange'), failed: t('Extraction failed', 'Auslesung fehlgeschlagen'),
  not_queued: t('Not scheduled yet', 'Noch nicht eingeplant'), none: t('PDF reports only', 'Nur PDF-Berichte'),
})

/** What this instance holds for the company and how fresh it is. */
export function DataCoverage({ company: c }: { company: Company }) {
  const t = useT()
  const status = useDataStatus(c.id)
  const market = useQuery({ ...qp.market(c.id), retry: false })
  const years = Object.keys(c.filings_by_year).sort()
  const s = status.data
  const rows: { label: string; value: React.ReactNode }[] = [
    {
      label: t('Standardised figures', 'Standardisierte Kennzahlen'),
      value: s ? (
        <span className={cn(s.state === 'failed' && 'text-danger')} title={s.explain}>
          {STATE_LABEL(t)[s.state] ?? s.state}
          {s.state === 'queued' && s.jobs.extract_facts.position != null && <span className="text-subtle"> · #{s.jobs.extract_facts.position.toLocaleString(numLocale())}</span>}
        </span>
      ) : '…',
    },
    { label: t('Searchable text', 'Durchsuchbarer Text'), value: s ? (s.has_text ? t('Available', 'Verfügbar') : t('Not yet', 'Noch nicht')) : '…' },
    { label: t('Machine-readable reports', 'Maschinenlesbare Berichte'), value: s ? `${s.xbrl_filings.esef} ESEF · ${s.xbrl_filings.sec} SEC` : '…' },
    { label: t('Filings', 'Veröffentlichungen'), value: years.length ? `${c.filings_count.toLocaleString(numLocale())} · ${years[0]}–${years.at(-1)}` : t('none', 'keine') },
    { label: t('Share prices', 'Aktienkurse'), value: market.data?.last_date ? t(`until ${market.data.last_date}`, `bis ${market.data.last_date}`) : t('not loaded', 'nicht geladen') },
  ]
  return (
    <OverviewCard id="h-coverage" title={t('Data in this instance', 'Daten in dieser Instanz')}>
      <dl className="divide-y">
        {rows.map((r) => (
          <div key={r.label} className="flex items-baseline justify-between gap-4 px-4 py-2.5 text-sm">
            <dt className="text-muted-foreground">{r.label}</dt>
            <dd className="text-right font-mono text-xs">{r.value}</dd>
          </div>
        ))}
      </dl>
      {c.sources && c.sources.length > 0 && (
        <p className="border-t px-4 py-3 text-xs text-muted-foreground">
          {t('Sources:', 'Quellen:')} {c.sources.map((x) => x.name).join(', ')}.
        </p>
      )}
    </OverviewCard>
  )
}

/** Identity, identifiers, industry and sources: collapsed by default. */
export function ProfileDetails({ company: c }: { company: Company }) {
  const t = useT()
  return (
    <section aria-labelledby="h-profile">
      <details className="group rounded-xl border">
        <summary className="flex min-h-12 cursor-pointer list-none items-center justify-between gap-4 px-4 [&::-webkit-details-marker]:hidden">
          <span id="h-profile" className="text-base font-semibold tracking-tight">{t('Profile & identifiers', 'Profil & Kennungen')}</span>
          <span className="flex items-center gap-2 text-sm text-muted-foreground">
            <span className="hidden font-mono text-xs sm:inline">{[c.lei && 'LEI', c.isins?.length && 'ISIN', c.figi && 'FIGI', c.cik && 'CIK'].filter(Boolean).join(' · ')}</span>
            <ChevronDown className="size-4 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
          </span>
        </summary>
        <div className="border-t p-4 [&_aside]:grid [&_aside]:gap-4 [&_aside]:space-y-0 lg:[&_aside]:grid-cols-2">
          <CompanySidebar />
        </div>
      </details>
    </section>
  )
}
