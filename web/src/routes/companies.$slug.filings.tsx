import { useQuery } from '@tanstack/react-query'
import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { Download, FilterX } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { useCompany } from '#/components/of/company-sections'
import { EmptyState, FilterChip } from '#/components/of/data'
import { type ActiveChip, ActiveFilterChips, DocumentTypeChecklist, FileFormatChecklist } from '#/components/of/filing-filters'
import { FilingRow } from '#/components/of/filing-row'
import { type CompanyFilingFilters, documentUrl, FILE_FORMATS, type Filing, parseFormats, parseTypes, prefetchCompanyTab, qb } from '#/lib/api'
import { numLocale, useT } from '#/lib/i18n'

const ISO = /^\d{4}-\d{2}-\d{2}$/

/** URL shape: type and format as comma lists (`?type=AR,SR&format=pdf`). */
type CompanyFilingSearch = Omit<CompanyFilingFilters, 'type' | 'format'> & { type?: string; format?: string }
const toFilters = ({ type, format, ...rest }: CompanyFilingSearch): CompanyFilingFilters => ({
  ...rest,
  ...(type ? { type: type.split(',') } : {}),
  ...(format ? { format: format.split(',') } : {}),
})

// typed, validated filters in the URL: shareable and reproducible
export const Route = createFileRoute('/companies/$slug/filings')({
  loader: ({ context, params }) => prefetchCompanyTab(context.queryClient, params.slug, (id) => [qb.filingCategories(id), qb.filingTypes(), qb.companyFilings(id, {})]),
  validateSearch: (s: Record<string, unknown>): CompanyFilingSearch => {
    const out: CompanyFilingSearch = {}
    if (typeof s.category === 'string' && /^[a-z_]{1,40}$/.test(s.category)) out.category = s.category
    const type = parseTypes(s.type)
    if (type) out.type = type.join(',')
    const format = parseFormats(s.format)
    if (format) out.format = format.join(',')
    if (typeof s.from === 'string' && ISO.test(s.from)) out.from = s.from
    if (typeof s.to === 'string' && ISO.test(s.to)) out.to = s.to
    const y = Number(s.year)
    if (Number.isInteger(y) && y > 1900 && y < 2100) out.year = y
    return out
  },
  component: FilingsTab,
})

