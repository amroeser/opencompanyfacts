import { useQuery } from '@tanstack/react-query'
import { createFileRoute, useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { FilterChip } from '#/components/of/data'
import { RegList } from '#/components/of/regulation'
import { Page } from '#/components/of/shell'
import { tr, useT, numLocale } from '#/lib/i18n'
import { jurisdictionLabel, type Jurisdiction, qReg, type RegFilters } from '#/lib/regulation-api'

const JURIS: Jurisdiction[] = ['INT', 'EU', 'DE', 'US']
const PAGE = 50

type Search = RegFilters & { page?: number }

// filters live in the URL: shareable and reproducible
export const Route = createFileRoute('/regulation')({
  validateSearch: (s: Record<string, unknown>): Search => {
    const str = (v: unknown, max = 100) => (typeof v === 'string' && v ? v.slice(0, max) : undefined)
    const j = str(s.jurisdiction)
    return {
      topic: str(s.topic), source: str(s.source), q: str(s.q, 200),
      jurisdiction: j && j.split(',').every((x) => JURIS.includes(x as Jurisdiction)) ? j : undefined,
      from: str(s.from, 10) && /^\d{4}-\d{2}-\d{2}$/.test(String(s.from)) ? String(s.from) : undefined,
      page: typeof s.page === 'number' && s.page > 0 ? Math.floor(s.page) : undefined,
    }
  },
  head: () => ({ meta: [{ title: tr('Regulation radar · Open Company Facts', 'Regulierungsradar · Open Company Facts') }] }),
  component: RegulationPage,
})

function RegulationPage() {
  const t = useT()
  const search = Route.useSearch()
  const navigate = useNavigate({ from: '/regulation' })
  const { page = 1, ...filters } = search
  const [draft, setDraft] = useState(filters.q ?? '')
  const topics = useQuery(qReg.topics())
  const sources = useQuery(qReg.sources())
  const list = useQuery(qReg.list(filters, PAGE * page, 0))
  const set = (patch: Partial<Search>) => navigate({ search: (prev) => ({ ...prev, ...patch, page: undefined }) })
  const activeJuris = new Set((filters.jurisdiction ?? '').split(',').filter(Boolean))
  const toggleJuris = (j: Jurisdiction) => {
    const next = new Set(activeJuris)
    next.has(j) ? next.delete(j) : next.add(j)
    set({ jurisdiction: [...next].join(',') || undefined })
  }
  const blocked = (sources.data ?? []).filter((s) => s.status !== 'ok' && s.status !== 'new')

  return (
    <Page>
      <p className="caps">{t('Primary sources · international, EU, Germany, US', 'Primärquellen · international, EU, Deutschland, USA')}</p>
      <h1 className="mt-2 font-display text-headline font-semibold">{t('Regulation radar', 'Regulierungsradar')}</h1>
      <p className="mt-2 max-w-[70ch] text-muted-foreground">
        {t('New standards, rules and consultations on financial reporting, disclosure, sustainability reporting and supervision, straight from the publishing authorities. Each entry links to the original; topics are assigned by our own transparent keyword rules.',
          'Neue Standards, Vorschriften und Konsultationen zu Rechnungslegung, Offenlegung, Nachhaltigkeitsberichterstattung und Aufsicht, direkt von den veröffentlichenden Behörden. Jeder Eintrag verweist auf das Original; die Themen vergeben wir nach eigenen, offengelegten Stichwortregeln.')}
      </p>

      <div className="mt-8 grid items-start gap-6 lg:grid-cols-[17rem_minmax(0,1fr)] [&>*]:min-w-0">
        <aside aria-label={t('Filters', 'Filter')} className="space-y-6">
          <form role="search" onSubmit={(e) => { e.preventDefault(); set({ q: draft.trim() || undefined }) }} className="space-y-1.5">
            <Label htmlFor="rq">{t('Search titles', 'Titel durchsuchen')}</Label>
            <div className="flex gap-2">
              <Input id="rq" name="q" type="search" autoComplete="off" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t('e.g. ESRS, Pillar 3, prospectus…', 'z. B. ESRS, Säule 3, Prospekt…')} />
              <Button type="submit" variant="outline">{t('Go', 'Los')}</Button>
            </div>
          </form>
          <fieldset>
            <legend className="text-sm font-medium">{t('Jurisdiction', 'Rechtsraum')}</legend>
            <div className="mt-2 flex flex-wrap gap-2">
              <FilterChip label={t('All', 'Alle')} count="" pressed={activeJuris.size === 0} onPressedChange={() => set({ jurisdiction: undefined })} />
              {JURIS.map((j) => (
                <FilterChip key={j} label={jurisdictionLabel(t)[j]} count={j} pressed={activeJuris.has(j)} onPressedChange={() => toggleJuris(j)} />
              ))}
            </div>
          </fieldset>
          <div className="space-y-1.5">
            <Label htmlFor="rtopic">{t('Topic', 'Thema')}</Label>
            <select id="rtopic" name="topic" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={filters.topic ?? ''} onChange={(e) => set({ topic: e.target.value || undefined })}>
              <option value="">{t('All topics', 'Alle Themen')}</option>
              {(topics.data ?? []).map((tp) => <option key={tp.key} value={tp.key}>{tp.name} ({tp.count})</option>)}
            </select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="rsource">{t('Source', 'Quelle')}</Label>
            <select id="rsource" name="source" className="h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={filters.source ?? ''} onChange={(e) => set({ source: e.target.value || undefined })}>
              <option value="">{t('All sources', 'Alle Quellen')}</option>
              {(sources.data ?? []).filter((s) => s.items > 0).map((s) => <option key={s.key} value={s.key}>{s.name} ({s.items})</option>)}
            </select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="rfrom">{t('Published since', 'Veröffentlicht seit')}</Label>
            <Input id="rfrom" name="from" type="date" value={filters.from ?? ''} onChange={(e) => set({ from: e.target.value || undefined })} />
          </div>
          {(filters.topic || filters.source || filters.jurisdiction || filters.from || filters.q) && (
            <Button variant="ghost" onClick={() => { setDraft(''); navigate({ search: {} }) }}>{t('Clear filters', 'Filter zurücksetzen')}</Button>
          )}
        </aside>

        <section aria-labelledby="h-reg-list" className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 id="h-reg-list" className="text-lg font-semibold">{t('Publications', 'Veröffentlichungen')}</h2>
            <p className="font-mono text-sm text-muted-foreground" aria-live="polite">
              {list.data ? t(`${list.data.items.length.toLocaleString(numLocale())} of ${list.data.total.toLocaleString(numLocale())} · newest first`, `${list.data.items.length.toLocaleString(numLocale())} von ${list.data.total.toLocaleString(numLocale())} · neueste zuerst`) : ''}
            </p>
          </div>
          <RegList items={list.data?.items} loading={list.isPending} error={list.isError} emptyBody={t('Widen the filters or clear them.', 'Filter erweitern oder zurücksetzen.')} />
          {list.data && list.data.items.length < list.data.total && (
            <div className="flex justify-center">
              <Button variant="outline" onClick={() => navigate({ search: (prev) => ({ ...prev, page: page + 1 }), resetScroll: false })} disabled={list.isFetching}>
                {list.isFetching ? t('Loading…', 'Wird geladen…') : t('Load more', 'Mehr laden')}
              </Button>
            </div>
          )}
          {blocked.length > 0 && (
            <Card className="gap-2 p-4">
              <h3 className="text-sm font-semibold">{t('Sources we do not read automatically', 'Quellen, die wir nicht automatisch lesen')}</h3>
              <ul className="space-y-1 text-sm text-muted-foreground">
                {blocked.map((s) => <li key={s.key}><span className="text-foreground">{s.name}</span>: {s.status_detail ?? s.status}</li>)}
              </ul>
            </Card>
          )}
        </section>
      </div>
    </Page>
  )
}
