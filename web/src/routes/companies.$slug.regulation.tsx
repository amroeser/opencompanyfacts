import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowRight } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { SectionTitle, useCompany } from '#/components/of/company-sections'
import { RegList } from '#/components/of/regulation'
import { jurisdictionLabel, qReg } from '#/lib/regulation-api'
import { tr, useT } from '#/lib/i18n'
import { prefetchCompanyTab } from '#/lib/api'

export const Route = createFileRoute('/companies/$slug/regulation')({
  head: () => ({ meta: [{ title: tr('Regulation · Open Company Facts', 'Regulierung · Open Company Facts') }] }),
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug, (id) => [qReg.company(id)]),
  component: RegulationTab,
})

/** Regulation tab: which topics apply (with the rule that says so) and the latest publications on them. */
function RegulationTab() {
  const t = useT()
  const { company: c } = useCompany()
  const reg = useQuery({ ...qReg.company(c?.id ?? ''), enabled: !!c })
  if (!c) return null

  return (
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_var(--width-sidebar)] [&>*]:min-w-0">
      <section aria-labelledby="h-reg-items" className="space-y-3">
        <SectionTitle
          id="h-reg-items"
          action={<Link to="/regulation" className="inline-flex items-center gap-1 text-sm text-link hover:underline">{t('Regulation radar', 'Regulierungsradar')} <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}
        >
          {t(`Recent publications relevant to ${c.name}`, `Aktuelle Veröffentlichungen mit Bezug zu ${c.name}`)}
        </SectionTitle>
        <RegList items={reg.data?.items} loading={reg.isPending} error={reg.isError}
          emptyBody={t('No publication on the applicable topics in the last twelve months, or no topic applies yet.', 'Keine Veröffentlichung zu den einschlägigen Themen in den letzten zwölf Monaten, oder noch kein Thema ist einschlägig.')} />
      </section>

      <aside aria-labelledby="h-reg-applies" className="space-y-3">
        <SectionTitle id="h-reg-applies">{t('What applies, and why', 'Was gilt und warum')}</SectionTitle>
        {reg.isPending ? (
          <Card className="gap-3 p-4" role="status" aria-label={t('Loading applicability', 'Anwendbarkeit wird geladen')}><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" /></Card>
        ) : reg.data && reg.data.applicable.length > 0 ? (
          <Card className="gap-0 p-0">
            <ul className="divide-y">
              {reg.data.applicable.map((a) => (
                <li key={a.topic} className="px-4 py-3">
                  <p className="font-medium">{a.name}</p>
                  <p className="mt-0.5 text-xs text-muted-foreground">{a.jurisdictions.map((j) => jurisdictionLabel(t)[j]).join(' · ')}</p>
                  <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-sm text-muted-foreground">
                    {a.reasons.map((r) => <li key={r}>{r}</li>)}
                  </ul>
                </li>
              ))}
            </ul>
          </Card>
        ) : (
          <Card className="p-4 text-sm text-muted-foreground">{t('No rule matched this company with the data we hold.', 'Mit den vorliegenden Daten trifft keine Regel auf dieses Unternehmen zu.')}</Card>
        )}
        {reg.data?.note && <p className="text-xs text-muted-foreground">{reg.data.note}</p>}
      </aside>
    </div>
  )
}
