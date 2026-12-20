import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { Building2, X } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { CompanyLogo } from '#/components/of/company-logo'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { IndexSelect } from '#/components/of/index-select'
import { ScrollRegion } from '#/components/of/financial-table'
import { API_URL } from '#/lib/api'
import { tr, useT, numLocale, apiFetch } from '#/lib/i18n'
import { flattenTree, qOics } from '#/lib/oics-api'

/* ---------- API (company directory) ---------- */
interface CompanyRow {
  id: string; slug: string; name: string; country_code: string | null; country_name: string | null; lei: string | null
  industry: string | null; filings: number; latest_filing_at: string | null; has_financials: boolean; has_text: boolean; ticker?: string | null; logo_url?: string | null
}
interface Facet { value: string; label: string; count: number }

async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new Error(String(res.status))
  return res.json() as Promise<T>
}

/* ---------- typed URL state ---------- */
type Sort = 'filings' | 'name' | 'latest'
interface Search { q?: string; country?: string; industry?: string; oics?: string; index?: string; data?: 'financials' | 'text'; sort?: Sort; page?: number }
const PAGE = 50

export const Route = createFileRoute('/companies/')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    q: typeof s.q === 'string' && s.q ? s.q.slice(0, 100) : undefined,
    country: typeof s.country === 'string' && /^[A-Z]{2}(,[A-Z]{2})*$/.test(s.country) ? s.country : undefined,
    industry: typeof s.industry === 'string' && s.industry ? s.industry.slice(0, 120) : undefined,
    oics: typeof s.oics === 'string' && /^[A-Z]{2}(\.[A-Z]{2,3}){0,3}$/.test(s.oics) ? s.oics : undefined,
    index: typeof s.index === 'string' && /^[A-Z0-9]{2,12}$/.test(s.index) ? s.index : undefined,
    data: s.data === 'financials' || s.data === 'text' ? s.data : undefined,
    sort: s.sort === 'name' || s.sort === 'latest' ? s.sort : undefined,
    page: typeof s.page === 'number' && s.page > 1 ? Math.floor(s.page) : undefined,
  }),
  head: () => ({ meta: [{ title: tr('Companies · Open Company Facts', 'Unternehmen · Open Company Facts') }] }),
  component: CompaniesPage,
})

