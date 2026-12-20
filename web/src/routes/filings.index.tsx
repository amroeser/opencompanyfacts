import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { FileX, SlidersHorizontal, TriangleAlert } from 'lucide-react'
import { useMemo } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '#/components/ui/sheet'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { type ActiveChip, ActiveFilterChips, activeFilterCount, type CountryOption, FilingFilterPanel } from '#/components/of/filing-filters'
import { countryName, FilingTable } from '#/components/of/filing-table'
import { Page } from '#/components/of/shell'
import { API_URL, ApiError, FILE_FORMATS, type FilingFilters, type FilingPage, filingsQueryString, parseFormats, parseTypes, qc } from '#/lib/api'
import { numLocale, tr, useLang, useT, apiFetch } from '#/lib/i18n'

const PAGE = 25
const DATE = /^\d{4}-\d{2}-\d{2}$/
const str = (v: unknown, max = 100) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, max) : undefined)

/** URL shape: lists as readable comma lists (`country=DK,FI&type=AR,SR&format=pdf`), not JSON arrays. */
type FilingSearch = Omit<FilingFilters, 'country' | 'type' | 'format'> & { country?: string; type?: string; format?: string }
const LIST_KEYS = ['country', 'type', 'format'] as const
function toFilters(s: FilingSearch): FilingFilters {
  const out: FilingFilters = { from: s.from, to: s.to, company_q: s.company_q }
  for (const k of LIST_KEYS) if (s[k]) out[k] = s[k]?.split(',')
  return Object.fromEntries(Object.entries(out).filter(([, v]) => v !== undefined)) as FilingFilters
}
function toSearch(f: FilingFilters): FilingSearch {
  const out: FilingSearch = { from: f.from, to: f.to, company_q: f.company_q }
  for (const k of LIST_KEYS) if (f[k]?.length) out[k] = f[k]?.join(',')
  return Object.fromEntries(Object.entries(out).filter(([, v]) => v !== undefined)) as FilingSearch
}

/** Typed, validated search params: every filter lives in the URL (shareable, back button works). */
function validateSearch(s: Record<string, unknown>): FilingSearch {
  return toSearch(parseFilters(s))
}

function parseFilters(s: Record<string, unknown>): FilingFilters {
  const raw = Array.isArray(s.country) ? s.country : typeof s.country === 'string' ? s.country.split(',') : []
  const country = raw.filter((c): c is string => typeof c === 'string' && /^[A-Za-z]{2}$/.test(c)).map((c) => c.toUpperCase())
  const from = str(s.from, 10)
  const to = str(s.to, 10)
  const out: FilingFilters = {}
  if (country.length) out.country = [...new Set(country)].sort()
  const type = parseTypes(s.type)
  if (type) out.type = type
  const format = parseFormats(s.format)
  if (format) out.format = format
  if (from && DATE.test(from)) out.from = from
  if (to && DATE.test(to)) out.to = to
  if (str(s.company_q)) out.company_q = str(s.company_q)
  return out
}

export const Route = createFileRoute('/filings/')({
  validateSearch,
  head: () => ({ meta: [{ title: tr('Filings · Open Company Facts', 'Veröffentlichungen · Open Company Facts') }] }),
  component: FilingsPage,
})

async function fetchPage(f: FilingFilters, offset: number): Promise<FilingPage> {
  const res = await apiFetch(`${API_URL}/v1/filings?${filingsQueryString(f, offset, PAGE)}`)
  if (!res.ok) throw new ApiError(res.status, `${res.status} ${res.statusText}`)
  return res.json()
}

