import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ArrowDown, ArrowUp, Download, LineChart as LineIcon } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { CompanyLogo } from '#/components/of/company-logo'
import { EmptyState, StatTile } from '#/components/of/data'
import { IndexBulkDownload } from '#/components/of/index-bulk'
import { BreadthCard, ReportsWeek, SectorHeatmap } from '#/components/of/market-overview'
import { MarketMovesPanel } from '#/components/of/price-moves'
import { LineChart } from '#/components/of/line-chart'
import { Page } from '#/components/of/shell'
import { ScrollRegion } from '#/components/of/financial-table'
import { downloadCsv } from '#/lib/download'
import { fixed } from '#/lib/format'
import { numLocale, tr, useT } from '#/lib/i18n'
import { compact, type IndexCompany, pct, qIdx, type Share, signedPct } from '#/lib/indices-api'

type Sort = 'name' | 'country' | 'revenue' | 'net_income' | 'operating_margin' | 'roe' | 'quality_score'
type Range = '1y' | '5y' | 'max'
interface Search { sort?: Sort; order?: 'asc' | 'desc'; q?: string; range?: Range }
const SORTS: Sort[] = ['name', 'country', 'revenue', 'net_income', 'operating_margin', 'roe', 'quality_score']

export const Route = createFileRoute('/indices/$code')({
  loader: ({ context, params }) => { if (typeof window !== 'undefined') void context.queryClient.prefetchQuery(qIdx.detail(params.code)) },
  validateSearch: (s: Record<string, unknown>): Search => ({
    sort: SORTS.includes(s.sort as Sort) ? (s.sort as Sort) : undefined,
    order: s.order === 'asc' || s.order === 'desc' ? s.order : undefined,
    q: typeof s.q === 'string' && s.q ? s.q.slice(0, 100) : undefined,
    range: s.range === '1y' || s.range === 'max' ? s.range : undefined,
  }),
  head: ({ params }) => ({ meta: [{ title: tr(`${params.code} · Indices · Open Company Facts`, `${params.code} · Indizes · Open Company Facts`) }] }),
  component: IndexPage,
})

const fromDate = (r: Range) => {
  if (r === 'max') return '2000-01-01'
  const d = new Date()
  d.setFullYear(d.getFullYear() - (r === '1y' ? 1 : 5))
  return d.toISOString().slice(0, 10)
}

