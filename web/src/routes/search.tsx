import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ChevronDown, ChevronUp, FileText, SearchX, SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { EmptyState } from '#/components/of/data'
import { SaveSearch } from '#/components/of/save-search'
import { Page } from '#/components/of/shell'
import { type ChunkView, isNotReady, q3, qc, type SearchHitV3, type SearchMode } from '#/lib/api'
import { fixed } from '#/lib/format'
import { numLocale, tr, useT } from '#/lib/i18n'

type S = { q?: string; mode?: 'text'; company?: string; type?: string; country?: string; from?: string; to?: string }
const ISO = /^\d{4}-\d{2}-\d{2}$/
const str = (v: unknown, max = 100) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, max) : undefined)

// typed, validated search params: query + filters live in the URL (shareable, reproducible coursework)
export const Route = createFileRoute('/search')({
  validateSearch: (s: Record<string, unknown>): S => {
    const out: S = {}
    const q = str(s.q, 200)
    if (q) out.q = q
    if (s.mode === 'text') out.mode = 'text'
    const company = str(s.company)
    if (company) out.company = company
    const type = str(s.type, 10)
    if (type) out.type = type
    const country = str(s.country, 2)
    if (country && /^[A-Za-z]{2}$/.test(country)) out.country = country.toUpperCase()
    if (typeof s.from === 'string' && ISO.test(s.from)) out.from = s.from
    if (typeof s.to === 'string' && ISO.test(s.to)) out.to = s.to
    return out
  },
  head: () => ({ meta: [{ title: tr('Search filings · Open Company Facts', 'Veröffentlichungen durchsuchen · Open Company Facts') }] }),
  // results and filter lists start at hover / navigation, in parallel (browser only: API_URL is the browser's address)
  loaderDeps: ({ search }) => search,
  loader: ({ context: { queryClient }, deps: s }) => {
    if (typeof window === 'undefined') return
    void queryClient.prefetchQuery(qc.countries())
    void queryClient.prefetchQuery(qc.filingTypes())
    if (s.q) void queryClient.prefetchQuery(q3.search(searchArgs(s)))
  },
  component: SearchPage,
})

const searchArgs = (s: S) => ({ q: s.q ?? '', mode: (s.mode ?? 'hybrid') as SearchMode, company: s.company, type: s.type, country: s.country, from: s.from, to: s.to })

function Snippet({ text }: { text: string }) {
  return (
    <>
      {text.split(/(<<.*?>>)/g).map((part, i) =>
        part.startsWith('<<')
          // biome-ignore lint/suspicious/noArrayIndexKey: static split of one snippet
          ? <mark key={i} className="rounded-sm bg-cite-mark px-0.5 text-foreground">{part.slice(2, -2)}</mark>
          : part,
      )}
    </>
  )
}

function Context({ chunkId }: { chunkId: string }) {
  const t = useT()
  const ctx = useQuery(q3.chunk(chunkId))
  if (ctx.isPending) return <div role="status" aria-label={t('Loading context', 'Kontext wird geladen')} className="mt-3 space-y-2"><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-4/5" /></div>
  if (ctx.isError) {
    return <p className="mt-3 text-sm text-muted-foreground">{isNotReady(ctx.error) ? t('Surrounding text is not available yet. Open the passage in the viewer instead.', 'Der umgebende Text ist noch nicht verfügbar. Die Textstelle stattdessen im Viewer öffnen.') : t('The surrounding text could not be loaded.', 'Der umgebende Text konnte nicht geladen werden.')}</p>
  }
  const list = (v: ChunkView | ChunkView[] | null | undefined) => (Array.isArray(v) ? v : v ? [v] : [])
  const before = list(ctx.data.previous)
  const parts = [...before, ctx.data.chunk, ...list(ctx.data.next)].filter((p) => typeof p?.content === 'string')
  const hitIndex = before.length
  return (
    <div className="mt-3 max-h-80 overflow-y-auto rounded-md border bg-muted/40 p-3 text-sm leading-relaxed whitespace-pre-wrap" tabIndex={0} role="region" aria-label={t('Surrounding text', 'Umgebender Text')}>
      {parts.map((p, i) => (
        <p key={p.char_start ?? i} className={`[overflow-wrap:anywhere] ${i === hitIndex ? 'text-foreground' : 'text-muted-foreground'}`}>
          {p.content.replace(/<!-- page \d+ -->/g, '').trim()}
        </p>
      ))}
    </div>
  )
}

