import { useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { ChartNoAxesColumn } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { BarChart } from '#/components/of/bar-chart'
import { useCompany } from '#/components/of/company-sections'
import { EmptyState } from '#/components/of/data'
import { DataPendingNotice } from '#/components/of/data-pending'
import { EsgPanel } from '#/components/of/esg-panel'
import { ReportedKpis } from '#/components/of/reported-kpis'
import { formatAmount, type Units } from '#/components/of/financial-table'
import {
  AsReportedTable, asReportedRows, chronological, DownloadButtons, PanelCard, RatiosPanel, ratiosRows, SegmentsPanel,
  statementLabels, StandardizedTable, slugFile, standardizedRows,
} from '#/components/of/financials-v3'
import { useLang, useT } from '#/lib/i18n'
import { type FinPeriod, type FinStatement, type FinView, isNotReady, periodLabel, q3, qEsg } from '#/lib/api'

type Search = { view?: 'as_reported'; statement?: Exclude<FinStatement, 'IS'>; period?: 'interim'; units?: 'exact'; filing?: string }
const STATEMENTS: FinStatement[] = ['IS', 'BS', 'CF', 'CI', 'EQ', 'all']

export const Route = createFileRoute('/companies/$slug/financials')({
  // defaults stay out of the URL: standardized · IS · annual · millions
  validateSearch: (s: Record<string, unknown>): Search => ({
    ...(s.view === 'as_reported' ? { view: 'as_reported' as const } : {}),
    ...(typeof s.statement === 'string' && ['BS', 'CF', 'CI', 'EQ', 'all'].includes(s.statement) ? { statement: s.statement as Search['statement'] } : {}),
    ...(s.period === 'interim' ? { period: 'interim' as const } : {}),
    ...(s.units === 'exact' ? { units: 'exact' as const } : {}),
    ...(typeof s.filing === 'string' && /^[0-9a-f-]{36}$/.test(s.filing) ? { filing: s.filing } : {}),
  }),
  component: FinancialsTab,
})

/** S03c v3: standardised and as-reported statements, ratios, segments, sources and downloads. */
function FinancialsTab() {
  const t = useT()
  const [lang] = useLang()
  const { company: c } = useCompany()
  const search = Route.useSearch()
  const navigate = Route.useNavigate()
  const view: FinView = search.view ?? 'standardized'
  const statement: FinStatement = search.statement ?? 'IS'
  const period: FinPeriod = search.period ?? 'annual'
  const units: Units = search.units ?? 'millions'
  const filing = search.filing
  const set = (patch: Partial<{ view: FinView; statement: FinStatement; period: FinPeriod; units: Units; filing: string | undefined }>) => {
    const next = { view, statement, period, units, filing, ...patch }
    navigate({
      search: {
        ...(next.view === 'as_reported' ? { view: 'as_reported' as const } : {}),
        ...(next.statement !== 'IS' ? { statement: next.statement as Search['statement'] } : {}),
        ...(next.period === 'interim' ? { period: 'interim' as const } : {}),
        ...(next.units === 'exact' ? { units: 'exact' as const } : {}),
        ...(next.view === 'as_reported' && next.filing ? { filing: next.filing } : {}),
      },
      replace: true,
    })
  }

  const fin = useQuery(q3.financials(c?.id ?? '', { view, statement, period, filing }))
  const annual = useQuery({ ...q3.financials(c?.id ?? '', { view: 'standardized', statement: 'all', period: 'annual' }), enabled: !!c && view === 'standardized' })
  const ratios = useQuery(q3.ratios(c?.id ?? ''))
  const segments = useQuery(q3.segments(c?.id ?? ''))
  const esg = useQuery(qEsg(c?.id ?? ''))
  if (!c) return null

  const controls = (
    <div className="flex flex-col gap-3 lg:flex-row lg:flex-wrap lg:items-center lg:justify-between">
      <div className="flex flex-wrap items-center gap-3">
        <ToggleGroup type="single" variant="outline" value={view} onValueChange={(v) => v && set({ view: v as FinView })} aria-label={t('View', 'Ansicht')}>
          <ToggleGroupItem value="standardized">{t('Standardised', 'Standardisiert')}</ToggleGroupItem>
          <ToggleGroupItem value="as_reported">{t('As reported', 'Wie berichtet')}</ToggleGroupItem>
        </ToggleGroup>
        <ToggleGroup type="single" variant="outline" value={period} onValueChange={(v) => v && set({ period: v as FinPeriod })} aria-label={t('Period', 'Zeitraum')}>
          <ToggleGroupItem value="annual">{t('Annual', 'Jährlich')}</ToggleGroupItem>
          <ToggleGroupItem value="interim">{t('Interim', 'Unterjährig')}</ToggleGroupItem>
        </ToggleGroup>
        <ToggleGroup type="single" variant="outline" value={units} onValueChange={(v) => v && set({ units: v as Units })} aria-label={t('Units', 'Einheiten')}>
          <ToggleGroupItem value="millions">{t('Millions', 'Millionen')}</ToggleGroupItem>
          <ToggleGroupItem value="exact">{t('Exact', 'Exakt')}</ToggleGroupItem>
        </ToggleGroup>
      </div>
      {/* options inside a page: the same grey segmented control as the toggles beside it (no inverse pill) */}
      <div className="-mx-1 overflow-x-auto px-1 py-1">
        <ToggleGroup type="single" variant="outline" value={statement} onValueChange={(v) => v && set({ statement: v as typeof statement })} aria-label={t('Statement', 'Rechenwerk')}>
          {STATEMENTS.map((s) => (
            <ToggleGroupItem key={s} value={s}>{s === 'all' ? t('All', 'Alle') : statementLabels(t)[s]}</ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>
    </div>
  )

  const loading = (
    <div className="space-y-4" role="status" aria-label={t('Loading financials', 'Finanzdaten werden geladen')}>
      <div className="grid gap-4 md:grid-cols-2"><Skeleton className="h-52" /><Skeleton className="h-52" /></div>
      <Skeleton className="h-80 w-full" />
    </div>
  )

  const empty = (title: string, body: string) => (
    <Card className="p-0 shadow-none">
      <EmptyState icon={<ChartNoAxesColumn className="size-5" aria-hidden="true" />} title={title} body={body} />
    </Card>
  )

  let main: React.ReactNode
  if (fin.isPending) main = loading
  else if (fin.isError && !isNotReady(fin.error)) main = <p className="text-sm text-danger" role="alert">{t('Financial data could not be loaded. Try again in a moment.', 'Die Finanzdaten konnten nicht geladen werden. Bitte gleich noch einmal versuchen.')}</p>
  else if (view === 'as_reported') {
    const sts = (fin.data?.statements ?? []).filter((s) => statement === 'all' || s.statement === statement)
    main = sts.length === 0
      ? empty(
          fin.data?.statements
            ? t(`No ${statement === 'all' ? '' : `${statementLabels(t)[statement]?.toLowerCase()} `}as reported for this selection`, `Für diese Auswahl keine Angaben wie berichtet${statement === 'all' ? '' : ` (${statementLabels(t)[statement]})`}`)
            : t('As-reported statements are not available yet', 'Abschlüsse wie berichtet liegen noch nicht vor'),
          fin.data?.statements
            ? t('Try another statement or period. Interim statements exist only where the issuer files them in XBRL.', 'Anderes Rechenwerk oder anderen Zeitraum wählen. Unterjährige Abschlüsse gibt es nur, wo der Emittent sie in XBRL einreicht.')
            : t('They appear once the issuer’s XBRL package has been processed (presentation linkbase).', 'Sie erscheinen, sobald das XBRL-Paket des Emittenten verarbeitet ist (Presentation Linkbase).'),
        )
      : (
        <div className="space-y-8">
          {(fin.data?.filings?.length ?? 0) > 1 && (
            <div className="flex flex-wrap items-end gap-3">
              <div className="space-y-1">
                <label htmlFor="ar-filing" className="text-sm text-muted-foreground">{t('Report', 'Bericht')}</label>
                <select
                  id="ar-filing"
                  className="h-9 rounded-md border border-input bg-background px-2 text-sm"
                  value={filing ?? fin.data?.filing?.id ?? ''}
                  onChange={(e) => set({ filing: e.target.value || undefined })}
                >
                  {fin.data?.filings?.map((f) => <option key={f.id} value={f.id}>{f.title}</option>)}
                </select>
              </div>
              <p className="pb-2 text-sm text-muted-foreground">{t('Each report shows its own structure and labels, with prior-year comparatives as the issuer presented them.', 'Jeder Bericht zeigt seine eigene Gliederung und Bezeichnungen, mit Vorjahreswerten so, wie der Emittent sie dargestellt hat.')}</p>
            </div>
          )}
          {sts.map((st) => (
            <div key={`${st.role}-${st.source_filing_id ?? ''}`} className="space-y-2">
              <AsReportedTable st={st} units={units} currency={fin.data?.currency} sourceFilingId={fin.data?.filing?.id} />
              <div className="flex justify-end"><DownloadButtons rows={asReportedRows(st)} name={slugFile(c.slug, 'as-reported', st.statement, period)} sheet={st.statement} /></div>
            </div>
          ))}
        </div>
      )
  } else {
    // guard: an older API ignores ?period= and returns annual values; never label those as interim
    const raw = fin.data
    const data = raw && { ...raw, periods: raw.periods.filter((p) => (period === 'interim') === ((p.fiscal_period ?? 'FY') !== 'FY')) }
    const rows = data && data.periods.length > 0 ? (data.rows ?? []).filter((r) => statement === 'all' || r.statement === statement) : []
    if (!data || rows.length === 0) {
      main = empty(
        period === 'interim'
          ? t('No interim figures for this company', 'Keine unterjährigen Zahlen für dieses Unternehmen')
          : t(`No standardised ${statement === 'all' ? '' : `${statementLabels(t)[statement]?.toLowerCase()} `}figures yet`, `Noch keine standardisierten Zahlen${statement === 'all' ? '' : ` (${statementLabels(t)[statement]})`}`),
        period === 'interim'
          ? t('Interim figures exist only where the issuer files half-year or quarterly reports in XBRL.', 'Unterjährige Zahlen gibt es nur, wo der Emittent Halbjahres- oder Quartalsberichte in XBRL einreicht.')
          : t('Figures appear once the XBRL data or the PDF tables of this company’s reports have been processed.', 'Die Zahlen erscheinen, sobald die XBRL-Daten oder die PDF-Tabellen der Berichte dieses Unternehmens verarbeitet sind.'),
      )
    } else {
      const chartData = annual.data ?? data
      // one bar per fiscal year: a year can appear twice (two period ends after a fiscal-year change, or a restated
      // comparative under another key); the later period end wins, so labels and React keys stay unique
      const byYear = new Map<string, (typeof chartData.periods)[number]>()
      for (const p of chronological(chartData.periods.filter((p) => (p.fiscal_period ?? 'FY') === 'FY'))) byYear.set(String(p.fiscal_year ?? p.key), p)
      const ps = [...byYear.values()].slice(-10)
      const series = (code: string) => ps.map((p) => ({ label: `'${String(p.fiscal_year ?? '').slice(2)}`, value: chartData.rows?.find((r) => r.code === code)?.values[p.key]?.value ?? null }))
      const fmt = (v: number) => (lang === 'de' ? `${formatAmount(v, 'millions')} Mio. ${data.currency ?? ''}` : `${data.currency ?? ''} ${formatAmount(v, 'millions')}m`)
      const unitM = lang === 'de' ? `Mio. ${data.currency ?? ''}` : `${data.currency ?? ''} m`
      const revenue = series('revenue')
      const netIncome = series('net_income')
      main = (
        <div className="space-y-6">
          {period === 'annual' && (revenue.some((d) => d.value != null) || netIncome.some((d) => d.value != null)) && (
            <div className="grid gap-4 md:grid-cols-2">
              {revenue.some((d) => d.value != null) && <Card className="p-5 shadow-none"><BarChart title={t('Revenue', 'Umsatzerlöse')} unit={unitM} data={revenue} format={fmt} axisFormat={(v) => formatAmount(v, 'millions')} /></Card>}
              {netIncome.some((d) => d.value != null) && <Card className="p-5 shadow-none"><BarChart title={t('Net income', 'Jahresüberschuss')} unit={unitM} data={netIncome} format={fmt} axisFormat={(v) => formatAmount(v, 'millions')} /></Card>}
            </div>
          )}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              {data.currency} · {period === 'annual' ? t('annual', 'jährlich') : t('interim', 'unterjährig')} · {t(`${data.periods.length} period${data.periods.length === 1 ? '' : 's'}`, `${data.periods.length} ${data.periods.length === 1 ? 'Periode' : 'Perioden'}`)}
              {data.template ? t(` · ${data.template} template`, ` · Vorlage ${data.template}`) : ''} · {t(`${rows.length} line items`, `${rows.length} Posten`)} · {t('negative values in parentheses', 'negative Werte in Klammern')}
            </p>
            <DownloadButtons rows={standardizedRows(data, statement)} name={slugFile(c.slug, 'standardised', statement, period)} sheet={statement} />
          </div>
          <StandardizedTable data={data} statement={statement} units={units} slug={c.slug} />
          {Array.isArray(data.revisions) && data.revisions.length > 0 && (
            <p className="rounded-md border border-info/30 bg-info-soft px-3 py-2 text-sm">
              {t(`${data.revisions.length} value${data.revisions.length === 1 ? ' was' : 's were'} restated in later filings. The table shows values as first reported; hover a value for its source.`, `${data.revisions.length} ${data.revisions.length === 1 ? 'Wert wurde' : 'Werte wurden'} in späteren Berichten angepasst. Die Tabelle zeigt die zuerst berichteten Werte; die Quelle erscheint beim Darüberfahren.`)}
            </p>
          )}
          <p className="text-xs text-muted-foreground">
            {t('Values come from the issuer’s XBRL facts or PDF tables and are mapped to open line items. Hover or focus a value for its concept, method and page; flagged values failed a plausibility check.', 'Die Werte stammen aus den XBRL-Fakten oder PDF-Tabellen des Emittenten und sind offenen Posten zugeordnet. Beim Darüberfahren oder Fokussieren eines Werts erscheinen Konzept, Methode und Seite; markierte Werte haben eine Plausibilitätsprüfung nicht bestanden.')}
          </p>
        </div>
      )
    }
  }

  const ratioData = ratios.data ?? (Array.isArray(fin.data?.ratios) ? undefined : (fin.data?.ratios as typeof ratios.data))
  return (
    <div className="space-y-8">
      <DataPendingNotice companyId={c?.id} what={t('financial statements', 'die Abschlüsse')} />
      {controls}
      {main}
      {ratioData && ratioData.ratios.length > 0 && (
        <PanelCard
          title={t('Ratios', 'Kennzahlen')}
          actions={<DownloadButtons rows={ratiosRows(ratioData)} name={slugFile(c.slug, 'ratios')} sheet="Ratios" />}
          note={t('Derived from the standardised annual figures. Hover a value to see why it is missing.', 'Abgeleitet aus den standardisierten Jahreszahlen. Beim Darüberfahren erscheint, warum ein Wert fehlt.')}
        >
          <RatiosPanel data={ratioData} />
        </PanelCard>
      )}
      {segments.data && segments.data.axes.length > 0 && (
        <PanelCard title={t('Segments', 'Segmente')} note={t('From the issuer’s dimensional XBRL facts (operating and geographic segments).', 'Aus den dimensionalen XBRL-Fakten des Emittenten (Geschäfts- und Regionalsegmente).')}>
          <SegmentsPanel data={segments.data} units={units} currency={fin.data?.currency} />
        </PanelCard>
      )}
      {esg.data && esg.data.items.length > 0 && (
        <PanelCard title={t('Sustainability data', 'Nachhaltigkeitsdaten')} note={t('ESRS indicators (CSRD) with the source of every value.', 'ESRS-Kennzahlen (CSRD) mit der Quelle jedes Werts.')}>
          <EsgPanel data={esg.data} />
        </PanelCard>
      )}
      {c?.id && <ReportedKpis companyId={c.id} />}
      {fin.data && view === 'standardized' && fin.data.periods.length > 0 && (
        <p className="sr-only" aria-live="polite">{t('Showing ', 'Angezeigt: ')}{periodLabel(chronological(fin.data.periods)[0])}{t(' to ', ' bis ')}{periodLabel(chronological(fin.data.periods)[fin.data.periods.length - 1])}</p>
      )}
    </div>
  )
}
