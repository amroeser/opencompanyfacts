import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowLeft, LineChart } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { BarChart } from '#/components/of/bar-chart'
import { useCompany } from '#/components/of/company-sections'
import { EmptyState, StatTile } from '#/components/of/data'
import { fixed } from '#/lib/format'
import { currentLang, scale, useT } from '#/lib/i18n'
import { fmtMetric, type KpiHistory, qk } from '#/lib/scores-api'

export const Route = createFileRoute('/companies/$slug/kpis/$code')({
  component: KpiPage,
})

/** History of one metric (oldest left, latest right) with year-over-year change and CAGR tiles. */
function KpiPage() {
  const t = useT()
  const { company: c } = useCompany()
  const { slug, code } = Route.useParams()
  const k = useQuery(qk.kpi(c?.id ?? '', code))
  if (!c) return null

  return (
    <section aria-labelledby="h-kpi" className="space-y-4">
      <Link to="/companies/$slug/financials" params={{ slug }} className="inline-flex items-center gap-1 text-sm text-link hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" /> {t('Back to financials', 'Zurück zu den Finanzdaten')}
      </Link>
      {k.isPending ? (
        <Skeleton className="h-72 w-full" role="status" aria-label={t('Loading history', 'Verlauf wird geladen')} />
      ) : k.isError || !k.data ? (
        <Card className="p-0 shadow-none"><EmptyState icon={<LineChart className="size-5" aria-hidden="true" />} title={t('No history for this metric', 'Kein Verlauf für diese Kennzahl')} body={t('This company has no values for it in this instance.', 'Für dieses Unternehmen liegen in dieser Instanz keine Werte vor.')} /></Card>
      ) : (
        <KpiBody d={k.data} />
      )}
    </section>
  )
}

function KpiBody({ d }: { d: KpiHistory }) {
  const t = useT()
  const pts = d.points
  const last = pts.at(-1)
  return (
    <>
      <div>
        <h2 id="h-kpi" className="text-xl font-semibold tracking-tight">{d.metric.label}</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          {d.metric.kind === 'line_item' ? t('Standardised line item', 'Standardisierter Posten') : d.metric.kind === 'ratio' ? t('Ratio', 'Kennzahl') : t('Score', 'Score')}
          {d.metric.description ? ` · ${d.metric.description}` : ''}{d.currency && d.metric.unit === 'currency' ? ` · ${d.currency}` : ''}
        </p>
        <p className="mt-1 flex flex-wrap gap-x-4 text-sm">
          <Link to="/methods/$code" params={{ code: d.metric.code }} className="text-link hover:underline">{t('Method and known limitations', 'Methodik und bekannte Grenzen')}</Link>
          {d.metric.kind === 'line_item' && <KpiCorrections code={d.metric.code} />}
        </p>
      </div>
      <Card className="grid grid-cols-2 gap-0 divide-x p-0 shadow-none sm:grid-cols-4">
        <StatTile size="md" label={t(`Latest (FY${last?.fiscal_year})`, `Aktuell (FY${last?.fiscal_year})`)} value={fmtMetric(last?.value, d.metric, d.currency)} />
        {d.cagr.length > 0 ? d.cagr.map((g) => (
          <StatTile size="md" key={g.years} label={t(`CAGR ${g.years} years`, `CAGR ${g.years} Jahre`)} value={g.value === null ? '—' : `${fixed(g.value * 100, 1)}%`}
            sub={g.value === null ? (g.null_reason ?? '') : `FY${g.from_year}–FY${g.to_year}`} />
        )) : <StatTile size="md" label={t('Year over year', 'Ggü. Vorjahr')} value={last?.yoy == null ? '—' : `${fixed(last.yoy * 100, 1)}%`} />}
      </Card>
      <Card className="p-4 shadow-none">
        <BarHistory d={d} />
      </Card>
      <Card className="gap-0 overflow-x-auto p-0 shadow-none">
        <table className="w-full text-sm">
          <caption className="sr-only">{d.metric.label} {t('by fiscal year', 'nach Geschäftsjahr')}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Fiscal year', 'Geschäftsjahr')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Value', 'Wert')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Change', 'Veränderung')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Source', 'Quelle')}</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {pts.map((p) => (
              <tr key={p.fiscal_year}>
                <th scope="row" className="px-4 py-2.5 text-left font-mono font-normal">FY{p.fiscal_year}</th>
                <td className="px-4 py-2.5 text-right font-mono">{fmtMetric(p.value, d.metric, d.currency)}</td>
                <td className="px-4 py-2.5 text-right font-mono text-muted-foreground">{p.yoy == null ? '—' : `${p.yoy >= 0 ? '+' : ''}${fixed(p.yoy * 100, 1)}%`}</td>
                <td className="px-4 py-2.5">
                  {p.source_filing_id ? <Link to="/filings/$id" params={{ id: p.source_filing_id }} className="text-link hover:underline">{t('filing', 'Bericht')}{p.page ? `, ${t('p.', 'S.')} ${p.page}` : ''}</Link> : <span className="text-muted-foreground">{t('computed', 'berechnet')}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </>
  )
}

/** Link to the correction log of this company and line item. */
function KpiCorrections({ code }: { code: string }) {
  const t = useT()
  const { slug } = Route.useParams()
  return <Link to="/corrections" search={{ company: slug, line_item: code }} className="text-link hover:underline">{t('Corrections of these figures', 'Korrekturen dieser Zahlen')}</Link>
}

/** One bar per year (oldest left), negatives below the axis, with a y-axis, direct labels on the latest and the
 *  extreme bar, and a per-bar tooltip for pointer, touch and keyboard (shared BarChart). */
function BarHistory({ d }: { d: KpiHistory }) {
  const t = useT()
  const pts = d.points.slice(-15)
  return (
    <BarChart
      title={`${d.metric.label} ${t('by fiscal year', 'nach Geschäftsjahr')}`}
      unit={d.metric.unit === 'currency' ? (currentLang() === 'de' ? `${scale('m')} ${d.currency ?? ''}` : `${d.currency ?? ''} m`).trim() : ''}
      data={pts.map((p) => ({ label: `FY${String(p.fiscal_year).slice(2)}`, value: p.value }))}
      format={(v) => fmtMetric(v, d.metric, d.currency)}
      axisFormat={(v) => fmtMetric(v, d.metric, null)}
    />
  )
}
