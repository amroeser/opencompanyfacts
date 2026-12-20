import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ChevronLeft, ChevronRight, Download, ExternalLink, FileQuestion, TriangleAlert } from 'lucide-react'
import { useState } from 'react'

import { Alert, AlertDescription, AlertTitle } from '#/components/ui/alert'
import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { Definition, EmptyState, KeyValueList, StatusPill, formatBytes } from '#/components/of/data'
import { FilingSearch } from '#/components/of/filing-search'
import { FilingSectionsNav } from '#/components/of/filing-sections'
import { FilingText } from '#/components/of/filing-text'
import { utcDateTime } from '#/components/of/filing-table'
import { FilingTables } from '#/components/of/filing-tables'
import { OriginalFrame } from '#/components/of/original-frame'
import { Page } from '#/components/of/shell'
import { ApiError, documentUrl, getMarkdown, q, qc } from '#/lib/api'
import { tr, useT, numLocale } from '#/lib/i18n'

const WINDOW = 60_000

type View = 'text' | 'original' | 'tables' | 'split'

export const Route = createFileRoute('/filings/$id')({
  loader: ({ context, params }) => { if (typeof window !== 'undefined') void context.queryClient.prefetchQuery(q.filing(params.id)) },
  // view: text|original; at: character offset to open at (from search results); hl: words to highlight
  validateSearch: (s: Record<string, unknown>): { view?: View; at?: number; hl?: string } => {
    // `offset` is accepted as an alias: MCP citations link with ?offset=
    const at = Number(s.at ?? s.offset)
    const views = ['original', 'tables', 'split'] as const
    const view = views.find((v) => v === s.view)
    return {
      ...(view ? { view } : {}),
      ...(Number.isFinite(at) && at >= 0 ? { at: Math.floor(at) } : {}),
      ...(typeof s.hl === 'string' && s.hl.trim() ? { hl: s.hl.slice(0, 200) } : {}),
    }
  },
  head: () => ({ meta: [{ title: tr('Filing · Open Company Facts', 'Bericht · Open Company Facts') }] }),
  component: FilingPage,
})

