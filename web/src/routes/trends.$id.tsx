import { useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'

import { Page } from '#/components/of/shell'
import { ThemeBody } from '#/components/of/trend-theme'
import { TrendReportButton } from '#/components/of/trend-report-button'
import { tr, useT } from '#/lib/i18n'
import { qt } from '#/lib/trends-api'

export const Route = createFileRoute('/trends/$id')({
  head: () => ({ meta: [{ title: tr('Theme · Trend radar · Open Company Facts', 'Thema · Trendradar · Open Company Facts') }] }),
  validateSearch: (s: Record<string, unknown>): { scope?: string } => ({
    scope: typeof s.scope === 'string' && /^([A-Z]{2}(\.[A-Z]{2})?|c:[A-Z]{2})$/.test(s.scope) ? s.scope : undefined,
  }),
  loader: ({ context, params, location }) => {
    if (typeof window === 'undefined') return
    const scope = (location.search as { scope?: string }).scope ?? 'all'
    void context.queryClient.prefetchQuery(qt.theme(Number(params.id), scope, 20))
  },
  component: ThemePage,
})

function ThemePage() {
  const { id } = Route.useParams()
  const { scope } = Route.useSearch()
  // the same query ThemeBody reads (first page of passages): the industry and year of the report
  const th = useQuery(qt.theme(Number(id), scope ?? 'all', 20))
  const t = useT()
  return (
    <Page crumbs={[{ label: t('Trend radar', 'Trendradar'), to: '/trends' }, { label: th.data?.label ?? t('Theme', 'Thema') }]}>
      <div className="max-w-3xl"><ThemeBody id={Number(id)} scope={scope ?? 'all'} headingLevel={1} /></div>
      {th.data?.year ? (
        <section aria-labelledby="trend-report-h" className="mt-8 max-w-3xl border-t pt-4">
          <h2 id="trend-report-h" className="text-sm font-semibold">{t(`Trend report for ${th.data.scope_name}, FY${th.data.year}`, `Trendbericht für ${th.data.scope_name}, FY${th.data.year}`)}</h2>
          <p className="mb-2 text-xs text-muted-foreground">{t('This theme and all other rising and fading topics of the industry, with quotes and page links, as a PDF.', 'Dieses Thema und alle anderen auf- und absteigenden Themen der Branche, mit Zitaten und Seitenverweisen, als PDF.')}</p>
          <TrendReportButton scope={scope ?? 'all'} year={th.data.year} name={th.data.scope_name} />
        </section>
      ) : null}
    </Page>
  )
}
