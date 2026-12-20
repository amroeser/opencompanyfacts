import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { FileText } from 'lucide-react'
import { useDeferredValue, useState } from 'react'

import { Skeleton } from '#/components/ui/skeleton'
import { CodeBlock } from '#/components/of/code-block'
import { CompanySearch } from '#/components/of/company-search'
import { Page } from '#/components/of/shell'
import { API_URL, type Filing, q, type SearchHit } from '#/lib/api'
import { numLocale, type T, tr, useT, apiFetch } from '#/lib/i18n'

export const Route = createFileRoute('/')({
  head: () => ({ meta: [{ title: tr('Open Company Facts: read and search what companies file', 'Open Company Facts: lesen und durchsuchen, was Unternehmen veröffentlichen') }] }),
  component: Home,
})

/* Home-only queries. Kept local so lib/api.ts stays with. */
interface Stats { filings: number; companies: number; countries: number; sources: number; latest_filing_at: string | null }
type FilingListItem = Filing & { country_code: string | null }

async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`)
  if (!res.ok) throw new Error(String(res.status))
  return res.json() as Promise<T>
}
const HERO_QUERY = 'semiconductor demand'

/** S01: hero search (F01 starts here), a real cited passage, latest filings, how it works, build on it. */
function Home() {
  const t = useT()
  const [term, setTerm] = useState('')
  const deferred = useDeferredValue(term)
  const navigate = useNavigate()
  const hits = useQuery(q.autocomplete(deferred))
  const stats = useQuery({ queryKey: ['stats'], queryFn: () => getJson<Stats>('/v1/stats'), retry: 1 })
  const latest = useQuery({ queryKey: ['filings', 'latest', 6], queryFn: () => getJson<{ total: number; items: FilingListItem[] }>('/v1/filings?limit=6'), retry: 1 })
  const passage = useQuery({ queryKey: ['hero-passage'], queryFn: () => getJson<SearchHit[]>(`/v1/search?q=${encodeURIComponent(HERO_QUERY)}&k=1`), retry: 1, staleTime: 300_000 })

  return (
    <Page bleed>
      {/* Hero */}
      <section className="relative z-10 overflow-x-clip border-b">
        <div className="bg-ruled pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative mx-auto grid max-w-page gap-12 px-4 pt-14 pb-16 sm:pt-20 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] lg:gap-16 lg:px-8 lg:pt-24 lg:pb-24">
          <div className="min-w-0">
            <h1 className="font-display text-headline text-balance sm:text-display">
              {t('Read what companies file. Cite the exact line.', 'Lesen, was Unternehmen veröffentlichen. Die genaue Zeile zitieren.')}
            </h1>
            <p className="mt-6 max-w-[60ch] text-lg font-normal text-muted-foreground">
              {t(
                'Annual reports straight from public registers, turned into searchable text. Every figure and every sentence links back to the page it came from. No account, no paywall, no monthly cap.',
                'Geschäftsberichte direkt aus öffentlichen Registern, als durchsuchbarer Text. Jede Zahl und jeder Satz verweist auf die Seite, von der er stammt. Kein Konto, keine Bezahlschranke, kein Monatslimit.',
              )}
            </p>
            <div className="mt-8 max-w-2xl">
              <CompanySearch
                hits={(hits.data ?? []).map((h) => ({ id: h.id, slug: h.slug, name: h.name, meta: h.meta, logo_url: h.logo_url }))}
                loading={hits.isFetching}
                value={term}
                onValueChange={setTerm}
                onSelect={(h) => navigate({ to: '/companies/$slug', params: { slug: h.slug } })}
                onSubmit={(v) => v.trim() && navigate({ to: '/search', search: { q: v.trim() } })}
              />
            </div>
            <p className="mt-4 text-sm text-muted-foreground">
              {t('Try a name like', 'Einen Namen versuchen wie')} <button type="button" className="font-medium text-foreground underline decoration-border-strong underline-offset-4 hover:decoration-brand" onClick={() => setTerm('ASML')}>ASML</button> {t('or', 'oder')}{' '}
              <button type="button" className="font-medium text-foreground underline decoration-border-strong underline-offset-4 hover:decoration-brand" onClick={() => setTerm('Nokia')}>Nokia</button>{t(', or paste a legal entity identifier (LEI).', ' oder eine Rechtsträgerkennung (LEI) einfügen.')}
            </p>
            <Coverage stats={stats.data} loading={stats.isPending} failed={stats.isError} />
          </div>

          <HeroPassage hit={passage.data?.[0]} loading={passage.isPending} />
        </div>
      </section>

      {/* Latest filings */}
      <section aria-labelledby="latest-h" className="mx-auto max-w-page px-4 py-16 lg:px-8">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <h2 id="latest-h" className="font-display text-headline font-semibold">{t('Just added', 'Neu hinzugekommen')}</h2>
          <Link to="/filings" className="text-sm font-medium text-link hover:underline">{t('See all filings', 'Alle Veröffentlichungen')}</Link>
        </div>
        <LatestFilings data={latest.data?.items} loading={latest.isPending} failed={latest.isError} />
      </section>

      {/* How it works: a real sequence, so the steps are numbered */}
      <section aria-labelledby="how-h" className="border-y bg-muted/50">
        <div className="mx-auto max-w-page px-4 py-16 lg:px-8">
          <h2 id="how-h" className="font-display text-headline font-semibold">{t('From register to answer', 'Vom Register zur Antwort')}</h2>
          <ol className="mt-10 grid gap-10 md:grid-cols-3 md:gap-8">
            {STEPS(t).map((s, i) => (
              <li key={s.title} className="relative md:pr-6">
                <span className="font-mono text-sm text-brand">{i + 1}</span>
                <h3 className="mt-2 text-lg font-semibold">{s.title}</h3>
                <p className="mt-2 max-w-[42ch] text-muted-foreground">{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      {/* Build on it */}
      <section aria-labelledby="build-h" className="mx-auto max-w-page px-4 pt-16 lg:px-8">
        <h2 id="build-h" className="font-display text-headline font-semibold">{t('Use it from code or from your AI assistant', 'Nutzung aus dem Code oder über Ihren KI-Assistenten')}</h2>
        <div className="mt-8 grid gap-6 lg:grid-cols-2 [&>*]:min-w-0">
          <CodePanel
            title="REST API"
            body={t('Open read access. Filters, windowed text and passage search, documented with OpenAPI.', 'Offener Lesezugriff. Filter, Textausschnitte und Passagensuche, dokumentiert mit OpenAPI.')}
            code={`curl "${API_URL}/v1/search?q=dividend+policy"`}
            linkLabel={t('Read the API reference', 'Zur API-Referenz')}
            href={`${API_URL}/v1/docs`}
          />
          <CodePanel
            title={t('MCP server for AI assistants', 'MCP-Server für KI-Assistenten')}
            body={t('Connect Claude or another Model Context Protocol (MCP) client. Answers cite filing and position. Coming in the next milestone.', 'Claude oder einen anderen Client für das Model Context Protocol (MCP) anbinden. Antworten nennen Veröffentlichung und Fundstelle. Folgt im nächsten Meilenstein.')}
            code="claude mcp add --transport http opencompanyfacts https://opencompanyfacts.example.edu/mcp"
            linkLabel={t('How the MCP server will work', 'So wird der MCP-Server funktionieren')}
            to="/developers"
          />
        </div>
      </section>
    </Page>
  )
}

const STEPS = (t: T) => [
  {
    title: t('Collect from public sources', 'Aus öffentlichen Quellen sammeln'),
    body: t('Filings come from registers that allow reuse, such as filings.xbrl.org for European annual reports. Each one keeps its source and licence.', 'Die Veröffentlichungen stammen aus Registern, die eine Weiterverwendung erlauben, etwa filings.xbrl.org für europäische Geschäftsberichte. Jede behält ihre Quelle und Lizenz.'),
  },
  {
    title: t('Turn documents into text', 'Dokumente in Text umwandeln'),
    body: t('Reports are converted into clean text and split into passages, so a sentence can be found and quoted with its position.', 'Berichte werden in sauberen Text umgewandelt und in Passagen geteilt, sodass sich jeder Satz mit seiner Fundstelle finden und zitieren lässt.'),
  },
  {
    title: t('Search, cite, build', 'Suchen, zitieren, weiterbauen'),
    body: t('Search passages in the browser, call the API from a notebook, or let an AI assistant answer with citations you can check.', 'Passagen im Browser durchsuchen, die API aus einem Notebook aufrufen oder einen KI-Assistenten mit überprüfbaren Belegen antworten lassen.'),
  },
]

function Coverage({ stats, loading, failed }: { stats?: Stats; loading: boolean; failed: boolean }) {
  const t = useT()
  if (failed) return null // coverage line is optional; the page works without it
  if (loading || !stats) return <Skeleton className="mt-10 h-5 w-80 max-w-full" />
  const n = (v: number) => v.toLocaleString(numLocale())
  return (
    <p className="mt-10 max-w-[60ch] border-t pt-5 text-sm text-muted-foreground">
      {t('This instance holds', 'Diese Instanz enthält')} <strong className="font-mono font-medium text-foreground">{n(stats.filings)}</strong> {t('filings from', 'Veröffentlichungen von')}{' '}
      <strong className="font-mono font-medium text-foreground">{n(stats.companies)}</strong> {t('companies in', 'Unternehmen aus')}{' '}
      <strong className="font-mono font-medium text-foreground">{n(stats.countries)}</strong> {t('countries, collected from', 'Ländern, gesammelt aus')}{' '}
      <strong className="font-mono font-medium text-foreground">{n(stats.sources)}</strong> {t('public sources.', 'öffentlichen Quellen.')}
    </p>
  )
}

/** The one bold element: a real passage from a filing, highlighted the way search shows it, with its citation. */
function HeroPassage({ hit, loading }: { hit?: SearchHit; loading: boolean }) {
  const t = useT()
  return (
    <figure className="relative min-w-0 self-center">
      <div className="relative rounded-lg border bg-card px-6 pt-6 pb-5 shadow-card sm:px-8 sm:pt-8">
        <p className="text-sm text-muted-foreground">
          {t('Search', 'Suche')}: <span className="font-medium text-foreground">“{HERO_QUERY}”</span>
        </p>
        {loading ? (
          // same height as the clamped passage (4 lines) so the card does not resize when it arrives
          <div className="mt-4 flex h-[6.5rem] flex-col justify-around" role="status" aria-label={t('Loading example passage', 'Beispielpassage wird geladen')}>
            <Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-11/12" /><Skeleton className="h-4 w-4/5" /><Skeleton className="h-4 w-3/5" />
          </div>
        ) : hit ? (
          <>
            <blockquote className="mt-4 line-clamp-4 text-base leading-relaxed text-pretty">
              <span aria-hidden="true">… </span>
              {hit.snippet.replace(/^\S*\s/, '').replace(/\s\S*$/, '').split(/(<<.*?>>)/g).map((part, i) =>
                part.startsWith('<<')
                  // biome-ignore lint/suspicious/noArrayIndexKey: static split of one snippet
                  ? <mark key={i} className="rounded-xs bg-cite-mark px-0.5 text-foreground">{part.slice(2, -2)}</mark>
                  : part,
              )}
              <span aria-hidden="true"> …</span>
            </blockquote>
            <figcaption className="mt-5 flex items-start gap-2 border-t pt-4 text-sm">
              <FileText className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden="true" />
              <span className="min-w-0">
                <Link to="/filings/$id" params={{ id: hit.filing_id }} className="font-medium hover:text-link">
                  {hit.company_name}, {hit.filing_title}
                </Link>
                <span className="block font-mono text-xs text-muted-foreground">
                  {hit.page_from ? t(`page ${hit.page_from}`, `Seite ${hit.page_from}`) : t('open the passage in the text view', 'Passage in der Textansicht öffnen')}
                </span>
              </span>
            </figcaption>
          </>
        ) : (
          <p className="mt-4 text-muted-foreground">{t('Search any phrase and every hit shows up like this: the passage, highlighted, with the report and position it came from.', 'Nach einer beliebigen Wendung suchen, und jeder Treffer erscheint so: die Passage, hervorgehoben, mit dem Bericht und der Fundstelle, aus der sie stammt.')}</p>
        )}
      </div>
    </figure>
  )
}

function LatestFilings({ data, loading, failed }: { data?: FilingListItem[]; loading: boolean; failed: boolean }) {
  const t = useT()
  if (failed) {
    return <p className="mt-6 rounded-md border border-dashed p-6 text-sm text-muted-foreground">{t('The list of new filings could not be loaded. Search still works, and the list returns when the API answers again.', 'Die Liste neuer Veröffentlichungen konnte nicht geladen werden. Die Suche funktioniert weiterhin; die Liste kehrt zurück, sobald die API wieder antwortet.')}</p>
  }
  if (loading || !data) {
    return (
      <div className="mt-6 divide-y border-y" role="status" aria-label={t('Loading latest filings', 'Neueste Veröffentlichungen werden geladen')}>
        {Array.from({ length: 4 }, (_, i) => <div key={i} className="py-4"><Skeleton className="h-5 w-2/3" /></div>)}
      </div>
    )
  }
  if (data.length === 0) return <p className="mt-6 text-sm text-muted-foreground">{t('No filings in this instance yet. Run an ingest to add some.', 'Noch keine Veröffentlichungen in dieser Instanz. Ein Import fügt welche hinzu.')}</p>
  return (
    <ul className="mt-6 divide-y border-y">
      {data.map((f) => (
        <li key={f.id} className="grid grid-cols-[1fr_auto] items-baseline gap-x-6 gap-y-1 py-3 sm:grid-cols-[7rem_minmax(0,16rem)_1fr]">
          <span className="order-2 font-mono text-sm text-muted-foreground sm:order-none">{f.released_at.slice(0, 10)}</span>
          <Link to="/companies/$slug" params={{ slug: f.company_slug }} className="order-1 truncate font-medium hover:text-link sm:order-none">
            {f.company_name}
          </Link>
          <Link to="/filings/$id" params={{ id: f.id }} className="order-3 col-span-2 truncate text-muted-foreground hover:text-foreground sm:col-span-1">
            {f.title}
          </Link>
        </li>
      ))}
    </ul>
  )
}

function CodePanel({ title, body, code, linkLabel, href, to }: { title: string; body: string; code: string; linkLabel: string; href?: string; to?: '/developers' }) {
  const t = useT()
  return (
    <article className="flex flex-col rounded-lg border bg-card p-6">
      <h3 className="text-lg font-semibold">{title}</h3>
      <p className="mt-2 text-muted-foreground">{body}</p>
      <div className="mt-5">
        <CodeBlock code={code} label={t(`${title} example`, `${title}: Beispiel`)} wrap />
      </div>
      <p className="mt-4 text-sm">
        {to ? <Link to={to} className="font-medium text-link hover:underline">{linkLabel}</Link> : <a href={href} className="font-medium text-link hover:underline">{linkLabel}</a>}
      </p>
    </article>
  )
}
