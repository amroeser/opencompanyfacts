import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'

import { Card } from '#/components/ui/card'
import { Tooltip, TooltipContent, TooltipTrigger } from '#/components/ui/tooltip'
import { type KpiCell, qt } from '#/lib/tables-api'
import { ScrollRegion } from './financial-table'
import { numLocale, scale, type T, useT } from '#/lib/i18n'

const CAT_LABEL = (t: T): Record<string, string> => ({
  financial: t('Financial', 'Finanzen'), operating: t('Operating', 'Betrieb'), workforce: t('Workforce', 'Belegschaft'), esg_climate: t('Climate', 'Klima'), esg_energy: t('Energy', 'Energie'),
  esg_water: t('Water', 'Wasser'), esg_waste: t('Waste', 'Abfall'), esg_social: t('Social', 'Soziales'), esg_governance: t('Governance', 'Unternehmensführung'), taxonomy: t('EU taxonomy', 'EU-Taxonomie'),
})

const NB = '\u00a0'

function fmt(c: KpiCell): string {
  const v = c.value
  if (c.unit === '%') return `${v.toLocaleString(numLocale(), { maximumFractionDigits: 1 })}${NB}%`
  if (c.unit.endsWith('/share')) return `${v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}${NB}${c.unit.replace('/share', '')}`
  // an ISO currency code (three capitals) is an amount: shorten to bn / m
  if (/^[A-Z]{3}$/.test(c.unit)) {
    const abs = Math.abs(v)
    return abs >= 1e9 ? `${(v / 1e9).toLocaleString(numLocale(), { maximumFractionDigits: 2 })}${NB}${scale('bn')}${NB}${c.unit}` : abs >= 1e6 ? `${(v / 1e6).toLocaleString(numLocale(), { maximumFractionDigits: 1 })}${NB}${scale('m')}${NB}${c.unit}` : `${v.toLocaleString(numLocale())}${NB}${c.unit}`
  }
  const unit = c.unit === 'count' || c.unit === 'ratio' || c.unit === 'persons' ? '' : `${NB}${c.unit}`
  return `${v.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}${unit}`
}

/** KPIs read from the report tables ("as reported"): source page and confidence per value. */
export function ReportedKpis({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery(qt.kpisReported(companyId))
  if (!q.data || q.data.items.length === 0) return null
  const years = [...q.data.years].sort((a, b) => a - b).slice(-4) // oldest left, latest right
  const cats = [...new Set(q.data.items.map((i) => i.category))]
  return (
    <Card className="gap-0 overflow-hidden p-0" aria-labelledby="rk-h">
      <div className="border-b px-4 py-3">
        <h2 id="rk-h" className="text-lg font-semibold">{t('Reported KPIs', 'Berichtete Kennzahlen')}</h2>
        <p className="mt-0.5 text-sm text-muted-foreground">
          {t(
            `Read from tables in the annual and sustainability reports, as printed (catalog ${q.data.catalog_version}). Every value links to its page; "check source" marks lower confidence or a difference to the XBRL figure.`,
            `Aus Tabellen der Geschäfts- und Nachhaltigkeitsberichte gelesen, wie gedruckt (Katalog ${q.data.catalog_version}). Jeder Wert verweist auf seine Seite; „Quelle prüfen“ kennzeichnet geringere Konfidenz oder eine Abweichung zur XBRL-Zahl.`,
          )}
        </p>
      </div>
      <ScrollRegion endFirst label={t('Reported KPIs, scrolls sideways', 'Berichtete Kennzahlen, seitlich scrollbar')}>
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">{t("KPIs as reported in the company's reports", 'Kennzahlen wie in den Berichten des Unternehmens angegeben')}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className="caps sticky left-0 z-10 w-[30%] min-w-[180px] bg-muted px-4 py-2 text-left font-medium sm:min-w-[240px]">{t('KPI', 'Kennzahl')}</th>
              {years.map((y) => <th key={y} scope="col" className="caps px-4 py-2 text-right font-medium whitespace-nowrap">FY{y}</th>)}
            </tr>
          </thead>
          {cats.map((cat) => (
            <tbody key={cat} className="divide-y">
              <tr className="bg-muted/40"><th scope="colgroup" colSpan={years.length + 1} className="px-4 py-1.5 text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground">{CAT_LABEL(t)[cat] ?? cat}</th></tr>
              {q.data.items.filter((i) => i.category === cat).map((i) => (
                <tr key={i.code}>
                  <th scope="row" className="sticky left-0 z-10 bg-card px-4 py-2 text-left font-normal">{i.label}</th>
                  {years.map((y) => {
                    const c = i.values[String(y)]
                    if (!c) return <td key={y} className="px-4 py-2 text-right text-subtle">—</td>
                    return (
                      <td key={y} className="px-4 py-2 text-right whitespace-nowrap">
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <Link to="/filings/$id" params={{ id: c.filing_id }} search={{ view: 'tables' } as never} className="font-mono tabular-nums hover:text-link">{fmt(c)}</Link>
                          </TooltipTrigger>
                          <TooltipContent className="max-w-xs text-left">
                            <span className="block">"{c.row_label}": {c.reported_value}{c.reported_unit ? ` (${c.reported_unit})` : ''}</span>
                            <span className="block">{t('Page', 'Seite')} {c.page ?? '?'} · {t('confidence', 'Konfidenz')} {Math.round(c.confidence * 100)} %{c.alternatives ? t(` · ${c.alternatives} other value(s) found`, ` · ${c.alternatives} weitere(r) Wert(e) gefunden`) : ''}</span>
                            {c.xbrl_check && <span className="block">{t('XBRL cross-check', 'XBRL-Abgleich')}: {c.xbrl_check}</span>}
                          </TooltipContent>
                        </Tooltip>
                        {c.page != null && <span className="ml-1 font-mono text-xs text-subtle">{t('p.', 'S.')}{c.page}</span>}
                        {c.check_source && <span className="ml-1 rounded-sm bg-warning-soft px-1 text-xs text-warning">{t('check source', 'Quelle prüfen')}</span>}
                      </td>
                    )
                  })}
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </ScrollRegion>
    </Card>
  )
}
