import { useQuery } from '@tanstack/react-query'
import { SentimentTrend } from '#/components/of/sentiment-trend'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowRight } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { SectionTitle, useCompany } from '#/components/of/company-sections'
import { NewsListPanel } from '#/components/of/news'
import { type Filing, prefetchCompanyTab, q, qn } from '#/lib/api'
import { tr, useT } from '#/lib/i18n'

export const Route = createFileRoute('/companies/$slug/news')({
  head: () => ({ meta: [{ title: tr('News · Open Company Facts', 'Nachrichten · Open Company Facts') }] }),
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug, (id) => [q.companyFilings(id), qn.companyNews(id, 50, 0, { group: 'story' })]),
  component: NewsTab,
})

// periodic reports live elsewhere; everything else the issuer files counts as an announcement
const PERIODIC = new Set(['AR', 'QR', 'IR', 'SR', 'REM', 'CGS'])

/** News tab: press coverage (GDELT, issuer feeds) kept apart from the issuer's own regulatory announcements. */
function NewsTab() {
  const t = useT()
  const { slug, company: c } = useCompany()
  const filings = useQuery({ ...q.companyFilings(c?.id ?? ''), enabled: !!c })
  if (!c) return null
  const announcements: Filing[] = (filings.data ?? []).filter((f) => !PERIODIC.has(f.type_code ?? '')).slice(0, 8)

  return (
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_var(--width-sidebar)] [&>*]:min-w-0">
      <section aria-labelledby="h-news" className="space-y-3">
        <SectionTitle id="h-news">{t('News about', 'Nachrichten zu')} {c.name}</SectionTitle>
        <SentimentTrend companyId={c.id} />
        <NewsListPanel companyId={c.id} limit={50} />
      </section>

      <section aria-labelledby="h-reg" className="space-y-3">
        <SectionTitle
          id="h-reg"
          action={
            <Link to="/companies/$slug/filings" params={{ slug }} className="inline-flex items-center gap-1 text-sm text-link hover:underline">
              {t('All filings', 'Alle Berichte')} <ArrowRight className="size-3.5" aria-hidden="true" />
            </Link>
          }
        >
          {t('Regulatory announcements', 'Pflichtmitteilungen')}
        </SectionTitle>
        <p className="text-sm text-muted-foreground">
          {t('What the company itself has to publish: ad hoc disclosures, current reports (8-K), voting rights and other filings. Periodic reports are on the Filings tab.', 'Was das Unternehmen selbst veröffentlichen muss: Ad-hoc-Mitteilungen, Current Reports (8-K), Stimmrechtsmitteilungen und andere Meldungen. Regelberichte stehen im Reiter Berichte.')}
        </p>
        <Card className="gap-0 overflow-hidden p-0 shadow-none">
          {filings.isPending ? (
            <div className="space-y-2 p-4" role="status" aria-label={t('Loading announcements', 'Mitteilungen werden geladen')}><Skeleton className="h-10" /><Skeleton className="h-10" /></div>
          ) : announcements.length === 0 ? (
            <p className="p-4 text-sm text-muted-foreground">{t('No announcements in this instance yet.', 'In dieser Instanz noch keine Mitteilungen.')}</p>
          ) : (
            <ul className="divide-y">
              {announcements.map((f) => (
                <li key={f.id} className="px-4 py-3">
                  <Link to="/filings/$id" params={{ id: f.id }} className="font-medium text-link hover:underline">{f.title}</Link>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {f.type_name ?? t('Filing', 'Bericht')} · <span className="font-mono">{f.released_at.slice(0, 10)}</span>
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </section>
    </div>
  )
}
