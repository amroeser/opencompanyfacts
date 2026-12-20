import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ExternalLink, Users } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { SectionTitle, useCompany } from '#/components/of/company-sections'
import { EmptyState, FilterChip } from '#/components/of/data'
import { SupplyChainSection } from '#/components/of/bank-cards'
import { PeopleSection } from '#/components/of/governance-cards'
import { num, qm, usd } from '#/lib/market-api'
import { prefetchCompanyTab } from '#/lib/api'
import { fixed } from '#/lib/format'
import { tr, useT } from '#/lib/i18n'

type Search = { code?: 'P' | 'S' }

export const Route = createFileRoute('/companies/$slug/ownership')({
  validateSearch: (s: Record<string, unknown>): Search => (s.code === 'P' || s.code === 'S' ? { code: s.code } : {}),
  head: () => ({ meta: [{ title: tr('Ownership · Open Company Facts', 'Eigentümer · Open Company Facts') }] }),
  loaderDeps: ({ search }) => ({ code: search.code }),
  loader: ({ context, params, deps }) =>
    prefetchCompanyTab(context.queryClient, params.slug, (id) => [qm.holders(id), qm.insiders(id, deps.code)]),
  component: OwnershipTab,
})

/** Institutional holders (SEC 13F) and insider transactions (SEC Forms 3/4/5). US-listed securities only. */
function OwnershipTab() {
  const t = useT()
  const { company: c } = useCompany()
  const { code } = Route.useSearch()
  const navigate = Route.useNavigate()
  const holders = useQuery({ ...qm.holders(c?.id ?? ''), enabled: !!c })
  const insiders = useQuery({ ...qm.insiders(c?.id ?? '', code), enabled: !!c })
  if (!c) return null
  const h = holders.data

  return (
    <div className="space-y-10">
      <PeopleSection slug={c.slug} name={c.name} />
      <SupplyChainSection slug={c.slug} name={c.name} />
      <section aria-labelledby="h-holders" className="space-y-3">
        <SectionTitle id="h-holders" action={<Link to="/managers" className="text-sm text-link hover:underline">{t('Browse well-known investors', 'Bekannte Investoren ansehen')}</Link>}>
          {t('Institutional holders', 'Institutionelle Anteilseigner')}
        </SectionTitle>
        {holders.isPending ? (
          <div role="status" aria-label={t('Loading holders', 'Anteilseigner werden geladen')} className="space-y-2"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10" /></div>
        ) : !h || h.items.length === 0 ? (
          <Card className="p-0 shadow-none">
            <EmptyState icon={<Users className="size-5" aria-hidden="true" />} title={t('No 13F holdings for this company', 'Keine 13F-Bestände für dieses Unternehmen')}
              body={t('Form 13F covers US-listed securities (including ADRs). Companies listed only outside the US have no 13F holders.', 'Form 13F erfasst US-börsennotierte Wertpapiere (einschließlich ADRs). Unternehmen, die nur außerhalb der USA notiert sind, haben keine 13F-Anteilseigner.')} />
          </Card>
        ) : (
          <>
            <p className="text-sm text-muted-foreground">
              {t('Quarter ended ', 'Quartalsende ')}<span className="font-mono">{h.period_end}</span>: <strong className="font-mono">{num(h.holders_total)}</strong>{t(' reporting managers,', ' meldende Vermögensverwalter,')}
              {t('total reported value ', 'gemeldeter Gesamtwert ')}<strong className="font-mono">{usd(h.value_total_usd)}</strong>{t('. Top 25 by value.', '. Die 25 größten nach Wert.')}
            </p>
            <Card className="gap-0 overflow-x-auto p-0 shadow-none">
              <table className="w-full min-w-[620px] text-sm">
                <caption className="sr-only">{t(`Top institutional holders of ${c.name}`, `Größte institutionelle Anteilseigner von ${c.name}`)}</caption>
                <thead className="bg-muted">
                  <tr>
                    <th scope="col" className="caps px-4 py-2.5 text-left font-medium">{t('Manager', 'Verwalter')}</th>
                    <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Value', 'Wert')}</th>
                    <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Shares', 'Aktien')}</th>
                    <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Share of 13F value', 'Anteil am 13F-Wert')}</th>
                    <th scope="col" className="caps px-4 py-2.5 text-right font-medium">{t('Change (shares)', 'Veränderung (Aktien)')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {h.items.map((x) => (
                    <tr key={x.manager_cik}>
                      <th scope="row" className="px-4 py-2.5 text-left font-normal">
                        <Link to="/managers/$cik" params={{ cik: x.manager_cik }} className="text-link hover:underline">{x.manager_name}</Link>
                        {x.is_curated && <span className="ml-2 rounded-sm bg-brand-soft px-1.5 text-xs text-brand">{t('featured', 'ausgewählt')}</span>}
                      </th>
                      <td className="px-4 py-2.5 text-right font-mono">{usd(x.value_usd)}</td>
                      <td className="px-4 py-2.5 text-right font-mono">{num(x.shares)}</td>
                      <td className="px-4 py-2.5 text-right font-mono">{x.share_of_13f_value !== null ? `${fixed(x.share_of_13f_value * 100, 2)} %` : '—'}</td>
                      <td className="px-4 py-2.5 text-right font-mono">{x.change_shares === null ? '—' : `${x.change_shares > 0 ? '+' : ''}${num(x.change_shares)}`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <p className="text-xs text-muted-foreground">
              {h.note} {t('Source:', 'Quelle:')} <a href={h.source.url} target="_blank" rel="noopener noreferrer" className="text-link underline">{h.source.name}</a> ({h.source.licence}).
            </p>
          </>
        )}
      </section>

      <section aria-labelledby="h-insiders" className="space-y-3">
        <SectionTitle id="h-insiders">{t('Insider transactions', 'Insidergeschäfte')}</SectionTitle>
        <div className="flex flex-wrap gap-2" role="group" aria-label={t('Filter insider transactions', 'Insidergeschäfte filtern')}>
          <FilterChip label={t('All', 'Alle')} count={insiders.data && !code ? num(insiders.data.total) : ''} pressed={!code} onPressedChange={() => navigate({ search: {} })} />
          <FilterChip label={t('Purchases', 'Käufe')} count="" pressed={code === 'P'} onPressedChange={() => navigate({ search: { code: 'P' } })} />
          <FilterChip label={t('Sales', 'Verkäufe')} count="" pressed={code === 'S'} onPressedChange={() => navigate({ search: { code: 'S' } })} />
        </div>
        {insiders.isPending ? (
          <div role="status" aria-label={t('Loading insider transactions', 'Insidergeschäfte werden geladen')} className="space-y-2"><Skeleton className="h-10" /><Skeleton className="h-10" /></div>
        ) : !insiders.data || insiders.data.items.length === 0 ? (
          <Card className="p-0 shadow-none">
            <EmptyState icon={<Users className="size-5" aria-hidden="true" />} title={t('No insider transactions', 'Keine Insidergeschäfte')}
              body={t("Only US issuers file Forms 3, 4 and 5. EU directors' dealings are not included yet.", 'Nur US-Emittenten reichen die Formulare 3, 4 und 5 ein. Directors’ Dealings aus der EU sind noch nicht enthalten.')} />
          </Card>
        ) : (
          <>
            <Card className="gap-0 overflow-x-auto p-0 shadow-none">
              <table className="w-full min-w-[760px] text-sm">
                <caption className="sr-only">{t(`Insider transactions at ${c.name}, newest first`, `Insidergeschäfte bei ${c.name}, neueste zuerst`)}</caption>
                <thead className="bg-muted">
                  <tr>
                    {[t('Date', 'Datum'), t('Person', 'Person'), t('Role', 'Funktion'), t('Transaction', 'Geschäft'), t('Shares', 'Aktien'), t('Price', 'Kurs'), t('Value', 'Wert'), t('Filing', 'Meldung')].map((h, i) => (
                      <th key={h} scope="col" className={`caps px-3 py-2.5 font-medium ${i >= 4 && i <= 6 ? 'text-right' : 'text-left'}`}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {insiders.data.items.map((tx) => (
                    <tr key={`${tx.accession}-${tx.transaction_date}-${tx.shares}-${tx.price}-${tx.security_title}`}>
                      <td className="whitespace-nowrap px-3 py-2 font-mono">{tx.transaction_date ?? '—'}</td>
                      <td className="px-3 py-2">{tx.person_name}</td>
                      <td className="px-3 py-2 text-muted-foreground">{tx.relationship ?? '—'}</td>
                      <td className="px-3 py-2">
                        <span className={tx.transaction_code === 'P' ? 'text-success' : tx.transaction_code === 'S' ? 'text-danger' : ''}>{tx.code_label ?? tx.transaction_code ?? '—'}</span>
                      </td>
                      <td className="px-3 py-2 text-right font-mono">{num(tx.shares)}</td>
                      <td className="px-3 py-2 text-right font-mono">{tx.price !== null ? fixed(tx.price, 2) : '—'}</td>
                      <td className="px-3 py-2 text-right font-mono">{usd(tx.value)}</td>
                      <td className="px-3 py-2">
                        <a href={tx.filing_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-link hover:underline">
                          {t('Form', 'Formular')} {tx.form} <ExternalLink className="size-3" aria-hidden="true" /><span className="sr-only">{t('(opens SEC, new tab)', '(öffnet SEC, neuer Tab)')}</span>
                        </a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <p className="text-xs text-muted-foreground">
              {insiders.data.note} {t('Source:', 'Quelle:')} <a href={insiders.data.source.url} target="_blank" rel="noopener noreferrer" className="text-link underline">{insiders.data.source.name}</a> ({insiders.data.source.licence}).
            </p>
          </>
        )}
      </section>
    </div>
  )
}