/** S04: newest filings across all companies, with filters. */
function FilingsPage() {
  const t = useT()
  const [lang] = useLang()
  const filters = toFilters(Route.useSearch())
  const navigate = useNavigate({ from: '/filings/' })
  const setFilters = (next: FilingFilters) => navigate({ search: toSearch(next), replace: false, resetScroll: false })

  const stats = useQuery(qc.stats())
  const types = useQuery(qc.filingTypes())
  const companies = useQuery(qc.countries())
  const list = useInfiniteQuery({
    queryKey: ['filings-browse', filters],
    queryFn: ({ pageParam }) => fetchPage(filters, pageParam),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0)
      return loaded < last.total ? loaded : undefined
    },
    retry: (n, e) => !(e instanceof ApiError && e.status === 404) && n < 2,
  })

  const countries: CountryOption[] = useMemo(() => {
    const counts = new Map<string, number>()
    for (const c of companies.data?.items ?? []) if (c.country_code) counts.set(c.country_code, (counts.get(c.country_code) ?? 0) + 1)
    // fallback while /v1/companies is not available: countries seen in the loaded filings
    if (counts.size === 0) for (const p of list.data?.pages ?? []) for (const f of p.items) if (f.country_code) counts.set(f.country_code, 0)
    for (const c of filters.country ?? []) if (!counts.has(c)) counts.set(c, 0)
    return [...counts].map(([code, count]) => ({ code, name: countryName(code, lang), count }))
  }, [companies.data, list.data, filters.country, lang])

  const items = list.data?.pages.flatMap((p) => p.items) ?? []
  const total = list.data?.pages[0]?.total ?? 0
  const nActive = activeFilterCount(filters)
  const panel = <FilingFilterPanel value={filters} onChange={setFilters} countries={countries} types={types.data ?? []} typesLoading={types.isPending} countriesLoading={companies.isPending} />
  const notAvailable = list.error instanceof ApiError && list.error.status === 404
  const typeName = (code: string) => types.data?.find((x) => x.code === code)?.name ?? code
  const without = (k: 'country' | 'type' | 'format', v: string) => {
    const rest = (filters[k] ?? []).filter((x) => x !== v)
    setFilters({ ...filters, [k]: rest.length ? rest : undefined })
  }
  const chips: ActiveChip[] = [
    ...(filters.type ?? []).map((v) => ({ key: `type-${v}`, label: typeName(v), onRemove: () => without('type', v) })),
    ...(filters.format ?? []).map((v) => ({ key: `format-${v}`, label: FILE_FORMATS.find((f) => f.key === v)?.label ?? v, onRemove: () => without('format', v) })),
    ...(filters.country ?? []).map((v) => ({ key: `country-${v}`, label: countryName(v, lang), onRemove: () => without('country', v) })),
    ...(filters.from || filters.to ? [{ key: 'date', label: `${filters.from ?? '…'} – ${filters.to ?? '…'}`, onRemove: () => setFilters({ ...filters, from: undefined, to: undefined }) }] : []),
    ...(filters.company_q ? [{ key: 'company', label: t(`Company: ${filters.company_q}`, `Unternehmen: ${filters.company_q}`), onRemove: () => setFilters({ ...filters, company_q: undefined }) }] : []),
  ]

  return (
    <Page>
      <header>
        <div className="max-w-2xl">
          <h1 className="font-display text-headline font-semibold text-balance">{t('Filings', 'Veröffentlichungen')}</h1>
          <p className="mt-2 text-muted-foreground">{t('Every filing in this instance, newest first. Narrow it down by company, country, type or release date.', 'Alle Veröffentlichungen dieser Instanz, neueste zuerst. Eingrenzen nach Unternehmen, Land, Typ oder Veröffentlichungsdatum.')}</p>
          {/* the totals arrive later on their own line, held at its height (two lines on a phone) so nothing below moves */}
          {/* a div, not a p: the skeleton is a div, and a div inside a p breaks the server markup (hydration error #418) */}
          <div className="mt-1 min-h-[2lh] text-sm text-muted-foreground sm:min-h-[1lh]">
            {stats.data
              ? t(`${stats.data.filings.toLocaleString(numLocale())} filings from ${stats.data.companies.toLocaleString(numLocale())} companies in ${stats.data.countries} countries.`, `${stats.data.filings.toLocaleString(numLocale())} Veröffentlichungen von ${stats.data.companies.toLocaleString(numLocale())} Unternehmen in ${stats.data.countries} Ländern.`)
              : <Skeleton className="inline-block h-4 w-72 max-w-full align-middle" />}
          </div>
        </div>
      </header>

      <div className="mt-8 grid items-start gap-8 lg:grid-cols-[17rem_1fr] [&>*]:min-w-0">
        <aside aria-label={t('Filters', 'Filter')} className="hidden lg:block">
          <Card className="sticky top-20 gap-0 p-5">{panel}</Card>
        </aside>

        <section aria-labelledby="results-heading" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="results-heading" className="text-sm text-muted-foreground" aria-live="polite">
              {list.isPending ? t('Loading filings…', 'Veröffentlichungen werden geladen …') : notAvailable || list.isError ? t('Filings unavailable', 'Veröffentlichungen nicht verfügbar') : t(`Showing ${items.length.toLocaleString(numLocale())} of ${total.toLocaleString(numLocale())} · newest first`, `${items.length.toLocaleString(numLocale())} von ${total.toLocaleString(numLocale())} angezeigt · neueste zuerst`)}
            </h2>
            <Sheet>
              <SheetTrigger asChild>
                <Button variant="outline" size="sm" className="lg:hidden">
                  <SlidersHorizontal aria-hidden="true" />
                  {t('Filters', 'Filter')}{nActive ? ` (${nActive})` : ''}
                </Button>
              </SheetTrigger>
              <SheetContent side="left" className="w-[min(22rem,90vw)] overflow-y-auto p-5">
                <SheetHeader className="p-0 pb-4">
                  <SheetTitle>{t('Filters', 'Filter')}</SheetTitle>
                  <SheetDescription>{t('Results update as you change a filter.', 'Die Ergebnisse aktualisieren sich, sobald ein Filter geändert wird.')}</SheetDescription>
                </SheetHeader>
                {panel}
              </SheetContent>
            </Sheet>
          </div>

          <ActiveFilterChips chips={chips} onClearAll={() => setFilters({})} />

          <Card className="gap-0 overflow-hidden p-0 py-0">
            {list.isPending ? (
              <div className="space-y-0 divide-y" role="status" aria-label={t('Loading filings', 'Veröffentlichungen werden geladen')}>
                {Array.from({ length: 10 }, (_, i) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: static skeleton rows
                  <div key={i} className="flex items-center gap-4 px-4 py-4">
                    <Skeleton className="h-4 w-8" /><Skeleton className="size-8 rounded-md" /><Skeleton className="h-4 w-40" />
                    <Skeleton className="h-4 w-28" /><Skeleton className="h-4 flex-1" />
                  </div>
                ))}
              </div>
            ) : notAvailable ? (
              <EmptyState icon={<TriangleAlert className="size-5" aria-hidden="true" />} title={t('The filing list is not available yet', 'Die Liste der Veröffentlichungen ist noch nicht verfügbar')} body={t("This instance's API does not offer the list of all filings yet. Company pages and text search work.", 'Die API dieser Instanz bietet die Liste aller Veröffentlichungen noch nicht an. Unternehmensseiten und Textsuche funktionieren.')} />
            ) : list.isError ? (
              <EmptyState
                icon={<TriangleAlert className="size-5" aria-hidden="true" />}
                title={t('Filings could not be loaded', 'Veröffentlichungen konnten nicht geladen werden')}
                body={t('The API did not answer. Check that it is running and try again.', 'Die API hat nicht geantwortet. Bitte prüfen, ob sie läuft, und erneut versuchen.')}
                action={<Button variant="outline" onClick={() => list.refetch()}>{t('Try again', 'Erneut versuchen')}</Button>}
              />
            ) : items.length === 0 ? (
              <EmptyState
                icon={<FileX className="size-5" aria-hidden="true" />}
                title={t('No filings match these filters', 'Keine Veröffentlichungen passen zu diesen Filtern')}
                body={t('Widen the date range, pick other countries or clear the filters.', 'Zeitraum erweitern, andere Länder wählen oder die Filter zurücksetzen.')}
                action={nActive ? <Button variant="outline" onClick={() => setFilters({})}>{t('Clear filters', 'Filter zurücksetzen')}</Button> : undefined}
              />
            ) : (
              <FilingTable items={items} />
            )}
          </Card>

          {list.hasNextPage && (
            <div className="flex justify-center pt-2">
              <Button variant="outline" onClick={() => list.fetchNextPage()} disabled={list.isFetchingNextPage} aria-busy={list.isFetchingNextPage}>
                {list.isFetchingNextPage ? t('Loading…', 'Wird geladen …') : t(`Load ${Math.min(PAGE, total - items.length)} more`, `${Math.min(PAGE, total - items.length)} weitere laden`)}
              </Button>
            </div>
          )}
        </section>
      </div>
    </Page>
  )
}