function IndexPage() {
  const t = useT()
  const { code } = Route.useParams()
  const s = Route.useSearch()
  const navigate = useNavigate({ from: '/indices/$code' })
  const set = (patch: Partial<Search>) => navigate({ search: (p: Search) => ({ ...p, ...patch }), replace: true, resetScroll: false })
  const sort = s.sort ?? 'name'
  const order = s.order ?? (sort === 'name' || sort === 'country' ? 'asc' : 'desc')
  const range = s.range ?? '5y'
  const [draft, setDraft] = useState(s.q ?? '')
  useEffect(() => {
    const timer = setTimeout(() => { if ((draft || undefined) !== s.q) set({ q: draft || undefined }) }, 300)
    return () => clearTimeout(timer)
  }, [draft])

  const detail = useQuery(qIdx.detail(code))
  const members = useQuery(qIdx.companies(code, sort, order, s.q))
  const levels = useQuery(qIdx.levels(code, fromDate(range)))
  const points = useMemo(() => (levels.data?.bars ?? []).map((b) => [b.date, b.close] as [string, number]), [levels.data])

  if (detail.isError) {
    return (
      <Page>
        <EmptyState icon={<LineIcon className="size-5" aria-hidden="true" />} title={t('Index not found', 'Index nicht gefunden')}
          body={t('This index code is unknown or the API did not answer.', 'Dieser Indexcode ist unbekannt, oder die API hat nicht geantwortet.')} action={<Link to="/indices" className="text-link underline">{t('All indices', 'Alle Indizes')}</Link>} />
      </Page>
    )
  }
  const d = detail.data
  const setSort = (c: Sort) => set({ sort: c, order: sort === c ? (order === 'asc' ? 'desc' : 'asc') : c === 'name' || c === 'country' ? 'asc' : 'desc' })
  const exportCsv = () => {
    const rows = members.data?.items ?? []
    downloadCsv([[t('Company', 'Unternehmen'), t('Listed as', 'Gelistet als'), 'Ticker', 'ISIN', t('Country', 'Land'), t('Sector (OICS)', 'Sektor (OICS)'), t('Fiscal year', 'Geschäftsjahr'), t('Currency', 'Währung'), t('Revenue', 'Umsatz'), t('Net income', 'Jahresüberschuss'), t('Operating margin', 'Operative Marge'), t('ROE', 'EKR'), t('Quality score', 'Qualitätsscore'), t('Match', 'Zuordnung')],
      ...rows.map((r) => [r.name, r.name_as_listed, r.ticker ?? '', r.isin ?? '', r.country_code ?? '', r.oics_sector ?? '', r.fiscal_year ?? '', r.currency ?? '',
        r.values.revenue ?? null, r.values.net_income ?? null, r.values.operating_margin ?? null, r.values.roe ?? null, r.values.quality_score ?? null, r.match_method])],
    `opencompanyfacts-index-${code}`)
  }

  return (
    <Page>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-3xl">
          <h1 className="font-display text-headline font-semibold">{d?.name ?? code}</h1>
          {d && (
            <p className="mt-2 text-sm text-muted-foreground">
              {t('Members as listed on', 'Mitglieder laut')}{' '}
              {d.source_url ? <a href={d.source_url} className="text-link underline" rel="noopener">{d.source_name}</a> : d.source_name}{' '}
              {t('on', 'am')} {d.members_as_of} ({d.source_licence}). {t('Index provider files are not used.', 'Dateien der Indexanbieter werden nicht verwendet.')}
            </p>
          )}
        </div>
      </header>

      {!d ? <Skeleton className="mt-6 h-24 w-full" /> : (
        // without a level (no price provider) the four price tiles would all read "—": show the member tiles only
        <Card className={`mt-6 grid grid-cols-2 gap-0 divide-x divide-y p-0 shadow-none sm:divide-y-0 ${d.level ? 'sm:grid-cols-3 lg:grid-cols-6' : 'sm:max-w-md'}`}>
          {d.level && (<>
            <StatTile label={t('Level', 'Stand')} value={d.level.close.toLocaleString(numLocale(), { maximumFractionDigits: 2 })} sub={`${d.level.date} · ${d.currency}`} />
            <StatTile label={t('1 day', '1 Tag')} value={signedPct(d.level.change_1d_pct)} />
            <StatTile label={t('Year to date', 'Seit Jahresbeginn')} value={signedPct(d.level.change_ytd_pct)} />
            <StatTile label={t('1 year', '1 Jahr')} value={signedPct(d.level.change_1y_pct)} />
          </>)}
          <StatTile label={t('Members', 'Mitglieder')} value={String(d.members)} sub={d.members_expected ? t(`nominal ${d.members_expected}`, `nominell ${d.members_expected}`) : undefined} />
          <StatTile label={t('With financials', 'Mit Finanzdaten')} value={String(d.with_financials)} sub={t(`${Math.round((d.with_financials / Math.max(1, d.members)) * 100)} % of members`, `${Math.round((d.with_financials / Math.max(1, d.members)) * 100)} % der Mitglieder`)} />
        </Card>
      )}

      <section className="mt-6 grid gap-6 lg:grid-cols-3" aria-label={t('Level and sectors', 'Stand und Sektoren')}>
        <Card className="gap-3 p-4 shadow-none lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">{t('Index level', 'Indexstand')}</h2>
            <div role="group" aria-label={t('Chart range', 'Zeitraum')} className="flex gap-1">
              {(['1y', '5y', 'max'] as Range[]).map((r) => (
                <Button key={r} size="sm" variant={range === r ? 'default' : 'outline'} aria-pressed={range === r} onClick={() => set({ range: r === '5y' ? undefined : r })}>{r.toUpperCase()}</Button>
              ))}
            </div>
          </div>
          {levels.isPending ? <Skeleton className="h-44 w-full" /> : points.length ? (
            <LineChart title={`${d?.name ?? code} (${levels.data?.currency ?? ''})`} unit="" points={points} height={200}
              source={levels.data?.attribution ?? undefined} />
          ) : (
            <p className="text-sm text-muted-foreground">{t('No index levels: this instance has no price provider enabled, or the provider has no data for this index.', 'Keine Indexstände: Auf dieser Instanz ist kein Kursanbieter aktiv, oder der Anbieter hat keine Daten zu diesem Index.')}</p>
          )}
          {levels.data?.attribution && <p className="text-xs text-subtle">{levels.data.attribution}</p>}
        </Card>
        <Card className="gap-3 p-4 shadow-none">
          <h2 className="text-sm font-semibold">{t('Sectors (OICS)', 'Sektoren (OICS)')}</h2>
          {d ? <ShareList items={d.sectors} total={d.members} label={t('Sector breakdown', 'Aufteilung nach Sektoren')} /> : <Skeleton className="h-44 w-full" />}
          {d && d.countries.length > 1 && (<>
            <h2 className="mt-2 text-sm font-semibold">{t('Countries', 'Länder')}</h2>
            <ShareList items={d.countries.slice(0, 8)} total={d.members} label={t('Country breakdown', 'Aufteilung nach Ländern')} />
          </>)}
        </Card>
      </section>

      {/* breadth, sector heat map, notable moves and reporting dates (hidden without the optional price provider) */}
      <BreadthCard code={code} />
      <SectorHeatmap code={code} />
      <MarketMovesPanel index={code} />
      <ReportsWeek index={code} />

      {d && (
        <section className="mt-6 grid gap-6 lg:grid-cols-2" aria-label={t('Aggregates', 'Summen')}>
          <Card className="gap-3 p-4 shadow-none">
            <h2 className="text-sm font-semibold">{t('Totals by reporting currency', 'Summen nach Berichtswährung')}</h2>
            {d.aggregates.length ? (
              <table className="w-full text-sm">
                <caption className="sr-only">{t('Sum of revenue and net income of members by reporting currency, latest fiscal year', 'Summe von Umsatz und Jahresüberschuss der Mitglieder nach Berichtswährung, letztes Geschäftsjahr')}</caption>
                <thead><tr className="text-left text-muted-foreground"><th scope="col" className="py-1 font-medium">{t('Currency', 'Währung')}</th><th scope="col" className="py-1 text-right font-medium">{t('Companies', 'Unternehmen')}</th><th scope="col" className="py-1 text-right font-medium">{t('Revenue', 'Umsatz')}</th><th scope="col" className="py-1 text-right font-medium">{t('Net income', 'Jahresüberschuss')}</th></tr></thead>
                <tbody className="divide-y">
                  {d.aggregates.map((a) => (
                    <tr key={a.currency}><td className="py-1.5 font-mono">{a.currency}</td><td className="py-1.5 text-right font-mono">{a.companies}</td>
                      <td className="py-1.5 text-right font-mono whitespace-nowrap">{compact(a.revenue)}</td><td className="py-1.5 text-right font-mono whitespace-nowrap">{compact(a.net_income)}</td></tr>
                  ))}
                </tbody>
              </table>
            ) : <p className="text-sm text-muted-foreground">{t('No member has standardised financials yet.', 'Noch kein Mitglied hat standardisierte Finanzdaten.')}</p>}
            <p className="text-xs text-subtle">{t('No FX conversion: amounts are summed only within one reporting currency.', 'Keine Währungsumrechnung: Beträge werden nur innerhalb einer Berichtswährung summiert.')}</p>
          </Card>
          <Card className="gap-3 p-4 shadow-none">
            <h2 className="text-sm font-semibold">{t('Medians of members', 'Mediane der Mitglieder')}</h2>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-3">
              {[[t('Operating margin', 'Operative Marge'), pct(d.medians.operating_margin)], [t('Net margin', 'Nettomarge'), pct(d.medians.net_margin)], [t('Return on equity', 'Eigenkapitalrendite'), pct(d.medians.roe)],
                [t('Net debt / EBITDA', 'Nettoverschuldung / EBITDA'), d.medians.net_debt_to_ebitda == null ? '—' : `${fixed(d.medians.net_debt_to_ebitda, 2)}×`],
                [t('Equity ratio', 'Eigenkapitalquote'), pct(d.medians.equity_ratio)], [t('Quality score', 'Qualitätsscore'), d.medians.quality_score == null ? '—' : fixed(d.medians.quality_score, 0)]].map(([k, v]) => (
                <div key={k}><dt className="text-muted-foreground">{k}</dt><dd className="font-mono">{v}</dd></div>
              ))}
            </dl>
            <p className="text-xs text-subtle">{t('Latest fiscal year per member with standardised data; members without data are left out.', 'Letztes Geschäftsjahr je Mitglied mit standardisierten Daten; Mitglieder ohne Daten bleiben außen vor.')}</p>
          </Card>
        </section>
      )}

      <section className="mt-8" aria-labelledby="members-h">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 id="members-h" className="text-lg font-semibold">{t('Members', 'Mitglieder')}</h2>
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-1">
              <Label htmlFor="iq">{t('Filter members', 'Mitglieder filtern')}</Label>
              <Input id="iq" name="q" type="search" autoComplete="off" spellCheck={false} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t('Name or ticker…', 'Name oder Ticker …')} className="w-56" />
            </div>
            <Button size="sm" variant="outline" onClick={exportCsv} disabled={!members.data?.items.length}><Download aria-hidden="true" /> CSV</Button>
          </div>
        </div>
        <Card className="mt-3 gap-0 overflow-hidden p-0 shadow-none">
          {members.isPending ? (
            <div className="space-y-3 p-4" role="status" aria-label={t('Loading members', 'Mitglieder werden geladen')}>{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !members.data?.items.length ? (
            <EmptyState icon={<LineIcon className="size-5" aria-hidden="true" />} title={t('No member matches', 'Kein Mitglied passt')} body={t('Change the filter.', 'Bitte den Filter ändern.')} />
          ) : (
            <ScrollRegion label={t('Index members, scrolls sideways', 'Indexmitglieder, seitlich scrollbar')}>
              <table className="w-full min-w-[880px] text-sm">
                <caption className="sr-only">{t(`Members of ${d?.name ?? code} with key figures of the latest fiscal year`, `Mitglieder von ${d?.name ?? code} mit Kennzahlen des letzten Geschäftsjahres`)}</caption>
                <thead className="bg-muted">
                  <tr>
                    <SortTh label={t('Company', 'Unternehmen')} code="name" sort={sort} order={order} onSort={setSort} />
                    <SortTh label={t('Country', 'Land')} code="country" sort={sort} order={order} onSort={setSort} />
                    <th scope="col" className="caps px-3 py-3 text-left font-medium">{t('Sector (OICS)', 'Sektor (OICS)')}</th>
                    <th scope="col" className="caps px-3 py-3 text-left font-medium">FY</th>
                    <SortTh label={t('Revenue', 'Umsatz')} code="revenue" sort={sort} order={order} onSort={setSort} right />
                    <SortTh label={t('Net income', 'Jahresüberschuss')} code="net_income" sort={sort} order={order} onSort={setSort} right />
                    <SortTh label={t('Op. margin', 'Op. Marge')} code="operating_margin" sort={sort} order={order} onSort={setSort} right />
                    <SortTh label="ROE" code="roe" sort={sort} order={order} onSort={setSort} right />
                    <SortTh label={t('Quality', 'Qualität')} code="quality_score" sort={sort} order={order} onSort={setSort} right />
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {members.data.items.map((r) => <MemberRow key={r.company_id} r={r} />)}
                </tbody>
              </table>
            </ScrollRegion>
          )}
        </Card>
        {d && (
          <p className="mt-3 text-xs text-subtle">
            {t('Matching of listed names to companies:', 'Zuordnung der gelisteten Namen zu Unternehmen:')} {Object.entries(d.match_methods).map(([k, v]) => t(`${v} by ${k === 'created' ? 'new record' : k.toUpperCase() === 'NAME' ? 'name' : k.toUpperCase()}`, `${v} über ${k === 'created' ? 'neuen Eintrag' : k.toUpperCase() === 'NAME' ? 'Name' : k.toUpperCase()}`)).join(', ')}.
            {' '}{t('Amounts in each company’s reporting currency.', 'Beträge in der Berichtswährung des jeweiligen Unternehmens.')}
          </p>
        )}
      </section>

      <IndexBulkDownload code={code} />
    </Page>
  )
}

function SortTh({ label, code, sort, order, onSort, right }: { label: string; code: Sort; sort: Sort; order: 'asc' | 'desc'; onSort: (c: Sort) => void; right?: boolean }) {
  const active = sort === code
  return (
    <th scope="col" aria-sort={active ? (order === 'asc' ? 'ascending' : 'descending') : 'none'} className={`caps px-3 py-3 font-medium ${right ? 'text-right' : 'text-left'}`}>
      <button type="button" onClick={() => onSort(code)} className="inline-flex items-center gap-1 hover:text-link">
        {label}{active && (order === 'asc' ? <ArrowUp className="size-3" aria-hidden="true" /> : <ArrowDown className="size-3" aria-hidden="true" />)}
      </button>
    </th>
  )
}

const NUM = 'px-3 py-2 text-right font-mono whitespace-nowrap tabular-nums'

function MemberRow({ r }: { r: IndexCompany }) {
  const t = useT()
  const v = r.values
  return (
    <tr className="hover:bg-muted/50">
      <td className="px-3 py-2">
        <span className="flex items-center gap-3">
          <CompanyLogo name={r.name} logoUrl={r.logo_url} size="sm" />
          <span className="min-w-0">
            <Link to="/companies/$slug" params={{ slug: r.slug }} preload="intent" className="font-medium hover:text-link">{r.name}</Link>
            <span className="block font-mono text-xs text-subtle" translate="no">{[r.ticker, r.isin].filter(Boolean).join(' · ')}{r.match_confidence < 0.9 ? t(' · matched by name', ' · über Namen zugeordnet') : ''}</span>
          </span>
        </span>
      </td>
      <td className="px-3 py-2 text-muted-foreground" translate="no">{r.country_code ?? '—'}</td>
      <td className="px-3 py-2 text-muted-foreground">{r.oics_sector ?? '—'}</td>
      <td className="px-3 py-2 font-mono text-xs text-muted-foreground">{r.fiscal_year ?? '—'}</td>
      <td className={NUM}>{v.revenue == null ? '—' : `${compact(v.revenue)}\u00a0${r.currency ?? ''}`}</td>
      <td className={NUM}>{compact(v.net_income)}</td>
      <td className={NUM}>{pct(v.operating_margin)}</td>
      <td className={NUM}>{pct(v.roe)}</td>
      <td className={NUM}>{v.quality_score == null ? '—' : fixed(v.quality_score, 0)}</td>
    </tr>
  )
}

function ShareList({ items, total, label }: { items: Share[]; total: number; label: string }) {
  return (
    <ul className="space-y-1.5" aria-label={label}>
      {items.map((s) => {
        const p = (s.companies / Math.max(1, total)) * 100
        return (
          <li key={`${s.code}-${s.label}`} className="text-sm">
            <div className="flex justify-between gap-2"><span className="truncate">{s.label}</span><span className="font-mono tabular-nums text-muted-foreground">{s.companies}</span></div>
            <div className="mt-0.5 h-1.5 rounded-full bg-muted" aria-hidden="true"><div className="h-1.5 rounded-full bg-primary" style={{ width: `${p}%` }} /></div>
          </li>
        )
      })}
    </ul>
  )
}