function Result({ h, term }: { h: SearchHitV3; term: string }) {
  const t = useT()
  const [open, setOpen] = useState(false)
  const pages = h.page_from ? (h.page_to && h.page_to !== h.page_from ? t(`pp. ${h.page_from}–${h.page_to}`, `S. ${h.page_from}–${h.page_to}`) : t(`p. ${h.page_from}`, `S. ${h.page_from}`)) : null
  return (
    <Card className="min-w-0 gap-0 p-5 shadow-none">
      <p className="text-sm [overflow-wrap:anywhere] text-muted-foreground">
        <Link to="/companies/$slug" params={{ slug: h.company_slug }} className="font-medium text-link hover:underline">{h.company_name}</Link>
        {' · '}{h.filing_title}
        {h.released_at && <span className="font-mono"> · {h.released_at.slice(0, 10)}</span>}
      </p>
      {(h.section_path.length > 0 || pages) && (
        <p className="mt-1 text-xs [overflow-wrap:anywhere] text-subtle">
          {h.section_path.join(' › ')}
          {h.section_path.length > 0 && pages ? ' · ' : ''}
          {pages && <span className="font-mono">{pages}</span>}
        </p>
      )}
      {/* filings carry long unbroken runs (table-of-contents dot leaders, URLs): they break anywhere instead of widening the page */}
      <p className="mt-3 leading-relaxed [overflow-wrap:anywhere]"><Snippet text={h.snippet} /></p>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button variant="outline" size="sm" asChild>
          <Link to="/filings/$id" params={{ id: h.filing_id }} search={{ at: h.char_start, hl: term }}>
            <FileText aria-hidden="true" />{t('Open passage', 'Textstelle öffnen')}
          </Link>
        </Button>
        <Button variant="ghost" size="sm" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? <ChevronUp aria-hidden="true" /> : <ChevronDown aria-hidden="true" />}
          {open ? t('Hide context', 'Kontext ausblenden') : t('Show context', 'Kontext anzeigen')}
        </Button>
        <span className="ml-auto font-mono text-xs text-subtle">
          {pages ? `${pages} · ` : ''}{t('char', 'Zeichen')} {h.char_start.toLocaleString(numLocale())}
          {typeof h.score === 'number' && <span className="sr-only">, {t('relevance', 'Relevanz')} {fixed(h.score, 3)}</span>}
        </span>
      </div>
      {open && <Context chunkId={h.chunk_id} />}
    </Card>
  )
}

