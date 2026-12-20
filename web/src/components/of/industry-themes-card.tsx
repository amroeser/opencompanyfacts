/* Industry themes of one company: the rising themes of its sector (trend radar) it names in its latest annual report,
   with the passage, and those its sector names more often while it does not. Server: GET /v1/companies/{key}/trends. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Radar } from 'lucide-react'
import type * as React from 'react'

import { EmptyState } from '#/components/of/data'
import { OverviewCard } from '#/components/of/company-overview'
import { Skeleton } from '#/components/ui/skeleton'
import { useT } from '#/lib/i18n'
import { type CompanyTrendRow, pts, qt } from '#/lib/trends-api'

const SHOWN = 4

function ThemeLink({ row, scope }: { row: CompanyTrendRow; scope: string }) {
  // /trends/$id is typed once its route is in the generated tree; the cast keeps this card independent of that
  return (
    <Link to={'/trends/$id' as never} params={{ id: String(row.id) } as never} search={{ scope } as never} className="font-medium hover:text-link">
      {row.label}
    </Link>
  )
}

export function IndustryThemesCard({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery({ ...qt.company(companyId), retry: false })
  const d = q.data
  const meta = d?.year ? t(`FY${d.year} report`, `Bericht FY${d.year}`) + (d.trend_year ? t(` · trends FY${d.base_year ?? d.trend_year - 3}–${d.trend_year}`, ` · Trends FY${d.base_year ?? d.trend_year - 3}–${d.trend_year}`) : '') : undefined
  let body: React.ReactNode
  if (q.isPending) {
    body = <div className="space-y-2 p-4" role="status" aria-label={t("Loading industry themes", "Branchenthemen werden geladen")}><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" /></div>
  } else if (!d || (d.named.length === 0 && d.not_named.length === 0)) {
    body = <EmptyState size="compact" icon={<Radar />} title={t('No rising theme to compare', 'Kein aufstrebendes Thema zum Vergleich')}
      body={q.isError ? t('The industry themes could not be loaded.', 'Die Branchenthemen konnten nicht geladen werden.') : t('Either no annual report of this company has been read for themes yet, or no theme rose significantly in its sector.', 'Entweder wurde noch kein Geschäftsbericht dieses Unternehmens auf Themen ausgewertet, oder in seiner Branche ist kein Thema signifikant gestiegen.')} />
  } else {
    const peers = (r: CompanyTrendRow) => `${r.companies} ${t('of', 'von')} ${Math.max(r.base - 1, 0)} ${d.scope === 'all' ? t('other companies', 'anderen Unternehmen') : t('sector peers', 'Branchenvergleichsunternehmen')} · ${pts(r.change)}`
    body = (
      <div className="divide-y text-sm">
        {d.named.length > 0 && (
          <div className="px-4 py-3">
            <h3 className="text-xs font-medium text-muted-foreground">{t('Named in its annual report', 'Im Geschäftsbericht genannt')}</h3>
            <ul className="mt-1.5 space-y-1.5">
              {d.named.slice(0, SHOWN).map((r) => (
                <li key={r.id} className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="min-w-0">
                    <ThemeLink row={r} scope={d.scope} />
                    {r.passage?.section === 'risk_factors' && <span className="ml-1.5 text-xs text-muted-foreground">{t('in risk section', 'im Risikobericht')}</span>}
                  </span>
                  {r.passage && (
                    <Link to="/filings/$id" params={{ id: r.passage.filing_id }} search={{ at: r.passage.at, hl: r.passage.phrase ?? undefined }} className="text-xs text-link hover:underline">
                      {r.passage.page ? t(`p. ${r.passage.page}`, `S. ${r.passage.page}`) : t('passage', 'Textstelle')}
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {d.not_named.length > 0 && (
          <div className="px-4 py-3">
            <h3 className="text-xs font-medium text-muted-foreground">{t('Not named, while peers increasingly do', 'Nicht genannt, während Vergleichsunternehmen es zunehmend tun')}</h3>
            <ul className="mt-1.5 space-y-1.5">
              {d.not_named.slice(0, SHOWN).map((r) => (
                <li key={r.id} className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <ThemeLink row={r} scope={d.scope} />
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">{peers(r)}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        <p className="px-4 py-2.5 text-xs text-muted-foreground">
          {t('Themes rising over three years', 'Über drei Jahre steigende Themen')} {d.scope === 'all' ? t('across all companies covered', 'über alle erfassten Unternehmen') : <>{t('of the sector', 'der Branche')} {d.scope_name ?? d.scope}</>}. {t('Not named means only that no passage in the counted report sections is close in meaning to the theme.', '„Nicht genannt“ heißt nur, dass keine Textstelle in den ausgewerteten Berichtsabschnitten dem Thema inhaltlich nahekommt.')}
        </p>
      </div>
    )
  }
  return <OverviewCard id="h-industry-themes" title={t("Industry themes", "Branchenthemen")} meta={meta}>{body}</OverviewCard>
}