/** Filing viewer. Text = converted Markdown (windowed). Original = sandboxed frame on a separate origin. Side by side = both. */
function FilingPage() {
  const t = useT()
  const { id } = Route.useParams()
  const { view = 'text', at, hl } = Route.useSearch()
  const navigate = useNavigate({ from: '/filings/$id' })
  const filing = useQuery(q.filing(id))
  const neighbors = useQuery({ ...qc.neighbors(id), enabled: filing.isSuccess })

  // window start (changes when jumping to a search hit) and highlight terms
  const [start, setStart] = useState(at !== undefined ? Math.max(0, at - 1_000) : 0)
  const [terms, setTerms] = useState<string[]>(hl ? hl.replaceAll('"', '').split(/\s+/).filter((w) => w && !w.startsWith('-')) : [])
  const [jumpSeq, setJumpSeq] = useState(at !== undefined ? 1 : 0)

  const text = useInfiniteQuery({
    queryKey: ['markdown', id, start],
    queryFn: ({ pageParam }) => getMarkdown(id, pageParam, WINDOW),
    initialPageParam: start,
    getNextPageParam: (last) => last.nextOffset,
    enabled: !!filing.data?.has_text && (view === 'text' || view === 'split'),
  })

  if (filing.isPending) {
    return (
      <Page>
        <div role="status" aria-label={t('Loading filing', 'Bericht wird geladen')} className="space-y-4">
          <Skeleton className="h-4 w-40" /><Skeleton className="h-9 w-3/4" /><Skeleton className="h-4 w-64" />
          <div className="grid gap-8 lg:grid-cols-[1fr_18rem]"><Skeleton className="h-[28rem]" /><Skeleton className="h-64" /></div>
        </div>
      </Page>
    )
  }
  if (filing.isError) {
    const notFound = filing.error instanceof ApiError && filing.error.status === 404
    return (
      <Page>
        <Card className="p-0">
          <EmptyState
            icon={notFound ? <FileQuestion className="size-5" aria-hidden="true" /> : <TriangleAlert className="size-5" aria-hidden="true" />}
            title={notFound ? t('Filing not found', 'Bericht nicht gefunden') : t('The filing could not be loaded', 'Der Bericht konnte nicht geladen werden')}
            body={notFound ? t('The link may be outdated, or the filing was withdrawn.', 'Der Link ist womöglich veraltet, oder der Bericht wurde zurückgezogen.') : t('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')}
            action={notFound ? <Link to="/filings" className="text-link hover:underline">{t('Browse filings', 'Berichte durchsuchen')}</Link> : <Button variant="outline" onClick={() => filing.refetch()}>{t('Try again', 'Erneut versuchen')}</Button>}
          />
        </Card>
      </Page>
    )
  }

  const f = filing.data
  const pages = text.data?.pages ?? []
  const total = pages[0]?.total ?? f.char_count ?? 0
  const loadedEnd = pages.length ? start + pages.reduce((n, p) => n + p.text.length, 0) : 0
  const processing = !f.has_text && ['queued', 'fetching', 'converting', 'indexing', 'extracting'].includes(f.status)
  const period = f.fiscal_period === 'FY' && f.fiscal_year ? `FY${f.fiscal_year}` : f.period_end

  return (
    <Page>
      {/* header */}
      <header className="border-b pb-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Link to="/companies/$slug" params={{ slug: f.company_slug }} preload="intent" className="text-sm font-medium text-link hover:underline">
            {f.company_name}
          </Link>
          <nav aria-label={t('Other filings of this company', 'Weitere Berichte dieses Unternehmens')} className="flex items-center gap-1">
            <NeighborLink dir="previous" item={neighbors.data?.previous ?? null} />
            <NeighborLink dir="next" item={neighbors.data?.next ?? null} />
          </nav>
        </div>
        <h1 className="mt-2 font-display text-headline font-semibold break-words text-balance">{f.title}</h1>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          {f.type_name && (f.type_description ? <Definition term={f.type_name}>{f.type_description}</Definition> : <span>{f.type_name}</span>)}
          {period && <span className="rounded-sm bg-muted px-1.5 font-mono text-xs text-foreground">{period}</span>}
          <span className="font-mono text-xs">{t('released', 'veröffentlicht')} {utcDateTime(f.released_at)} UTC</span>
          {processing && <StatusPill kind="processing">{t('Text extraction running', 'Textextraktion läuft')}</StatusPill>}
          {f.status === 'failed' && <StatusPill kind="failed">{t('Conversion failed', 'Konvertierung fehlgeschlagen')}</StatusPill>}
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
          <ToggleGroup
            type="single"
            variant="outline"
            value={view}
            onValueChange={(v) => v && navigate({ search: v === 'text' ? {} : { view: v as View }, replace: true, resetScroll: false })}
            aria-label={t('View', 'Ansicht')}
          >
            <ToggleGroupItem value="text" className="px-4">Text</ToggleGroupItem>
            <ToggleGroupItem value="tables" className="px-4">{t('Tables', 'Tabellen')}</ToggleGroupItem>
            <ToggleGroupItem value="original" className="px-4">Original</ToggleGroupItem>
            <ToggleGroupItem value="split" className="hidden px-4 lg:inline-flex">{t('Side by side', 'Nebeneinander')}</ToggleGroupItem>
          </ToggleGroup>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" asChild>
              <a href={f.source_url} target="_blank" rel="noreferrer noopener"><ExternalLink aria-hidden="true" />{t('Official viewer', 'Offizielle Ansicht')}</a>
            </Button>
            {f.has_text && (
              <Button variant="outline" size="sm" asChild>
                <a href={documentUrl(f.id)}><Download aria-hidden="true" />{t('Download original', 'Original herunterladen')}</a>
              </Button>
            )}
          </div>
        </div>
      </header>

      {view === 'split' ? (
        <div className="mt-6 grid items-start gap-6 lg:grid-cols-2 [&>*]:min-w-0">
          <section aria-label={t('Original document', 'Originaldokument')}>
            <OriginalFrame filingId={f.id} sourceUrl={f.source_url} canDownload={f.has_text} tall />
          </section>
          <section aria-label={t('Converted text', 'Konvertierter Text')} className="h-[80vh] overflow-y-auto rounded-lg border bg-card p-4">
            {!f.has_text ? (
              <p className="text-sm text-muted-foreground">{t('No text version in this instance yet.', 'Noch keine Textfassung in dieser Instanz.')}</p>
            ) : text.isPending ? (
              <div role="status" aria-label={t('Loading text', 'Text wird geladen')} className="space-y-3">
                <Skeleton className="h-6 w-1/2" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-11/12" />
              </div>
            ) : text.isError ? (
              <p className="text-sm text-danger">{t('The text could not be loaded.', 'Der Text konnte nicht geladen werden.')}</p>
            ) : (
              <>
                <FilingText pages={pages.map((p) => p.text)} terms={terms} scrollToHit={jumpSeq} />
                {text.hasNextPage && (
                  <div className="mt-6 flex justify-center">
                    <Button variant="outline" onClick={() => text.fetchNextPage()} disabled={text.isFetchingNextPage} aria-busy={text.isFetchingNextPage}>
                      {text.isFetchingNextPage ? t('Loading…', 'Wird geladen …') : t('Continue reading', 'Weiterlesen')}
                    </Button>
                  </div>
                )}
              </>
            )}
          </section>
        </div>
      ) : (
      <div className="mt-6 grid items-start gap-8 lg:grid-cols-[1fr_18rem] [&>*]:min-w-0">
        {/* main column */}
        <div>
          {view === 'tables' ? (
            <FilingTables filingId={f.id} />
          ) : view === 'original' ? (
            <OriginalFrame filingId={f.id} sourceUrl={f.source_url} canDownload={f.has_text} tall />
          ) : !f.has_text ? (
            <Alert className={processing ? 'border-info/30 bg-info-soft' : 'border-border bg-muted'}>
              <AlertTitle>{processing ? t('The text version is being prepared', 'Die Textfassung wird erstellt') : t('No text version in this instance', 'Keine Textfassung in dieser Instanz')}</AlertTitle>
              <AlertDescription>
                {processing
                  ? t('The original is already available at the source. The text view appears here once conversion has finished.', 'Das Original ist bei der Quelle bereits verfügbar. Die Textansicht erscheint hier, sobald die Konvertierung abgeschlossen ist.')
                  : t('This prototype converts the latest annual report of each company. Use the official viewer for this filing.', 'Dieser Prototyp konvertiert den jeweils neuesten Geschäftsbericht eines Unternehmens. Für diesen Bericht bitte die offizielle Ansicht nutzen.')}
              </AlertDescription>
            </Alert>
          ) : (
            <>
              {/* sticky reading toolbar */}
              <div className="sticky top-16 z-10 -mx-1 mb-6 flex flex-wrap items-center gap-3 rounded-lg border bg-background/90 px-3 py-2 backdrop-blur">
                <div className="h-1.5 min-w-24 flex-1 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label={t('Loaded part of the text', 'Geladener Teil des Textes')} aria-valuemin={0} aria-valuemax={total} aria-valuenow={loadedEnd}>
                  <div className="h-full rounded-full bg-brand transition-[width]" style={{ width: total ? `${Math.min(100, (loadedEnd / total) * 100)}%` : '0%' }} />
                </div>
                <span className="font-mono text-xs text-muted-foreground">
                  {start > 0 && `${start.toLocaleString(numLocale())}–`}{loadedEnd.toLocaleString(numLocale())} {t('of', 'von')} {total.toLocaleString(numLocale())} {t('characters', 'Zeichen')}
                </span>
                {start > 0 && (
                  <Button variant="ghost" size="sm" onClick={() => { setStart(0); setTerms([]) }}>{t('From the beginning', 'Von vorn')}</Button>
                )}
              </div>

              {text.isPending ? (
                <div role="status" aria-label={t('Loading text', 'Text wird geladen')} className="max-w-[72ch] space-y-3">
                  <Skeleton className="h-6 w-1/2" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-11/12" /><Skeleton className="h-4 w-5/6" />
                </div>
              ) : text.isError ? (
                <Alert className="border-danger/30 bg-danger-soft">
                  <AlertTitle>{t('The text could not be loaded', 'Der Text konnte nicht geladen werden')}</AlertTitle>
                  <AlertDescription>{t('Open the official viewer instead, or try again.', 'Stattdessen die offizielle Ansicht öffnen oder erneut versuchen.')}</AlertDescription>
                </Alert>
              ) : (
                <FilingText pages={pages.map((p) => p.text)} terms={terms} scrollToHit={jumpSeq} />
              )}

              {text.hasNextPage && (
                <div className="mt-8 flex max-w-[72ch] justify-center">
                  <Button variant="outline" onClick={() => text.fetchNextPage()} disabled={text.isFetchingNextPage} aria-busy={text.isFetchingNextPage}>
                    {text.isFetchingNextPage ? t('Loading…', 'Wird geladen …') : t('Continue reading', 'Weiterlesen')}
                  </Button>
                </div>
              )}
            </>
          )}
        </div>

        {/* side panel */}
        <aside className="space-y-4 lg:sticky lg:top-20" aria-label={t('About this filing', 'Über diesen Bericht')}>
          {f.has_text && view === 'text' && (
            <Card className="gap-0 p-4">
              <h2 className="caps mb-2.5">{t('Sections', 'Abschnitte')}</h2>
              <FilingSectionsNav
                filingId={f.id}
                activeStart={start}
                onJump={(sec) => {
                  // load the window that starts at the section and bring it to the top
                  setStart(sec.char_start)
                  setTerms([])
                  window.scrollTo({ top: 0, behavior: 'smooth' })
                }}
              />
            </Card>
          )}
          {f.has_text && view === 'text' && (
            <Card className="gap-0 p-4">
              <h2 className="caps mb-2.5">{t('Find in filing', 'Im Bericht suchen')}</h2>
              <FilingSearch
                filingId={f.id}
                companyId={f.company_id}
                onJump={(hit, term) => {
                  // load the window that contains the passage, then highlight the term
                  setStart(Math.max(0, hit.char_start - 1_000))
                  setTerms(term.replaceAll('"', '').split(/\s+/).filter((w) => w && !w.startsWith('-')))
                  setJumpSeq((n) => n + 1)
                }}
                onClear={() => setTerms([])}
              />
            </Card>
          )}
          <Card className="gap-0 p-4">
            <h2 className="caps mb-1">Details</h2>
            <KeyValueList
              rows={[
                { label: t('Released', 'Veröffentlicht'), value: `${f.released_at.slice(0, 10)}` },
                { label: t('Period end', 'Periodenende'), value: f.period_end ?? '—' },
                { label: t('Type', 'Art'), value: f.type_name ?? t('Unclassified', 'Nicht klassifiziert') },
                { label: t('File format', 'Dateiformat'), value: f.file_format ?? '—' },
                { label: t('File size', 'Dateigröße'), value: formatBytes(f.file_size) ?? '—' },
                { label: 'Status', value: f.status },
                { label: t('Characters', 'Zeichen'), value: f.char_count ? f.char_count.toLocaleString(numLocale()) : '—' },
              ]}
            />
          </Card>
          <Card className="gap-0 p-4 text-sm">
            <h2 className="caps mb-2">{t('Source', 'Quelle')}</h2>
            <p>{f.source_name}</p>
            <p className="mt-1 text-xs text-muted-foreground">{t('Licence:', 'Lizenz:')} {f.source_licence}</p>
            <p className="mt-2">
              <a href={f.source_url} target="_blank" rel="noreferrer noopener" className="text-link">{t('Open at source', 'Bei der Quelle öffnen')}</a>
            </p>
          </Card>
        </aside>
      </div>
      )}
    </Page>
  )
}