/** F05 v3: hybrid (keywords + meaning) or keyword search over filing passages, with filters and page citations. */
function SearchPage() {
  const t = useT()
  const s = Route.useSearch()
  const term = s.q ?? ''
  const mode: SearchMode = s.mode ?? 'hybrid'
  const [draft, setDraft] = useState(term)
  // the URL's query changed (back button, saved search): the field follows it (adjusted during render, no effect)
  const [seenTerm, setSeenTerm] = useState(term)
  if (seenTerm !== term) {
    setSeenTerm(term)
    setDraft(term)
  }
  const [showFilters, setShowFilters] = useState(!!(s.company || s.type || s.country || s.from || s.to))
  const navigate = useNavigate({ from: '/search' })
  const companies = useQuery(qc.countries())
  const types = useQuery(qc.filingTypes())
  const results = useQuery(q3.search(searchArgs(s)))
  // fallback: an API without hybrid support answers ?mode=hybrid with 422; retry once as keyword search
  const fallback = useQuery({ ...q3.search({ q: term, company: s.company, k: 20 }), enabled: !!term && results.isError && isNotReady(results.error) })
  const hits = results.data ?? fallback.data
  const countries = [...new Set((companies.data?.items ?? []).map((c) => c.country_code).filter(Boolean) as string[])].sort()
  const filterCount = [s.company, s.type, s.country, s.from, s.to].filter(Boolean).length

  const setFilter = (patch: Partial<S>) => navigate({ search: (prev) => {
    const next = { ...prev, ...patch }
    for (const k of Object.keys(next) as (keyof S)[]) if (!next[k]) delete next[k]
    return next
  }, replace: true })

  return (
    <Page>
      <h1 className="font-display text-headline font-semibold">{t('Search filings', 'Veröffentlichungen durchsuchen')}</h1>
      <p className="mt-2 max-w-[65ch] text-muted-foreground">
        {t('Find passages across every converted report. Hybrid search combines exact words with meaning, so “climate targets” also finds “emission reduction goals”.',
          'Textstellen in allen umgewandelten Berichten finden. Die hybride Suche verbindet exakte Wörter mit Bedeutung, sodass „Klimaziele“ auch „Ziele zur Emissionsminderung“ findet.')}
      </p>

      <form role="search" className="mt-6 flex flex-col gap-3 sm:flex-row" onSubmit={(e) => { e.preventDefault(); setFilter({ q: draft.trim() || undefined }) }}>
        <label htmlFor="sq" className="sr-only">{t('Search text in filings', 'Text in Veröffentlichungen suchen')}</label>
        <Input id="sq" name="q" type="search" autoComplete="off" spellCheck={false} enterKeyHint="search" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t('e.g. lithography demand, climate targets, dividend policy…', 'z. B. Nachfrage nach Lithografie, Klimaziele, Dividendenpolitik …')} className="h-11 sm:flex-1" />
        <Button type="submit" className="h-11">{t('Search', 'Suchen')}</Button>
      </form>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <ToggleGroup type="single" variant="outline" value={mode} onValueChange={(v) => v && setFilter({ mode: v === 'text' ? 'text' : undefined })} aria-label={t('Search mode', 'Suchmodus')}>
          <ToggleGroupItem value="hybrid">{t('Words and meaning', 'Wörter und Bedeutung')}</ToggleGroupItem>
          <ToggleGroupItem value="text">{t('Exact words', 'Exakte Wörter')}</ToggleGroupItem>
        </ToggleGroup>
        <Button variant="ghost" size="sm" aria-expanded={showFilters} aria-controls="search-filters" onClick={() => setShowFilters((v) => !v)}>
          <SlidersHorizontal aria-hidden="true" />{t('Filters', 'Filter')}{filterCount ? ` (${filterCount})` : ''}
        </Button>
        {filterCount > 0 && <Button variant="link" size="sm" onClick={() => setFilter({ company: undefined, type: undefined, country: undefined, from: undefined, to: undefined })}>{t('Clear filters', 'Filter zurücksetzen')}</Button>}
        {term && (
          <div className="ml-auto">
            <SaveSearch
              kind="passages"
              params={Object.fromEntries(Object.entries({ q: term, mode: s.mode, company: s.company, type: s.type, country: s.country, from: s.from, to: s.to }).filter(([, v]) => v)) as Record<string, string>}
              suggestedName={t(`Search: ${term}`, `Suche: ${term}`).slice(0, 120)}
            />
          </div>
        )}
      </div>

      {showFilters && (
        <fieldset id="search-filters" className="mt-4 grid gap-4 rounded-lg border p-4 sm:grid-cols-2 lg:grid-cols-5 [&>*]:min-w-0">
          <legend className="sr-only">{t('Filters', 'Filter')}</legend>
          <div className="space-y-1">
            <Label htmlFor="sf-company">{t('Company', 'Unternehmen')}</Label>
            <select id="sf-company" name="company" className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm" value={s.company ?? ''} onChange={(e) => setFilter({ company: e.target.value || undefined })}>
              <option value="">{t('All companies', 'Alle Unternehmen')}</option>
              {(companies.data?.items ?? []).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="sf-type">{t('Filing type', 'Art der Veröffentlichung')}</Label>
            <select id="sf-type" name="type" className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm" value={s.type ?? ''} onChange={(e) => setFilter({ type: e.target.value || undefined })}>
              <option value="">{t('All types', 'Alle Arten')}</option>
              {(types.data ?? []).map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}
            </select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="sf-country">{t('Country', 'Land')}</Label>
            <select id="sf-country" name="country" className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm" value={s.country ?? ''} onChange={(e) => setFilter({ country: e.target.value || undefined })}>
              <option value="">{t('All countries', 'Alle Länder')}</option>
              {countries.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <div className="space-y-1"><Label htmlFor="sf-from">{t('Published from', 'Veröffentlicht ab')}</Label><Input id="sf-from" name="from" type="date" value={s.from ?? ''} onChange={(e) => setFilter({ from: e.target.value || undefined })} /></div>
          <div className="space-y-1"><Label htmlFor="sf-to">{t('Published to', 'Veröffentlicht bis')}</Label><Input id="sf-to" name="to" type="date" value={s.to ?? ''} onChange={(e) => setFilter({ to: e.target.value || undefined })} /></div>
        </fieldset>
      )}

      {/* one short announcement per result; the result list itself is not a live region */}
      <p role="status" className="sr-only">{hits ? t(`${hits.length} passages`, `${hits.length} Textstellen`) : ''}</p>
      <div className="mt-6 space-y-4">
        {!term && <p className="text-sm text-muted-foreground">{t('Phrases in quotes match exactly;', 'Ausdrücke in Anführungszeichen werden exakt gesucht;')} <span className="font-mono">-word</span> {t('excludes a word.', 'schließt ein Wort aus.')}</p>}
        {term && (results.isPending || (results.isError && fallback.isPending && fallback.fetchStatus !== 'idle')) && (
          // the count line and a screenful of result cards at their usual height, so the footer stays out of view
          <div role="status" aria-label={t('Searching', 'Suche läuft')} className="space-y-4"><Skeleton className="h-5 w-48" />{Array.from({ length: 6 }, (_, i) => `sk-${i}`).map((k) => <Skeleton key={k} className="h-60 w-full" />)}</div>
        )}
        {results.isError && !isNotReady(results.error) && <p className="text-sm text-danger" role="alert">{t('Search is unavailable right now. Try again in a minute, or switch to “Exact words”.', 'Die Suche ist gerade nicht verfügbar. Bitte in einer Minute erneut versuchen oder zu „Exakte Wörter“ wechseln.')}</p>}
        {results.isError && fallback.data && mode === 'hybrid' && (
          <p className="text-sm text-muted-foreground">{t('Meaning-based search is not available on this instance yet; showing exact-word results.', 'Die bedeutungsbasierte Suche ist auf dieser Instanz noch nicht verfügbar; angezeigt werden Treffer für exakte Wörter.')}</p>
        )}
        {hits?.length === 0 && (
          <Card className="p-0 shadow-none"><EmptyState icon={<SearchX className="size-5" aria-hidden="true" />} title={t(`No passages match “${term}”`, `Keine Textstellen zu „${term}“`)} body={filterCount ? t('Try removing a filter or using fewer words.', 'Einen Filter entfernen oder weniger Wörter verwenden.') : t('Try fewer or different words.', 'Weniger oder andere Wörter verwenden.')} /></Card>
        )}
        {hits && hits.length > 0 && <p className="text-sm text-muted-foreground">{t(`${hits.length} passages`, `${hits.length} Textstellen`)}{hits[0]?.mode ? ` · ${hits[0].mode === 'hybrid' ? t('words and meaning', 'Wörter und Bedeutung') : t('exact words', 'exakte Wörter')}` : ''}</p>}
        {hits?.map((h) => <Result key={h.chunk_id} h={h} term={term} />)}
      </div>
    </Page>
  )
}