function CompaniesPage() {
  const t = useT()
  const search = Route.useSearch()
  const navigate = useNavigate({ from: '/companies/' })
  const set = (patch: Partial<Search>) => navigate({ search: (s: Search) => ({ ...s, ...patch, page: patch.page }), replace: true })
  const [draft, setDraft] = useState(search.q ?? '')
  useEffect(() => setDraft(search.q ?? ''), [search.q])
  // debounce typing into the URL
  useEffect(() => {
    const tm = setTimeout(() => { if ((draft || undefined) !== search.q) set({ q: draft || undefined }) }, 300)
    return () => clearTimeout(tm)
  }, [draft])

  const page = search.page ?? 1
  const params = new URLSearchParams({ limit: String(PAGE), offset: String((page - 1) * PAGE), sort: search.sort ?? 'filings' })
  if (search.q) params.set('q', search.q)
  if (search.country) params.set('country', search.country)
  if (search.industry) params.set('industry', search.industry)
  if (search.oics) params.set('oics', search.oics)
  if (search.index) params.set('index', search.index)
  if (search.data === 'financials') params.set('has_financials', 'true')
  if (search.data === 'text') params.set('has_text', 'true')

  const list = useQuery({
    queryKey: ['companies', params.toString()],
    queryFn: () => getJson<{ total: number; items: CompanyRow[] }>(`/v1/companies?${params}`),
    placeholderData: keepPreviousData,
  })
  const facets = useQuery({ queryKey: ['company-facets'], queryFn: () => getJson<{ countries: Facet[]; industries: Facet[] }>('/v1/company-facets'), staleTime: 300_000 })
  const total = list.data?.total ?? 0
  const pages = Math.max(1, Math.ceil(total / PAGE))
  const active = [search.q, search.country, search.industry, search.oics, search.index, search.data].filter(Boolean).length
  const oicsTree = useQuery(qOics.tree())

  return (
    <Page>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-headline font-semibold">{t('Companies', 'Unternehmen')}</h1>
          <p className="mt-2 max-w-[60ch] text-muted-foreground">{t('Every issuer in this instance, from European ESEF filers to US SEC registrants and German index companies.', 'Alle Emittenten dieser Instanz, von europäischen ESEF-Berichterstattern über bei der SEC registrierte US-Unternehmen bis zu deutschen Indexwerten.')}</p>
        </div>
        <p className="font-mono text-sm text-muted-foreground" aria-live="polite">
          {list.isPending ? t('Loading…', 'Wird geladen…') : t(`${total.toLocaleString(numLocale())} companies`, `${total.toLocaleString(numLocale())} Unternehmen`)}
        </p>
      </header>

      <form role="search" className="mt-6 grid gap-4 rounded-lg border p-4 md:grid-cols-3 xl:grid-cols-[2fr_1fr_1fr_1fr_1fr_1fr_1fr] [&>*]:min-w-0" onSubmit={(e) => e.preventDefault()}>
        <div className="space-y-1">
          <Label htmlFor="cq">{t('Name, LEI or CIK', 'Name, LEI oder CIK')}</Label>
          <Input id="cq" name="q" type="search" autoComplete="off" spellCheck={false} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t('e.g. Siemens, 529900…', 'z. B. Siemens, 529900…')} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="cc">{t('Country', 'Land')}</Label>
          <select id="cc" name="country" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={search.country ?? ''} onChange={(e) => set({ country: e.target.value || undefined })}>
            <option value="">{t('All countries', 'Alle Länder')}</option>
            {facets.data?.countries.map((f) => <option key={f.value} value={f.value}>{f.label} ({f.count.toLocaleString(numLocale())})</option>)}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="ci">{t('Industry', 'Branche')}</Label>
          <select id="ci" name="industry" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={search.industry ?? ''} onChange={(e) => set({ industry: e.target.value || undefined })}>
            <option value="">{t('All industries', 'Alle Branchen')}</option>
            {facets.data?.industries.map((f) => <option key={f.value} value={f.value}>{f.label} ({f.count})</option>)}
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="co">{t('OICS industry', 'OICS-Branche')}</Label>
          <select id="co" name="oics" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={search.oics ?? ''} onChange={(e) => set({ oics: e.target.value || undefined })}>
            <option value="">{t('All (OICS)', 'Alle (OICS)')}</option>
            {oicsTree.data && flattenTree(oicsTree.data.sectors).filter((n) => n.depth <= 2 && n.companies > 0).map((n) => (
              <option key={n.code} value={n.code}>{`${'\u00a0\u00a0'.repeat(n.depth)}${n.name} (${n.companies})`}</option>
            ))}
          </select>
        </div>
        <IndexSelect id="cx" value={search.index} onChange={(v) => set({ index: v })} />
        <div className="space-y-1">
          <Label htmlFor="cd">{t('Data available', 'Verfügbare Daten')}</Label>
          <select id="cd" name="data" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={search.data ?? ''} onChange={(e) => set({ data: (e.target.value || undefined) as Search['data'] })}>
            <option value="">{t('Any', 'Beliebig')}</option>
            <option value="financials">{t('Has financials', 'Mit Finanzdaten')}</option>
            <option value="text">{t('Has searchable text', 'Mit durchsuchbarem Text')}</option>
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="cs">{t('Sort by', 'Sortieren nach')}</Label>
          <select id="cs" name="sort" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={search.sort ?? 'filings'} onChange={(e) => set({ sort: e.target.value as Sort })}>
            <option value="filings">{t('Most filings', 'Meiste Berichte')}</option>
            <option value="latest">{t('Latest filing', 'Neuester Bericht')}</option>
            <option value="name">{t('Name (A–Z)', 'Name (A–Z)')}</option>
          </select>
        </div>
        {active > 0 && (
          <div className="md:col-span-3 xl:col-span-7">
            <Button type="button" variant="ghost" size="sm" onClick={() => { setDraft(''); navigate({ search: {}, replace: true }) }}>
              <X aria-hidden="true" />{active === 1 ? t('Clear 1 filter', '1 Filter zurücksetzen') : t(`Clear ${active} filters`, `${active} Filter zurücksetzen`)}
            </Button>
          </div>
        )}
      </form>

      <Card className="mt-6 gap-0 overflow-hidden p-0">
        {list.isError ? (
          <EmptyState icon={<Building2 className="size-5" aria-hidden="true" />} title={t('The company list could not be loaded', 'Die Unternehmensliste konnte nicht geladen werden')} body={t('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')} />
        ) : list.isPending ? (
          <div className="space-y-3 p-4" role="status" aria-label={t('Loading companies', 'Unternehmen werden geladen')}>{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
        ) : list.data && list.data.items.length === 0 ? (
          <EmptyState icon={<Building2 className="size-5" aria-hidden="true" />} title={t('No company matches these filters', 'Kein Unternehmen passt zu diesen Filtern')} body={t('Remove a filter or search for another name.', 'Einen Filter entfernen oder nach einem anderen Namen suchen.')} />
        ) : (
          <ScrollRegion label={t('Companies, scrolls sideways', 'Unternehmen, seitlich scrollbar')}>
            <table className="w-full min-w-[760px] text-sm">
              <caption className="sr-only">{t(`Companies, page ${page} of ${pages}`, `Unternehmen, Seite ${page} von ${pages}`)}</caption>
              <thead className="bg-muted">
                <tr>
                  <th scope="col" className="caps min-w-[240px] px-4 py-3 text-left font-medium">{t('Company', 'Unternehmen')}</th>
                  <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Country', 'Land')}</th>
                  <th scope="col" className="caps w-[22%] px-4 py-3 text-left font-medium">{t('Industry', 'Branche')}</th>
                  <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Filings', 'Berichte')}</th>
                  <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Latest', 'Neuester')}</th>
                  <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Data', 'Daten')}</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {list.data?.items.map((c) => (
                  <tr key={c.id} className="hover:bg-muted/50">
                    <td className="px-4 py-2.5">
                      <span className="flex items-center gap-3">
                        <CompanyLogo name={c.name} logoUrl={c.logo_url} size="sm" />
                        <span className="min-w-0">
                          <Link to="/companies/$slug" params={{ slug: c.slug }} preload="intent" className="font-medium hover:text-link">{c.name}</Link>
                          <span className="block font-mono text-xs text-subtle" translate="no">{c.ticker ?? c.lei ?? ''}</span>
                        </span>
                      </span>
                    </td>
                    <td className="px-4 py-2.5 whitespace-nowrap text-muted-foreground">{c.country_name ?? c.country_code ?? '—'}</td>
                    <td className="px-4 py-2.5 text-muted-foreground">{c.industry ?? '—'}</td>
                    <td className="px-4 py-2.5 text-right font-mono tabular-nums">{c.filings.toLocaleString(numLocale())}</td>
                    <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap text-muted-foreground">{c.latest_filing_at?.slice(0, 10) ?? '—'}</td>
                    <td className="px-4 py-2.5">
                      {/* Categories, not status: neutral outline tags on one line. */}
                      <span className="flex gap-1 whitespace-nowrap">
                        {c.has_financials && <span className="rounded-sm border px-1.5 text-xs text-muted-foreground">{t('Financials', 'Finanzdaten')}</span>}
                        {c.has_text && <span className="rounded-sm border px-1.5 text-xs text-muted-foreground">{t('Text', 'Text')}</span>}
                        {!c.has_financials && !c.has_text && <span className="text-xs text-subtle">{t('Metadata', 'Metadaten')}</span>}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        )}
      </Card>

      {pages > 1 && (
        <nav aria-label={t('Pagination', 'Seitennavigation')} className="mt-4 flex items-center justify-between gap-4">
          <Button variant="outline" disabled={page <= 1} onClick={() => set({ page: page - 1 > 1 ? page - 1 : undefined })}>{t('Previous', 'Zurück')}</Button>
          <span className="font-mono text-sm text-muted-foreground">{t('Page', 'Seite')} {page} {t('of', 'von')} {pages.toLocaleString(numLocale())}</span>
          <Button variant="outline" disabled={page >= pages} onClick={() => set({ page: page + 1 })}>{t('Next', 'Weiter')}</Button>
        </nav>
      )}
    </Page>
  )
}
