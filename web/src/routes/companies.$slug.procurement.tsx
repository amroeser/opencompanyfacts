import { useQuery } from '@tanstack/react-query'
import { createFileRoute } from '@tanstack/react-router'
import { ExternalLink } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { SectionTitle, useCompany } from '#/components/of/company-sections'
import { money } from '#/lib/analysis-api'
import { prefetchCompanyTab } from '#/lib/api'
import { pct } from '#/lib/indices-api'
import { type ProcGroup, type ProcPart, qProcurement, SOURCE_LABEL } from '#/lib/procurement-api'
import { numLocale, tr, useT } from '#/lib/i18n'

export const Route = createFileRoute('/companies/$slug/procurement')({
  head: () => ({ meta: [{ title: tr('Public contracts · Open Company Facts', 'Öffentliche Aufträge · Open Company Facts') }] }),
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug, (id) => [qProcurement.company(id)]),
  component: ProcurementTab,
})

const day = (d: string | null) => (d ? new Date(`${d}T00:00:00Z`).toLocaleDateString(numLocale(), { timeZone: 'UTC' }) : '—')
const parts = (ps: ProcPart[]) =>
  ps.filter((p) => p.amount != null).map((p) => `${money(p.amount, p.currency)} (${SOURCE_LABEL[p.source]})`).join(' · ') || '—'

function GroupList({ rows, label }: { rows: ProcGroup[]; label: (g: ProcGroup) => string }) {
  return (
    <ul className="divide-y text-sm">
      {rows.slice(0, 10).map((g) => (
        <li key={`${g.source}-${label(g)}-${g.currency}`} className="flex items-baseline justify-between gap-3 px-4 py-2">
          <span className="min-w-0 truncate" title={label(g)}>{label(g)}</span>
          <span className="shrink-0 tabular-nums text-muted-foreground">{money(g.amount, g.currency)} · {g.awards}</span>
        </li>
      ))}
    </ul>
  )
}