/** S03b: all filings of a company with filters. */
function FilingsTab() {
  const t = useT()
  const { company: c } = useCompany()
  const search = Route.useSearch()
  const filters = toFilters(search)
  const navigate = useNavigate({ from: '/companies/$slug/filings' })
  const categories = useQuery(qb.filingCategories(c?.id ?? ''))
  const types = useQuery(qb.filingTypes())
  const filings = useQuery(qb.companyFilings(c?.id ?? '', filters))
  // unfiltered list: which document types this company actually has (for the checklist)
  const all = useQuery(qb.companyFilings(c?.id ?? '', {}))
  const [draft, setDraft] = useState({ from: filters.from ?? '', to: filters.to ?? '' })
  const [selected, setSelected] = useState<Set<string>>(new Set())
  useEffect(() => setDraft({ from: search.from ?? '', to: search.to ?? '' }), [search.from, search.to])
  const typeCounts = useMemo(() => {
    const m: Record<string, number> = {}
    for (const f of all.data ?? []) if (f.type_code) m[f.type_code] = (m[f.type_code] ?? 0) + 1
    return m
  }, [all.data])
  const presentTypes = (types.data ?? []).filter((x) => typeCounts[x.code] || filters.type?.includes(x.code))
  const setList = (k: 'type' | 'format', v: string[]) => navigate({ search: (s) => ({ ...s, [k]: v.length ? v.join(',') : undefined }) })
  const chips: ActiveChip[] = [
    ...(filters.type ?? []).map((v) => ({ key: `type-${v}`, label: types.data?.find((x) => x.code === v)?.name ?? v, onRemove: () => setList('type', (filters.type ?? []).filter((x) => x !== v)) })),
    ...(filters.format ?? []).map((v) => ({ key: `format-${v}`, label: FILE_FORMATS.find((f) => f.key === v)?.label ?? v, onRemove: () => setList('format', (filters.format ?? []).filter((x) => x !== v)) })),
  ]

  const rangeInvalid = !!draft.from && !!draft.to && draft.from > draft.to
  const total = categories.data?.reduce((n, x) => n + x.count, 0) ?? c?.filings_count ?? 0
  const grouped = useMemo(() => {
    const m = new Map<string, Filing[]>()
    for (const f of filings.data ?? []) {
      const y = f.released_at.slice(0, 4)
      m.set(y, [...(m.get(y) ?? []), f])
    }
    return [...m.entries()].sort(([a], [b]) => Number(b) - Number(a))
  }, [filings.data])
  const active = Object.keys(search).length > 0
  const chosen = (filings.data ?? []).filter((f) => selected.has(f.id))

  if (!c) return null
  return (
    <div className="space-y-6">
      <Card className="gap-5 p-5 shadow-none">
        <div className="flex flex-wrap gap-2" role="group" aria-label={t('Filter by category', 'Nach Kategorie filtern')}>
          <FilterChip label={t('All', 'Alle')} count={total.toLocaleString(numLocale())} pressed={!filters.category} onPressedChange={() => navigate({ search: (s) => ({ ...s, category: undefined }) })} />
          {categories.isPending && <Skeleton className="h-8 w-40" />}
          {categories.data?.map((cat) => (
            <FilterChip
              key={cat.key}
              label={cat.name}
              count={cat.count.toLocaleString(numLocale())}
              pressed={filters.category === cat.key}
              onPressedChange={(v) => navigate({ search: (s) => ({ ...s, category: v ? cat.key : undefined }) })}
            />
          ))}
        </div>
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)] [&>*]:min-w-0">
          <section aria-labelledby="f-doctype-h">
            <h3 id="f-doctype-h" className="caps mb-2">{t('Document type', 'Dokumenttyp')}</h3>
            {types.isPending || all.isPending ? (
              <Skeleton className="h-24 w-full" />
            ) : (
              <div className="max-h-72 overflow-y-auto overscroll-contain pr-1 sm:columns-2 [&>fieldset>fieldset]:break-inside-avoid">
                <DocumentTypeChecklist types={presentTypes} counts={typeCounts} selected={filters.type ?? []} onChange={(v) => setList('type', v)} />
              </div>
            )}
          </section>
          <div className="space-y-5">
            <section aria-labelledby="f-format-h">
              <h3 id="f-format-h" className="caps mb-2">{t('File format', 'Dateiformat')}</h3>
              <FileFormatChecklist selected={filters.format ?? []} onChange={(v) => setList('format', v)} />
            </section>
            <form
              className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] [&>*]:min-w-0"
              onSubmit={(e) => {
                e.preventDefault()
                if (rangeInvalid) return
                navigate({ search: (s) => ({ ...s, from: draft.from || undefined, to: draft.to || undefined }) })
              }}
            >
              <div className="space-y-1">
                <Label htmlFor="f-from">{t('From', 'Von')}</Label>
                <Input id="f-from" name="from" type="date" value={draft.from} onChange={(e) => setDraft((d) => ({ ...d, from: e.target.value }))} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="f-to">{t('To', 'Bis')}</Label>
                <Input id="f-to" name="to" type="date" value={draft.to} aria-invalid={rangeInvalid} aria-describedby={rangeInvalid ? 'f-to-err' : undefined} onChange={(e) => setDraft((d) => ({ ...d, to: e.target.value }))} />
                {rangeInvalid && <p id="f-to-err" className="text-xs text-danger">{t('End date is before start date.', 'Das Enddatum liegt vor dem Startdatum.')}</p>}
              </div>
              <div className="flex items-end gap-2">
                <Button type="submit" disabled={rangeInvalid}>{t('Apply', 'Anwenden')}</Button>
                {active && <Button type="button" variant="ghost" onClick={() => navigate({ search: {} })}>{t('Clear filters', 'Filter zurücksetzen')}</Button>}
              </div>
            </form>
          </div>
        </div>
        <ActiveFilterChips chips={chips} onClearAll={() => navigate({ search: (s) => ({ ...s, type: undefined, format: undefined }) })} />
        {filters.year && <p className="text-sm text-muted-foreground">{t('Showing fiscal year', 'Angezeigt: Geschäftsjahr')} <span className="font-mono text-foreground">{filters.year}</span>.</p>}
      </Card>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {filings.isSuccess ? (filings.data.length === 1 ? t('1 filing', '1 Veröffentlichung') : t(`${filings.data.length} filings`, `${filings.data.length} Veröffentlichungen`)) : ' '}
          {selected.size > 0 && t(` · ${selected.size} selected`, ` · ${selected.size} ausgewählt`)}
        </p>
        {chosen.length > 0 && (
          <details className="relative">
            <summary className="inline-flex h-9 cursor-pointer list-none items-center gap-2 rounded-md border px-3 text-sm font-medium hover:bg-muted">
              <Download className="size-4" aria-hidden="true" /> {t(`Download selected (${chosen.length})`, `Auswahl herunterladen (${chosen.length})`)}
            </summary>
            <ul className="absolute right-0 z-20 mt-2 w-80 max-w-[90vw] space-y-1 rounded-lg border bg-popover p-3 text-sm shadow-pop">
              {chosen.map((f) => (
                <li key={f.id}><a className="text-link hover:underline" href={f.has_text ? documentUrl(f.id) : f.source_url}>{f.title}</a></li>
              ))}
            </ul>
          </details>
        )}
      </div>

      <Card className="gap-0 overflow-hidden p-0 shadow-none">
        {filings.isPending ? (
          <div className="space-y-3 p-4" role="status" aria-label={t('Loading filings', 'Veröffentlichungen werden geladen')}>
            {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10 w-full" />)}
          </div>
        ) : filings.isError ? (
          <p className="p-4 text-sm text-danger">{t('Filings could not be loaded. Try again in a moment.', 'Die Veröffentlichungen konnten nicht geladen werden. Bitte gleich erneut versuchen.')}</p>
        ) : grouped.length === 0 ? (
          <EmptyState
            icon={<FilterX className="size-5" aria-hidden="true" />}
            title={t('No filings match these filters', 'Keine Veröffentlichungen passen zu diesen Filtern')}
            body={t('Widen the date range or clear the category.', 'Zeitraum erweitern oder Kategorie zurücksetzen.')}
            action={<Button variant="outline" onClick={() => navigate({ search: {} })}>{t('Clear filters', 'Filter zurücksetzen')}</Button>}
          />
        ) : (
          grouped.map(([year, rows]) => (
            <section key={year} aria-label={t(`${year}, ${rows.length} filings`, `${year}, ${rows.length} Veröffentlichungen`)} className="[contain-intrinsic-size:auto_480px] [content-visibility:auto]">
              <div className="flex items-center justify-between border-b bg-muted px-4 py-2">
                <h3 className="font-mono text-sm">{year}</h3>
                <span className="font-mono text-xs text-muted-foreground">{rows.length === 1 ? t('1 filing', '1 Veröffentlichung') : t(`${rows.length} filings`, `${rows.length} Veröffentlichungen`)}</span>
              </div>
              <ul className="divide-y border-b last:border-b-0">
                {rows.map((f) => (
                  <FilingRow
                    key={f.id}
                    id={f.id}
                    title={f.title}
                    typeName={f.type_name ?? t('Unclassified', 'Nicht zugeordnet')}
                    typeDefinition={f.type_description ?? undefined}
                    period={f.fiscal_period === 'FY' && f.fiscal_year ? `FY${f.fiscal_year}` : f.period_end}
                    date={f.released_at.slice(0, 10)}
                    href={`/filings/${f.id}`}
                    downloadHref={f.has_text ? documentUrl(f.id) : f.source_url}
                    fileFormat={f.file_format}
                    fileSize={f.file_size}
                    selectable
                    selected={selected.has(f.id)}
                    onSelectedChange={(v) => setSelected((s) => { const n = new Set(s); v ? n.add(f.id) : n.delete(f.id); return n })}
                  />
                ))}
              </ul>
            </section>
          ))
        )}
      </Card>
    </div>
  )
}
