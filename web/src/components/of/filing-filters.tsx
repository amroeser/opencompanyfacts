/* S04 filter column. Pure UI: values come from and go to the URL (typed search params). */
import { Search, X } from 'lucide-react'
import { useEffect, useId, useMemo, useState } from 'react'

import { numLocale, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { Button } from '#/components/ui/button'
import { Checkbox } from '#/components/ui/checkbox'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { FILE_FORMATS, type FilingFilters, type FilingTypeRef } from '#/lib/api'

export interface CountryOption { code: string; name: string; count?: number }

const iso = (d: Date) => d.toISOString().slice(0, 10)

/** Date presets relative to today (UTC). */
export function presetRange(key: 'last30' | 'ytd' | 'last12'): { from: string; to: string } {
  const now = new Date()
  const to = iso(now)
  if (key === 'last30') return { from: iso(new Date(now.getTime() - 30 * 86_400_000)), to }
  if (key === 'ytd') return { from: `${now.getUTCFullYear()}-01-01`, to }
  const d = new Date(now)
  d.setUTCFullYear(d.getUTCFullYear() - 1)
  return { from: iso(d), to }
}

export function activeFilterCount(f: FilingFilters): number {
  return (f.country?.length ? 1 : 0) + (f.type?.length ? 1 : 0) + (f.format?.length ? 1 : 0) + (f.from || f.to ? 1 : 0) + (f.company_q ? 1 : 0)
}

function Group({ title, children, htmlFor }: { title: string; children: React.ReactNode; htmlFor?: string }) {
  return (
    <section className="space-y-2.5 border-b pb-5 last:border-b-0 last:pb-0">
      {htmlFor ? (
        <Label htmlFor={htmlFor} className="caps">{title}</Label>
      ) : (
        <h3 className="caps">{title}</h3>
      )}
      {children}
    </section>
  )
}

interface Props {
  value: FilingFilters
  onChange: (next: FilingFilters) => void
  countries: CountryOption[]
  types: FilingTypeRef[]
  /** the type and country lists are still loading: their groups keep their usual height, so the groups below stay put */
  typesLoading?: boolean
  countriesLoading?: boolean
  className?: string
}

export function FilingFilterPanel({ value, onChange, countries, types, typesLoading, countriesLoading, className }: Props) {
  const t = useT()
  const ids = { q: useId(), from: useId(), to: useId(), cf: useId(), country: useId() }
  const [companyDraft, setCompanyDraft] = useState(value.company_q ?? '')
  const [countryFilter, setCountryFilter] = useState('')
  const [listAtEnd, setListAtEnd] = useState(false)
  // Presets depend on today's date: only resolve them in the browser, so server and client markup agree.
  const [mounted, setMounted] = useState(false)
  useEffect(() => setMounted(true), [])
  const selected = new Set(value.country ?? [])

  const visibleCountries = useMemo(() => {
    const term = countryFilter.trim().toLowerCase()
    const list = term ? countries.filter((c) => c.name.toLowerCase().includes(term) || c.code.toLowerCase().includes(term)) : countries
    // selected countries float to the top
    return [...list].sort((a, b) => Number(selected.has(b.code)) - Number(selected.has(a.code)) || a.name.localeCompare(b.name))
  }, [countries, countryFilter, selected])

  const set = (patch: Partial<FilingFilters>) => onChange({ ...value, ...patch })
  const toggleCountry = (code: string, on: boolean) => {
    const next = new Set(selected)
    if (on) next.add(code)
    else next.delete(code)
    set({ country: next.size ? [...next].sort() : undefined })
  }
  const activePreset = !mounted ? undefined : (['last30', 'ytd', 'last12'] as const).find((k) => {
    const r = presetRange(k)
    return value.from === r.from && value.to === r.to
  })

  return (
    <div className={cn('space-y-5', className)}>
      <Group title={t('Company', 'Unternehmen')} htmlFor={ids.q}>
        <form
          role="search"
          onSubmit={(e) => {
            e.preventDefault()
            set({ company_q: companyDraft.trim() || undefined })
          }}
          className="relative"
        >
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input
            id={ids.q}
            name="company_q"
            type="search"
            autoComplete="off"
            spellCheck={false}
            value={companyDraft}
            onChange={(e) => setCompanyDraft(e.target.value)}
            onBlur={() => (companyDraft.trim() || undefined) !== value.company_q && set({ company_q: companyDraft.trim() || undefined })}
            placeholder={t('Name or LEI…', 'Name oder LEI…')}
            className="pl-9"
          />
        </form>
      </Group>

      <Group title={t('Document type', 'Dokumentart')}>
        {typesLoading && types.length === 0 ? (
          // a category row and two type rows for each of six categories, the list's usual length
          <div role="status" aria-label={t('Loading document types', 'Dokumentarten werden geladen')} className="space-y-3">
            {Array.from({ length: 6 }, (_, g) => `g${g}`).map((g) => (
              <div key={g} className="space-y-0.5">{['all', 't1', 't2'].map((r) => <div key={r} className="flex h-8 items-center px-1"><Skeleton className={r === 'all' ? 'h-4 w-40' : 'ml-6 h-4 w-32'} /></div>)}</div>
            ))}
          </div>
        ) : (
          <DocumentTypeChecklist types={types} selected={value.type ?? []} onChange={(type) => set({ type: type.length ? type : undefined })} />
        )}
      </Group>

      <Group title={t('File format', 'Dateiformat')}>
        <FileFormatChecklist selected={value.format ?? []} onChange={(format) => set({ format: format.length ? format : undefined })} />
      </Group>

      <Group title={t('Released', 'Veröffentlicht')}>
        {/* One date per row: two side by side in the 17rem column clip the native date text. */}
        <div className="grid gap-2">
          <div className="space-y-1">
            <Label htmlFor={ids.from} className="text-xs text-muted-foreground">{t('From', 'Von')}</Label>
            <Input id={ids.from} name="from" type="date" value={value.from ?? ''} max={value.to} onChange={(e) => set({ from: e.target.value || undefined })} />
          </div>
          <div className="space-y-1">
            <Label htmlFor={ids.to} className="text-xs text-muted-foreground">{t('To', 'Bis')}</Label>
            <Input id={ids.to} name="to" type="date" value={value.to ?? ''} min={value.from} onChange={(e) => set({ to: e.target.value || undefined })} />
          </div>
        </div>
        <div className="flex flex-wrap gap-1.5" role="group" aria-label={t('Date presets', 'Zeiträume')}>
          {([['last30', t('Last 30 days', 'Letzte 30 Tage')], ['ytd', t('This year', 'Dieses Jahr')], ['last12', t('Last 12 months', 'Letzte 12 Monate')]] as const).map(([k, label]) => (
            <button
              key={k}
              type="button"
              aria-pressed={activePreset === k}
              onClick={() => set(activePreset === k ? { from: undefined, to: undefined } : presetRange(k))}
              className={cn(
                'inline-flex min-h-7 items-center rounded-full border px-2.5 text-xs transition-colors',
                activePreset === k ? 'border-brand bg-brand-soft text-brand' : 'hover:border-border-strong',
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </Group>

      <Group title={t('Country', 'Land')}>
        <fieldset>
          <legend className="sr-only">{t('Countries', 'Länder')}{selected.size ? t(`, ${selected.size} selected`, `, ${selected.size} ausgewählt`) : ''}</legend>
          {countries.length > 6 && (
            <div className="relative mb-2">
              <Label htmlFor={ids.cf} className="sr-only">{t('Filter countries', 'Länder filtern')}</Label>
              <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
              <Input id={ids.cf} name="country_filter" type="search" autoComplete="off" spellCheck={false} value={countryFilter} onChange={(e) => setCountryFilter(e.target.value)} placeholder={t('Filter countries…', 'Länder filtern…')} className="h-8 pl-8 text-sm" />
            </div>
          )}
          {countries.length === 0 && countriesLoading ? (
            // the filter box and the 16rem list
            <div role="status" aria-label={t('Loading countries', 'Länder werden geladen')} className="space-y-2"><Skeleton className="h-8" /><Skeleton className="h-64" /></div>
          ) : countries.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t('No countries yet.', 'Noch keine Länder.')}</p>
          ) : (
            // 7½ rows tall so the cut row and a bottom fade show that the list scrolls; the fade goes once at the end.
            <ul
              className={cn(
                'max-h-[16rem] space-y-0.5 overflow-y-auto overscroll-contain pr-1',
                visibleCountries.length > 7 && !listAtEnd && '[mask-image:linear-gradient(to_bottom,black_calc(100%-2.5rem),transparent)]',
              )}
              onScroll={(e) => {
                const el = e.currentTarget
                setListAtEnd(el.scrollTop + el.clientHeight >= el.scrollHeight - 4)
              }}
            >
              {visibleCountries.map((c) => {
                // ids are unique per panel instance: the panel renders twice (sidebar + mobile sheet)
                const id = `${ids.country}-${c.code}`
                return (
                  <li key={c.code}>
                    <label htmlFor={id} className="flex min-h-8 cursor-pointer items-center gap-2.5 rounded-sm px-1 text-sm hover:bg-muted">
                      <Checkbox id={id} checked={selected.has(c.code)} onCheckedChange={(v) => toggleCountry(c.code, v === true)} />
                      <span className="flex-1">{c.name}</span>
                      <span className="font-mono text-xs text-subtle" translate="no">{c.code}</span>
                    </label>
                  </li>
                )
              })}
              {visibleCountries.length === 0 && <li className="px-1 text-sm text-muted-foreground">{t('No match.', 'Kein Treffer.')}</li>}
            </ul>
          )}
        </fieldset>
      </Group>

      {activeFilterCount(value) > 0 && (
        <Button
          variant="ghost"
          size="sm"
          className="w-full"
          onClick={() => {
            setCompanyDraft('')
            onChange({})
          }}
        >
          {t('Clear all filters', 'Alle Filter zurücksetzen')}
        </Button>
      )}
    </div>
  )
}


/* ── shared filter controls (v4): used by /filings and the company Filings tab ── */

interface ChecklistProps<T> { selected: string[]; onChange: (next: string[]) => void; items?: T }

/** Document types grouped by category. The category checkbox toggles all its types (indeterminate when partly chosen). */
export function DocumentTypeChecklist({ types, selected, onChange, counts }: { types: FilingTypeRef[]; counts?: Record<string, number> } & ChecklistProps<never>) {
  const t = useT()
  const uid = useId()
  const chosen = new Set(selected)
  const groups = useMemo(() => {
    const m = new Map<string, { key: string; name: string; types: FilingTypeRef[] }>()
    for (const ty of types) {
      const g = m.get(ty.category_key) ?? { key: ty.category_key, name: ty.category_name, types: [] }
      g.types.push(ty)
      m.set(ty.category_key, g)
    }
    return [...m.values()]
  }, [types])
  const emit = (next: Set<string>) => onChange([...next].sort())
  if (types.length === 0) return <p className="text-sm text-muted-foreground">{t('No document types yet.', 'Noch keine Dokumentarten.')}</p>
  return (
    <fieldset className="space-y-3">
      <legend className="sr-only">{t('Document types', 'Dokumentarten')}{chosen.size ? t(`, ${chosen.size} selected`, `, ${chosen.size} ausgewählt`) : ''}</legend>
      {groups.map((g) => {
        const codes = g.types.map((ty) => ty.code)
        const on = codes.filter((c) => chosen.has(c)).length
        const state: boolean | 'indeterminate' = on === 0 ? false : on === codes.length ? true : 'indeterminate'
        const gid = `${uid}-cat-${g.key}`
        return (
          <fieldset key={g.key} className="space-y-0.5">
            <legend className="sr-only">{g.name}</legend>
            <label htmlFor={gid} className="flex min-h-8 cursor-pointer items-center gap-2.5 rounded-sm px-1 text-sm font-medium hover:bg-muted">
              <Checkbox
                id={gid}
                checked={state}
                aria-label={t(`All ${g.name}`, `Alle: ${g.name}`)}
                onCheckedChange={() => {
                  const next = new Set(chosen)
                  if (state === true) for (const c of codes) next.delete(c)
                  else for (const c of codes) next.add(c)
                  emit(next)
                }}
              />
              <span className="flex-1">{g.name}</span>
            </label>
            <ul className="space-y-0.5 pl-6">
              {g.types.map((ty) => {
                const id = `${uid}-type-${ty.code}`
                return (
                  <li key={ty.code}>
                    <label htmlFor={id} className="flex min-h-8 cursor-pointer items-center gap-2.5 rounded-sm px-1 text-sm hover:bg-muted" title={ty.description}>
                      <Checkbox
                        id={id}
                        checked={chosen.has(ty.code)}
                        onCheckedChange={(v) => {
                          const next = new Set(chosen)
                          if (v === true) next.add(ty.code)
                          else next.delete(ty.code)
                          emit(next)
                        }}
                      />
                      <span className="flex-1">{ty.name}</span>
                      {counts?.[ty.code] !== undefined && <span className="font-mono text-xs text-subtle">{counts[ty.code].toLocaleString(numLocale())}</span>}
                    </label>
                  </li>
                )
              })}
            </ul>
          </fieldset>
        )
      })}
    </fieldset>
  )
}

/** File format of the original document (PDF, ESEF/iXBRL, HTML). */
export function FileFormatChecklist({ selected, onChange }: ChecklistProps<never>) {
  const t = useT()
  const uid = useId()
  const chosen = new Set(selected)
  return (
    <fieldset>
      <legend className="sr-only">{t('File formats', 'Dateiformate')}{chosen.size ? t(`, ${chosen.size} selected`, `, ${chosen.size} ausgewählt`) : ''}</legend>
      <ul className="flex flex-wrap gap-x-4 gap-y-1">
        {FILE_FORMATS.map((f) => {
          const id = `${uid}-fmt-${f.key}`
          return (
            <li key={f.key}>
              <label htmlFor={id} className="flex min-h-8 cursor-pointer items-center gap-2 rounded-sm px-1 text-sm hover:bg-muted">
                <Checkbox
                  id={id}
                  checked={chosen.has(f.key)}
                  onCheckedChange={(v) => {
                    const next = new Set(chosen)
                    if (v === true) next.add(f.key)
                    else next.delete(f.key)
                    onChange([...next].sort())
                  }}
                />
                {f.label}
              </label>
            </li>
          )
        })}
      </ul>
    </fieldset>
  )
}

export interface ActiveChip { key: string; label: string; onRemove: () => void }

/** Active filters as removable chips (shown above results). */
export function ActiveFilterChips({ chips, onClearAll }: { chips: ActiveChip[]; onClearAll?: () => void }) {
  const t = useT()
  if (chips.length === 0) return null
  return (
    <ul className="flex flex-wrap items-center gap-1.5" aria-label={t('Active filters', 'Aktive Filter')}>
      {chips.map((c) => (
        <li key={c.key}>
          <span className="inline-flex min-h-7 items-center gap-1 rounded-full border border-brand bg-brand-soft pl-2.5 pr-1 text-xs text-brand">
            {c.label}
            <button type="button" onClick={c.onRemove} className="inline-flex size-6 items-center justify-center rounded-full hover:bg-background/60" aria-label={t(`Remove filter ${c.label}`, `Filter ${c.label} entfernen`)}>
              <X className="size-3.5" aria-hidden="true" />
            </button>
          </span>
        </li>
      ))}
      {onClearAll && chips.length > 1 && (
        <li>
          <Button variant="ghost" size="sm" className="h-7 text-xs" onClick={onClearAll}>{t('Clear all', 'Alle zurücksetzen')}</Button>
        </li>
      )}
    </ul>
  )
}