function ProcurementTab() {
  const t = useT()
  const { company: c } = useCompany()
  const q = useQuery({ ...qProcurement.company(c?.id ?? ''), enabled: !!c })
  if (!c) return null
  const d = q.data

  return (
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_var(--width-sidebar)] [&>*]:min-w-0">
      <div className="space-y-8">
        <section aria-labelledby="h-proc-years" className="space-y-3">
          <SectionTitle id="h-proc-years">{t(`Public contracts awarded to ${c.name}`, `Öffentliche Aufträge an ${c.name}`)}</SectionTitle>
          {q.isPending ? (
            <Card className="gap-3 p-4" role="status" aria-label={t('Loading public contracts', 'Öffentliche Aufträge werden geladen')}><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" /></Card>
          ) : q.isError || !d ? (
            <Card className="p-4 text-sm text-muted-foreground">{t('Public contracts could not be loaded.', 'Öffentliche Aufträge konnten nicht geladen werden.')}</Card>
          ) : d.by_year.length === 0 && d.suppliers.length > 0 ? (
            <Card className="p-4 text-sm text-muted-foreground">
              {t('No award in the period the sources are loaded for; older awards that changed recently are listed below.',
                'Kein Auftrag im geladenen Zeitraum der Quellen; ältere Aufträge, die zuletzt geändert wurden, stehen unten.')}
            </Card>
          ) : d.by_year.length === 0 ? (
            <Card className="p-4 text-sm text-muted-foreground">
              {t('No awarded contract is linked to this company.', 'Diesem Unternehmen ist kein vergebener Auftrag zugeordnet.')}
              {d.review_candidates > 0 && (
                <> {t(`${d.review_candidates} supplier name(s) could belong to it, but also to another company: they are not counted.`,
                  `${d.review_candidates} Lieferantenname(n) könnten dazugehören, aber auch zu einem anderen Unternehmen: Sie werden nicht gezählt.`)}</>
              )}
            </Card>
          ) : (
            <Card className="gap-0 overflow-x-auto p-0">
              <table className="w-full text-sm">
                <caption className="sr-only">{t('Awarded value per year', 'Vergebener Wert je Jahr')}</caption>
                <thead className="text-left text-xs text-muted-foreground">
                  <tr className="border-b">
                    <th scope="col" className="px-4 py-2 font-medium">{t('Year', 'Jahr')}</th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">{t('Awards', 'Aufträge')}</th>
                    <th scope="col" className="px-4 py-2 font-medium">{t('Value', 'Wert')}</th>
                    <th scope="col" className="px-4 py-2 text-right font-medium">{t('Share of revenue', 'Anteil am Umsatz')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {[...d.by_year].reverse().map((y) => (
                    <tr key={y.year}>
                      <th scope="row" className="px-4 py-2 text-left font-medium tabular-nums">{y.year}</th>
                      <td className="px-4 py-2 text-right tabular-nums">{y.awards}</td>
                      <td className="px-4 py-2 tabular-nums">{parts(y.parts)}</td>
                      <td className="px-4 py-2 text-right tabular-nums" title={y.note ?? undefined}>{y.share_of_revenue != null ? pct(y.share_of_revenue, 2) : '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
          {d && d.by_year.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {t('Share of revenue: awards of the calendar year against the revenue of the fiscal year with the same number, at the ECB rate of the year end. Indicative: a multi-year contract counts fully in the year it was awarded.',
                'Anteil am Umsatz: Aufträge des Kalenderjahres gegen den Umsatz des Geschäftsjahres mit derselben Zahl, zum EZB-Kurs am Jahresende. Nur ein Anhaltspunkt: Ein mehrjähriger Auftrag zählt ganz im Jahr seiner Vergabe.')}
            </p>
          )}
        </section>

        {d && (d.by_agency.length > 0 || d.by_category.length > 0) && (
          <div className="grid gap-6 md:grid-cols-2">
            <section aria-labelledby="h-proc-agency" className="space-y-3">
              <SectionTitle id="h-proc-agency">{t('Buyers', 'Auftraggeber')}</SectionTitle>
              <Card className="gap-0 p-0"><GroupList rows={d.by_agency} label={(g) => g.agency ?? '—'} /></Card>
            </section>
            <section aria-labelledby="h-proc-cat" className="space-y-3">
              <SectionTitle id="h-proc-cat">{t('Categories', 'Kategorien')}</SectionTitle>
              <Card className="gap-0 p-0">
                <GroupList rows={d.by_category} label={(g) => `${(g.category_scheme ?? '').toUpperCase()} ${g.category_code ?? ''}${g.category_label ? ` · ${g.category_label}` : ''}`} />
              </Card>
            </section>
          </div>
        )}

        {d && d.awards.length > 0 && (
          <section aria-labelledby="h-proc-awards" className="space-y-3">
            <SectionTitle id="h-proc-awards">{t('Latest awards', 'Neueste Aufträge')}</SectionTitle>
            <Card className="gap-0 p-0">
              <ul className="divide-y">
                {d.awards.map((a) => (
                  <li key={`${a.source}-${a.award_ref}-${a.supplier_name}`} className="px-4 py-3 text-sm">
                    <div className="flex items-baseline justify-between gap-3">
                      <p className="min-w-0 font-medium">
                        {a.source_url ? (
                          <a href={a.source_url} target="_blank" rel="noreferrer" className="inline-flex items-baseline gap-1 text-link hover:underline">
                            <span className="line-clamp-2">{a.title ?? a.award_ref}</span><ExternalLink className="size-3 shrink-0" aria-hidden="true" />
                          </a>
                        ) : (a.title ?? a.award_ref)}
                      </p>
                      <span className="shrink-0 tabular-nums" title={a.basis_label}>
                        {a.amount != null ? money(a.amount, a.currency) : t(`no value (${a.winners} winners)`, `kein Wert (${a.winners} Zuschläge)`)}
                      </span>
                    </div>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {day(a.award_date)} · {a.agency ?? a.buyer_name ?? '—'}{a.buyer_country ? ` (${a.buyer_country})` : ''} · {SOURCE_LABEL[a.source]} · {t('supplier', 'Lieferant')}: {a.supplier_name}
                    </p>
                  </li>
                ))}
              </ul>
            </Card>
          </section>
        )}
      </div>

      <aside aria-labelledby="h-proc-suppliers" className="space-y-3">
        <SectionTitle id="h-proc-suppliers">{t('Linked supplier names', 'Zugeordnete Lieferantennamen')}</SectionTitle>
        {d && d.suppliers.length > 0 ? (
          <Card className="gap-0 p-0">
            <ul className="divide-y text-sm">
              {d.suppliers.map((s) => (
                <li key={`${s.source}-${s.name}-${s.country_code}`} className="px-4 py-2">
                  <p className="font-medium">{s.name}{s.country_code ? ` (${s.country_code})` : ''}</p>
                  <p className="text-xs text-muted-foreground">{SOURCE_LABEL[s.source]} · {s.method_label ?? s.match_method} · {s.awards}</p>
                </li>
              ))}
            </ul>
          </Card>
        ) : (
          <Card className="p-4 text-sm text-muted-foreground">{t('None yet.', 'Noch keine.')}</Card>
        )}
        {d && (
          <div className="space-y-2 text-xs text-muted-foreground">
            <p>{d.note}</p>
            {d.coverage.map((cv) => (
              <p key={cv.source}>{cv.name}: {day(cv.covered_from)} – {day(cv.covered_to)}. {cv.licence}</p>
            ))}
          </div>
        )}
      </aside>
    </div>
  )
}