function NeighborLink({ dir, item }: { dir: 'previous' | 'next'; item: { id: string; title: string } | null }) {
  const t = useT()
  const Icon = dir === 'previous' ? ChevronLeft : ChevronRight
  const label = dir === 'previous' ? t('Older filing', 'Älterer Bericht') : t('Newer filing', 'Neuerer Bericht')
  if (!item) {
    return (
      <Button variant="ghost" size="sm" disabled aria-label={`${label}: ${t('none', 'keiner')}`}>
        {dir === 'previous' && <Icon aria-hidden="true" />}
        <span className="hidden sm:inline">{dir === 'previous' ? t('Older', 'Älter') : t('Newer', 'Neuer')}</span>
        {dir === 'next' && <Icon aria-hidden="true" />}
      </Button>
    )
  }
  return (
    <Button variant="ghost" size="sm" asChild>
      <Link to="/filings/$id" params={{ id: item.id }} preload="intent" title={item.title} aria-label={`${label}: ${item.title}`}>
        {dir === 'previous' && <Icon aria-hidden="true" />}
        <span className="hidden sm:inline">{dir === 'previous' ? t('Older', 'Älter') : t('Newer', 'Neuer')}</span>
        {dir === 'next' && <Icon aria-hidden="true" />}
      </Link>
    </Button>
  )
}
