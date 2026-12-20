import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, Outlet, useLocation, useNavigate } from '@tanstack/react-router'
import { useEffect } from 'react'
import { FileQuestion } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { CompanyHeader, CompanyTabs } from '#/components/of/company-header'
import { CompanyLoadNotice } from '#/components/of/company-load'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { ApiError, prefetchCompanyTab, q } from '#/lib/api'
import { tr, useT } from '#/lib/i18n'

export const Route = createFileRoute('/companies/$slug')({
  head: ({ params }) => ({
    meta: [{ title: tr('Company · Open Company Facts', 'Unternehmen · Open Company Facts') }],
    // the same page as Markdown for agents and readers without JavaScript (served by companies.$slug.index.tsx)
    links: [{ rel: 'alternate', type: 'text/markdown', href: `/companies/${params.slug}.md` }],
  }),
  // the company record at hover or navigation (browser only), shared with the tabs' own loaders
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug),
  component: CompanyLayout,
})

/** S03 layout: header + section navigation (6 sections, pills per section); each page is a child route. */
function CompanyLayout() {
  const { slug } = Route.useParams()
  const t = useT()
  const company = useQuery(q.company(slug))
  // an old address (the API answers it under the company's current slug): move to the current one, same tab
  const navigate = useNavigate()
  const loc = useLocation()
  const canonical = company.data?.slug
  useEffect(() => {
    if (canonical && canonical !== slug) {
      void navigate({ to: loc.pathname.replace(`/companies/${slug}`, `/companies/${canonical}`), search: loc.search as never, replace: true })
    }
  }, [canonical, slug, loc.pathname, loc.search, navigate])

  if (company.isPending) {
    return (
      <Page>
        {/* a screen tall, like the page that follows: the footer does not start in view and fly out */}
        <div className="min-h-svh space-y-4" role="status" aria-label={t('Loading company', 'Unternehmen wird geladen')}>
          <Skeleton className="h-4 w-48" />
          <div className="flex items-center gap-3"><Skeleton className="size-12" /><Skeleton className="h-9 w-80 max-w-full" /></div>
          <Skeleton className="h-5 w-64" />
          <Skeleton className="mt-8 h-11 w-full" />
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      </Page>
    )
  }
  if (company.isError) {
    const notFound = company.error instanceof ApiError && company.error.status === 404
    return (
      <Page>
        {/* as tall as the loading skeleton, so the footer does not jump when the error replaces it */}
        <Card className="min-h-[30rem] justify-center p-0">
          <EmptyState
            icon={<FileQuestion className="size-5" aria-hidden="true" />}
            title={notFound ? t('Company not found', 'Unternehmen nicht gefunden') : t('The company could not be loaded', 'Das Unternehmen konnte nicht geladen werden')}
            body={notFound ? t('It may not be in this instance yet. Search by name or LEI.', 'Es ist in dieser Instanz womöglich noch nicht enthalten. Suchen Sie nach Name oder LEI.') : t('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')}
            action={<Link to="/" className="text-link hover:underline">{t('Back to search', 'Zurück zur Suche')}</Link>}
          />
        </Card>
      </Page>
    )
  }

  return (
    <Page>
      <CompanyHeader company={company.data} />
      <CompanyTabs company={company.data} />
      <div className="pt-6">
        <CompanyLoadNotice companyId={company.data.id} />
        <Outlet />
      </div>
    </Page>
  )
}
