import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ShieldAlert } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { ScrollRegion } from '#/components/of/financial-table'
import { SeverityBadge } from '#/components/of/governance-cards'
import { IndexSelect } from '#/components/of/index-select'
import { Page } from '#/components/of/shell'
import { FLAG_LABELS, flagLabels, type Severity, gq } from '#/lib/governance-api'
import { tr, useT, numLocale } from '#/lib/i18n'

type Search = { flag?: string; severity?: Severity; index?: string }

export const Route = createFileRoute('/screener_/red-flags')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    ...(typeof s.flag === 'string' && s.flag in FLAG_LABELS ? { flag: s.flag } : {}),
    ...(s.severity === 'high' || s.severity === 'medium' || s.severity === 'low' ? { severity: s.severity } : {}),
    ...(typeof s.index === 'string' && /^[A-Za-z0-9]{1,20}$/.test(s.index) ? { index: s.index.toUpperCase() } : {}),
  }),
  head: () => ({ meta: [{ title: tr('Red flags · Open Company Facts', 'Warnsignale · Open Company Facts') }] }),
  component: RedFlagScreen,
})

/** Screener preset: companies by red flag. Signals for further reading, not accusations. */
function RedFlagScreen() {
  const t = useT()
  const { flag, severity, index } = Route.useSearch()
  const navigate = useNavigate({ from: '/screener/red-flags' })
  const set = (p: Partial<Search>) => navigate({ search: (s) => ({ ...s, ...p }), replace: true })
  const q = useQuery(gq.screen({ flag: flag ? [flag] : undefined, severity, index }))

  return (
    <Page crumbs={[{ label: 'Screener', to: '/screener' }, { label: t('Red flags', 'Warnsignale') }]}>
      <header className="max-w-3xl">
        <h1 className="font-display text-headline font-semibold">{t('Red flags', 'Warnsignale')}</h1>
        <p className="mt-2 text-muted-foreground">
          {t("Companies where a score, an SEC filing, the auditor's report, a deadline or a consistency check raised a signal. These are signals for further reading, not accusations: each flag names its rule and links to its source.",
            'Unternehmen, bei denen ein Score, eine SEC-Meldung, der Bestätigungsvermerk, eine Frist oder eine Konsistenzprüfung ein Signal ausgelöst hat. Das sind Hinweise zum Weiterlesen, keine Vorwürfe: Jedes Signal nennt seine Regel und verweist auf seine Quelle.')}
        </p>
      </header>

      <Card className="mt-6 grid gap-4 p-4 shadow-none sm:grid-cols-3">
        <label className="grid gap-1.5 text-sm">
          <span className="font-medium">{t('Flag', 'Signal')}</span>
          <select name="flag" value={flag ?? ''} onChange={(e) => set({ flag: e.target.value || undefined })} className="h-9 text-base md:text-sm rounded-md border border-input bg-background px-2 text-foreground">
            <option value="">{t('Any flag', 'Jedes Signal')}</option>
            {Object.entries(flagLabels(t)).map(([k, v]) => (
              <option key={k} value={k}>{v}{q.data?.flag_counts[k] != null ? ` (${q.data.flag_counts[k]})` : ''}</option>
            ))}
          </select>
        </label>
        <label className="grid gap-1.5 text-sm">
          <span className="font-medium">{t('Minimum severity', 'Mindestschwere')}</span>
          <select name="severity" value={severity ?? ''} onChange={(e) => set({ severity: (e.target.value || undefined) as Severity | undefined })} className="h-9 text-base md:text-sm rounded-md border border-input bg-background px-2 text-foreground">
            <option value="">{t('Any', 'Beliebig')}</option>
            <option value="medium">{t('Medium and high', 'Mittel und hoch')}</option>
            <option value="high">{t('High only', 'Nur hoch')}</option>
          </select>
        </label>
        {/* the index list comes from the API, like on the screener and the company directory */}
        <IndexSelect id="rf-index" className="space-y-1.5" value={index} onChange={(v) => set({ index: v })} />
      </Card>

      <div className="mt-6">
        {q.isPending ? (
          <div role="status" aria-label={t('Loading companies', 'Unternehmen werden geladen')} className="space-y-2"><Skeleton className="h-12" /><Skeleton className="h-12" /><Skeleton className="h-12" /></div>
        ) : q.isError ? (
          <p className="text-sm text-danger">{t('The list could not be loaded.', 'Die Liste konnte nicht geladen werden.')}</p>
        ) : q.data.items.length === 0 ? (
          <Card className="p-0 shadow-none">
            <EmptyState icon={<ShieldAlert className="size-5" aria-hidden="true" />} title={t('No company matches', 'Kein Unternehmen gefunden')} body={t('Choose another flag, a lower severity or all companies.', 'Wählen Sie ein anderes Signal, eine niedrigere Schwere oder alle Unternehmen.')} />
          </Card>
        ) : (
          <>
            <p className="mb-2 text-sm text-muted-foreground" aria-live="polite">{t(`${q.data.total.toLocaleString(numLocale())} companies`, `${q.data.total.toLocaleString(numLocale())} Unternehmen`)}</p>
            <ScrollRegion className="overflow-hidden rounded-lg border bg-card" label={t('Companies with red flags, scrolls sideways', 'Unternehmen mit Warnsignalen, seitlich scrollbar')}>
              <table className="w-full min-w-[560px] text-sm">
                <caption className="sr-only">{t('Companies with red flags, most severe first', 'Unternehmen mit Warnsignalen, schwerste zuerst')}</caption>
                <thead className="bg-muted/60 text-left">
                  <tr>
                    <th scope="col" className="min-w-[200px] px-3 py-2 font-medium">{t('Company', 'Unternehmen')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('Country', 'Land')}</th>
                    <th scope="col" className="px-3 py-2 font-medium">{t('Flags', 'Signale')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {q.data.items.map((r) => (
                    <tr key={r.company_id} className="align-top">
                      <td className="px-3 py-2">
                        <Link to="/companies/$slug" params={{ slug: r.slug }} className="font-medium text-link hover:underline">{r.name}</Link>
                      </td>
                      <td className="px-3 py-2 font-mono text-xs" translate="no">{r.country_code ?? '—'}</td>
                      <td className="px-3 py-2">
                        <ul className="space-y-1">
                          {r.flags.map((f) => (
                            <li key={`${f.flag}-${f.fiscal_year ?? 0}`} className="flex items-baseline gap-2">
                              <SeverityBadge severity={f.severity} />
                              <span>{f.title}{f.fiscal_year ? <span className="ml-1.5 font-mono text-xs text-muted-foreground">FY{f.fiscal_year}</span> : null}</span>
                            </li>
                          ))}
                        </ul>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollRegion>
          </>
        )}
      </div>
    </Page>
  )
}
