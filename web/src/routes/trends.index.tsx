import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { Maximize2, PanelRight, Radar } from 'lucide-react'
import { useMemo, useState } from 'react'

import { useDebounced } from '#/lib/use-debounced'

import { Card } from '#/components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '#/components/ui/dialog'
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '#/components/ui/sheet'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, PageHeader } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { type SliceBy, stageLabel, TrendRadar } from '#/components/of/trend-radar'
import { ThemeBody } from '#/components/of/trend-theme'
import { TrendReportButton } from '#/components/of/trend-report-button'
import { fixed, frac } from '#/lib/format'
import { type Lang, tr, useLang, useT } from '#/lib/i18n'
import { PHASE_LABEL, type Phase, pts, qt, type Trend } from '#/lib/trends-api'
import { cn } from '#/lib/utils'

const displayNames: Partial<Record<Lang, Intl.DisplayNames | null>> = {}
const regionNames = (lang: Lang) =>
  (displayNames[lang] ??= typeof Intl !== 'undefined' && 'DisplayNames' in Intl ? new Intl.DisplayNames([lang], { type: 'region' }) : null)
const RADAR_MAX = 36           // more dots than this stop being readable; the list shows the rest

interface Search { scope?: string; year?: number; theme?: number; q?: string; by?: 'industry'; wide?: true }

export const Route = createFileRoute('/trends/')({
  head: () => ({ meta: [{ title: tr('Trend radar · Open Company Facts', 'Trendradar · Open Company Facts') }] }),
  // view, year and the open theme live in the URL: a view can be shared and Back closes the panel
  validateSearch: (s: Record<string, unknown>): Search => ({
    scope: typeof s.scope === 'string' && /^(all|[A-Z]{2}(\.[A-Z]{2})?|c:[A-Z]{2})$/.test(s.scope) && s.scope !== 'all' ? s.scope : undefined,
    year: Number.isInteger(Number(s.year)) && Number(s.year) > 1990 ? Number(s.year) : undefined,
    theme: Number.isInteger(Number(s.theme)) && Number(s.theme) > 0 ? Number(s.theme) : undefined,
    q: typeof s.q === 'string' && s.q.trim() ? s.q.slice(0, 80) : undefined,
    by: s.by === 'industry' ? 'industry' : undefined,
    wide: s.wide === true || s.wide === 'true' ? true : undefined,
  }),
  loader: ({ context }) => {
    if (typeof window === 'undefined') return
    void context.queryClient.prefetchQuery(qt.scopes())
  },
  component: TrendsPage,
})

function Rank({ t, rank }: { t: Trend; rank: number }) {
  return (
    <span aria-hidden="true" className={cn('inline-grid size-6 shrink-0 place-items-center rounded-full border-2 border-chart-1 font-mono text-[10px] font-semibold tabular-nums',
      t.stage === 'emerging' || !t.significant ? 'bg-background text-foreground' : 'bg-chart-1 text-background', !t.significant && 'border-dashed')}>{rank}</span>
  )
}

function TrendsPage() {
  const sp = Route.useSearch()
  // `tl`, not `t`: in this page `t` is a theme (Trend) throughout
  const tl = useT()
  const [lang] = useLang()
  const navigate = useNavigate({ from: '/trends/' })
  const scope = sp.scope ?? 'all'
  const scopes = useQuery(qt.scopes())
  const list = useQuery(qt.list(scope, sp.year))
  const phases = useQuery(qt.phases())
  const phaseMap = new Map((phases.data?.themes ?? []).filter((p) => p.phase !== 'unknown').map((p) => [p.id, p.phase]))
  const phaseOf = (id: number) => phaseMap.get(id)
  const [all, setAll] = useState(false)
  const [active, setActive] = useState<number | null>(null)
  const [q, setQ] = useState(sp.q ?? '')
  const query = useDebounced(q.trim().toLowerCase(), 150)
  const set = (p: Partial<Search>) => void navigate({ search: (s) => ({ ...s, ...p }), replace: !('theme' in p) })

  const sc = scopes.data?.scopes.find((s) => s.scope === scope)
  const yearRows = (sc?.years ?? []).filter((y) => (y.panel ?? 0) >= (scopes.data?.min_panel ?? 8))
  const years = yearRows.map((y) => y.year)
  // a year with under half the scope's largest panel is still being reported (the server opens on the last full year)
  const fullest = Math.max(0, ...yearRows.map((y) => y.panel ?? 0))
  // older windows have smaller panels because coverage grew; only a year after the last full one is still coming in
  const lastFull = Math.max(0, ...yearRows.filter((y) => (y.panel ?? 0) >= fullest / 2).map((y) => y.year))
  const partial = new Set(yearRows.filter((y) => y.year > lastFull).map((y) => y.year))
  const d = list.data
  const segment = (t: Trend) => (t.category ? d?.categories?.[t.category] : null) ?? tl('Other', 'Sonstige')
  const order = useMemo(() => Object.values(d?.categories ?? {}), [d?.categories])
  const sliceBy = useMemo<SliceBy | undefined>(() => sp.by === 'industry' ? undefined
    : (t) => ({ name: (t.category ? d?.categories?.[t.category] : null) ?? tl('Other', 'Sonstige'), key: null }), [sp.by, d?.categories, tl])
  // confirmed trends first; while none is significant, the strongest rises are shown as a watchlist, marked as such
  const confirmed = (d?.themes ?? []).filter((t) => t.direction === 'rising' && t.significant)
  // watchlist: at least three more companies than a year before (the report's threshold), most companies first
  const net = (t: Trend) => (t.gained ?? 0) - (t.lost ?? 0)
  // a candidate needs a false discovery rate below 25 % (app.trends.WATCH_Q): above it a rise is as likely noise
  const candidate = (t: Trend) => (t.q_value ?? 1) < 0.25
  const watch = confirmed.length > 0 ? [] : (d?.themes ?? []).filter((t) => t.direction === 'rising' && (t.excess ?? 0) > 0 && net(t) >= 3 && candidate(t))
    .sort((a, b) => net(b) - net(a) || (a.p_value ?? 1) - (b.p_value ?? 1)).slice(0, 24)
  const watching = confirmed.length === 0 && watch.length > 0
  // beside confirmed trends: the next rises that miss the significance test, as a marked watchlist (as in the report)
  const nearly = confirmed.length === 0 ? [] : (d?.themes ?? []).filter((t) => t.direction === 'rising' && !t.significant && (t.excess ?? 0) > 0 && net(t) >= 3 && candidate(t))
    .sort((a, b) => (a.q_value ?? 1) - (b.q_value ?? 1) || net(b) - net(a)).slice(0, 8)
  const risingEvery = watching ? watch : confirmed
  const radarThemes = risingEvery.slice(0, RADAR_MAX)
  const risingAll = risingEvery
  const rising = radarThemes
  const fading = (d?.themes ?? []).filter((t) => t.direction === 'fading' && t.significant)
  const sectors = (scopes.data?.scopes ?? []).filter((s) => s.level === 'sector')
  const groups = (scopes.data?.scopes ?? []).filter((s) => s.level === 'group')
  // countries with enough companies for a panel; named in the reader's language
  const countries = (scopes.data?.scopes ?? []).filter((s) => s.level === 'country' && s.years.some((y) => (y.panel ?? 0) >= (scopes.data?.min_panel ?? 8)))
    .map((s) => ({ ...s, name: regionNames(lang)?.of(s.scope.slice(2)) ?? s.name })).sort((a, b) => a.name.localeCompare(b.name, lang))

  return (
    <Page>
      <PageHeader source={tl('Annual reports', 'Geschäftsberichte')} title={tl('Trend radar', 'Trendradar')}
        lede={tl(
          'Themes that more and more companies take up in their annual reports, over three years and by industry. Every dot counts real passages: open one to read them, with the page in the report.',
          'Themen, die immer mehr Unternehmen in ihren Geschäftsberichten aufgreifen, über drei Jahre und nach Branche. Jeder Punkt zählt echte Textstellen: Öffnen Sie einen, um sie mit der Seite im Bericht zu lesen.',
        )} />

      <div className="mt-6 flex flex-wrap items-center gap-3">
        <label htmlFor="trend-scope" className="sr-only">{tl('Industry', 'Branche')}</label>
        <select id="trend-scope" name="scope" value={scope} onChange={(e) => set({ scope: e.target.value === 'all' ? undefined : e.target.value, year: undefined, theme: undefined })}
          className="h-9 w-full rounded-md border border-input bg-background px-2 text-base text-foreground sm:w-72 md:text-sm">
          <option value="all">{tl('All companies', 'Alle Unternehmen')}</option>
          {countries.length > 0 && <optgroup label={tl('Countries', 'Länder')}>{countries.map((s) => <option key={s.scope} value={s.scope}>{s.name}</option>)}</optgroup>}
          <optgroup label={tl('Sectors', 'Sektoren')}>{sectors.map((s) => <option key={s.scope} value={s.scope}>{s.name}</option>)}</optgroup>
          {sectors.map((s) => {
            const gs = groups.filter((g) => g.scope.startsWith(`${s.scope}.`) && g.years.some((y) => (y.panel ?? 0) >= (scopes.data?.min_panel ?? 8)))
            return gs.length > 0 && <optgroup key={s.scope} label={s.name}>{gs.map((g) => <option key={g.scope} value={g.scope}>{g.name}</option>)}</optgroup>
          })}
        </select>
        {years.length > 1 && (
          <div role="group" aria-label={tl('Fiscal year', 'Geschäftsjahr')} className="inline-flex max-w-full overflow-x-auto rounded-md border p-0.5">
            {years.map((y) => (
              <button key={y} type="button" aria-pressed={d?.year === y} onClick={() => set({ year: y })}
                title={partial.has(y) ? tl(`FY${y}: reports still coming in, ${yearRows.find((r) => r.year === y)?.panel} companies so far`, `FY${y}: Berichte gehen noch ein, bisher ${yearRows.find((r) => r.year === y)?.panel} Unternehmen`) : undefined}
                className={cn('h-8 shrink-0 whitespace-nowrap rounded px-2 text-sm sm:px-3 tabular-nums transition-colors hover:bg-muted', d?.year === y && 'bg-muted font-medium')}>
                FY{yearRows.find((r) => r.year === y)?.base_year ?? y - 3}–{String(y).slice(2)}{partial.has(y) && <span className="ml-1 text-xs font-normal text-muted-foreground">{tl('so far', 'bisher')}</span>}
              </button>
            ))}
          </div>
        )}
        <label htmlFor="trend-q" className="sr-only">{tl('Find a theme', 'Thema finden')}</label>
        <input id="trend-q" type="search" name="theme" autoComplete="off" spellCheck={false} value={q} placeholder={tl('Find a theme, e.g. tariffs…', 'Thema finden, z. B. Zölle…')}
          onChange={(e) => { setQ(e.target.value); void navigate({ search: (s) => ({ ...s, q: e.target.value.trim() || undefined }), replace: true }) }}
          className="h-9 w-full rounded-md border border-input bg-background px-3 text-base sm:ml-auto sm:w-64 md:text-sm" />
      </div>
      <p className="mt-2 min-h-5 text-xs text-muted-foreground">
        {d?.panel ? <>{tl('The same ', 'Dieselben ')}<span className="tabular-nums">{d.panel}</span>{tl(
          ` companies, with an annual report in FY${d.base_year} and in FY${d.year}. A theme rises when significantly more of them took it up than dropped it, beyond the drift of all themes (reports grow).`,
          ` Unternehmen mit einem Geschäftsbericht in FY${d.base_year} und in FY${d.year}. Ein Thema steigt, wenn signifikant mehr von ihnen es aufgegriffen als fallen gelassen haben, über die Drift aller Themen hinaus (Berichte werden länger).`,
        )}</> : ' '}
      </p>
      {d?.year ? (
        <div className="mt-3"><TrendReportButton scope={scope} year={d.year} name={d.scope_name ?? sc?.name ?? scope} /></div>
      ) : null}

      {list.isPending || scopes.isPending ? (
        <div role="status" aria-label={tl('Loading the trend radar', 'Trendradar wird geladen')} className="mt-4 grid gap-6 lg:grid-cols-[minmax(0,600px)_minmax(0,1fr)]">
          <Skeleton className="aspect-square w-full rounded-full" /><div className="space-y-2">{['a', 'b', 'c', 'd', 'e', 'f', 'g', 'h', 'i', 'j'].map((k) => <Skeleton key={k} className="h-12" />)}</div>
        </div>
      ) : list.isError ? (
        <Card className="mt-4 p-4 text-sm" role="alert">{tl('The trend radar could not be loaded.', 'Das Trendradar konnte nicht geladen werden.')} <button type="button" className="text-link underline" onClick={() => void list.refetch()}>{tl('Try again', 'Erneut versuchen')}</button></Card>
      ) : risingEvery.length === 0 ? (
        <Card className="mt-4 p-0"><EmptyState icon={<Radar className="size-5" aria-hidden="true" />} title={tl('No theme rises significantly here', 'Hier steigt kein Thema signifikant')}
          body={d?.panel
            ? tl(
              `Among the ${d.panel} companies with reports in FY${d.base_year} and FY${d.year}, no theme gained enough to rule out chance. Pick a wider industry or all companies.`,
              `Unter den ${d.panel} Unternehmen mit Berichten in FY${d.base_year} und FY${d.year} hat kein Thema genug zugelegt, um Zufall auszuschließen. Wählen Sie eine breitere Branche oder alle Unternehmen.`,
            )
            : tl('There are not enough companies with annual reports in both years in this view.', 'In dieser Ansicht gibt es nicht genug Unternehmen mit Geschäftsberichten in beiden Jahren.')}
          action={scope !== 'all' ? <Link to="/trends" className="text-link hover:underline">{tl('All companies', 'Alle Unternehmen')}</Link> : undefined} /></Card>
      ) : (
        <div className={cn('mt-4 grid items-start gap-6 transition-opacity lg:grid-cols-[minmax(0,600px)_minmax(0,1fr)]', list.isPlaceholderData && 'opacity-60')}>
          <Card className="p-4 shadow-none lg:sticky lg:top-20">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div role="group" aria-label={tl('Slices of the radar', 'Segmente des Radars')} className="inline-flex rounded-md border p-0.5 text-xs">
                {([[undefined, tl('Segments', 'Segmente')], ['industry', tl('Industries', 'Branchen')]] as const).map(([v, l]) => (
                  <button key={v ?? 'segments'} type="button" aria-pressed={sp.by === v} onClick={() => set({ by: v })}
                    className={cn('h-7 rounded px-2.5 font-medium', sp.by === v ? 'bg-muted text-foreground' : 'text-muted-foreground hover:text-foreground')}>{l}</button>
                ))}
              </div>
            </div>
            <TrendRadar phaseOf={(id) => { const p = phaseOf(id); return p ? PHASE_LABEL[p as Phase] : undefined }} themes={radarThemes} year={d?.year ?? null} active={active} onActive={setActive} onOpen={(id) => set({ theme: id })} query={query}
              sliceBy={sliceBy} order={sp.by === 'industry' ? undefined : order} thresholds={d?.rings}
              onSlice={sp.by === 'industry' ? (key) => {
                setActive(null)
                void navigate({ search: (s) => ({ ...s, scope: key, year: undefined, theme: undefined }) })
              } : undefined}
              caption={`${tl(
                `Nearer the centre: named by more of the companies (rings at ${frac(d?.rings?.growing ?? 0.1, 0)} and ${frac(d?.rings?.established ?? 0.25, 0)}) · trail: where it stood in FY${d?.base_year}`,
                `Näher an der Mitte: von mehr Unternehmen genannt (Ringe bei ${frac(d?.rings?.growing ?? 0.1, 0)} und ${frac(d?.rings?.established ?? 0.25, 0)}) · Spur: Stand in FY${d?.base_year}`,
              )} · ${sp.by === 'industry'
                ? tl(
                  `slices: where it rises most${scope === 'all' ? ' (open a sector to see its groups)' : ''}`,
                  `Segmente: wo es am stärksten steigt${scope === 'all' ? ' (einen Sektor öffnen, um seine Gruppen zu sehen)' : ''}`,
                )
                : tl('segments: what the theme is about', 'Segmente: worum es im Thema geht')}`} />
          </Card>
          <Card className="gap-0 p-0 shadow-none">
            {watching && (
              <p className="border-b bg-warning-soft/50 px-4 py-2.5 text-xs leading-relaxed">
                <span className="font-semibold">{tl('Watchlist, not yet significant.', 'Beobachtungsliste, noch nicht signifikant.')}</span>{' '}
                {tl(
                  `No topic rises beyond chance among the ${d?.panel} companies with reports in both years. These are the largest rises so far; they become trends once more companies follow.`,
                  `Unter den ${d?.panel} Unternehmen mit Berichten in beiden Jahren steigt kein Thema über den Zufall hinaus. Dies sind die bisher größten Anstiege; zu Trends werden sie, sobald mehr Unternehmen folgen.`,
                )}
              </p>
            )}
            <h2 className="border-b px-4 py-3 text-sm font-semibold">{watching ? tl('Largest rises', 'Größte Anstiege') : tl('Rising', 'Steigend')} <span className="font-normal text-muted-foreground">· {risingAll.length > rising.length
              ? tl(`the ${rising.length} strongest of ${risingAll.length}`, `die ${rising.length} stärksten von ${risingAll.length}`)
              : tl(`${rising.length} ${rising.length === 1 ? 'theme' : 'themes'}`, `${rising.length} ${rising.length === 1 ? 'Thema' : 'Themen'}`)}</span></h2>
            <ol className="divide-y">
              {(all || query ? risingAll : rising).map((t) => (!query || t.label.toLowerCase().includes(query) || (t.summary ?? '').toLowerCase().includes(query) || t.phrases.some((p) => p.toLowerCase().includes(query))) && (
                <li key={t.id} onPointerEnter={(e) => { if (e.pointerType === 'mouse') setActive(t.id) }} onPointerLeave={(e) => { if (e.pointerType === 'mouse') setActive(null) }}
                  className={cn('transition-colors', active === t.id && 'bg-muted')}>
                  <button type="button" onClick={() => set({ theme: t.id })} onFocus={() => setActive(t.id)} onBlur={() => setActive(null)}
                    className="grid w-full grid-cols-[1.5rem_minmax(0,1fr)_auto] items-center gap-x-3 px-4 py-2.5 text-left outline-none focus-visible:bg-muted">
                    <Rank t={t} rank={risingEvery.indexOf(t) + 1} />
                    <span className="min-w-0">
                      <span className="block truncate font-medium text-link">{t.label}</span>
                      <span className="line-clamp-2 text-xs text-foreground/80">{t.summary ?? t.phrases.slice(0, 4).join(' · ')}</span>
                      <span className="block text-pretty text-xs text-muted-foreground">{segment(t)} · {stageLabel(tl)[t.stage]}{t.co.length > 0 ? tl(` · taken up with ${t.co.length} other${t.co.length === 1 ? '' : 's'}`, ` · zusammen mit ${t.co.length} anderen aufgegriffen`) : ''}{phaseOf(t.id) ? ` · ${PHASE_LABEL[phaseOf(t.id) as Phase]}` : ''}{t.strongest_in ? tl(` · most in ${t.strongest_in.name}`, ` · am meisten in ${t.strongest_in.name}`) : ''}{t.spread > 1 ? tl(` · rising in ${t.spread} ${scope === 'all' ? 'sectors' : 'groups'}`, ` · steigend in ${t.spread} ${scope === 'all' ? 'Sektoren' : 'Gruppen'}`) : ''}</span>
                    </span>
                    <span className="text-right font-mono text-xs tabular-nums">
                      <span className="block text-sm font-semibold text-foreground" title={tl(`${t.gained} took it up since FY${t.base_year}, ${t.lost} dropped it`, `${t.gained} seit FY${t.base_year} aufgegriffen, ${t.lost} fallen gelassen`)}>{net(t) > 0 ? '+' : ''}{net(t)} <span className="font-normal text-muted-foreground">{tl('net', 'netto')}</span></span>
                      <span className="block text-muted-foreground" title={t.excess !== null ? tl(`${pts(t.excess)} beyond the companies’ general take-up of topics`, `${pts(t.excess)} über die allgemeine Themenaufnahme der Unternehmen hinaus`) : undefined}>{t.panel_before} → {t.panel_now} {tl('of', 'von')} {t.panel}</span>
                    </span>
                  </button>
                </li>
              ))}
              {query && !risingAll.some((t) => t.label.toLowerCase().includes(query) || (t.summary ?? '').toLowerCase().includes(query) || t.phrases.some((p) => p.toLowerCase().includes(query))) && (
                <li className="px-4 py-3 text-sm text-muted-foreground">{tl(`No theme matches “${query}”.`, `Kein Thema passt zu „${query}“.`)} <button type="button" className="text-link underline" onClick={() => { setQ(''); set({ q: undefined }) }}>{tl('Clear the search', 'Suche zurücksetzen')}</button></li>
              )}
            </ol>
            {!query && risingAll.length > rising.length && (
              <button type="button" onClick={() => setAll((v) => !v)} className="w-full border-t px-4 py-2.5 text-left text-sm font-medium text-link hover:bg-muted">
                {all
                  ? tl(`Show the ${rising.length} on the radar`, `Die ${rising.length} im Radar zeigen`)
                  : tl(`Show all ${risingAll.length} rising themes`, `Alle ${risingAll.length} steigenden Themen zeigen`)}
              </button>
            )}
            {nearly.length > 0 && (
              <section className="border-t" aria-labelledby="trend-watch">
                <h3 id="trend-watch" className="px-4 pt-3 text-sm font-semibold">{tl('Watchlist', 'Beobachtungsliste')} <span className="font-normal text-muted-foreground">· {tl('rising, chance not yet ruled out', 'steigend, Zufall noch nicht ausgeschlossen')}</span></h3>
                <ul className="divide-y pb-1">
                  {nearly.map((t) => (
                    <li key={t.id}>
                      <button type="button" onClick={() => set({ theme: t.id })} className="flex w-full items-center justify-between gap-3 px-4 py-2 text-left text-sm hover:bg-muted">
                        <span className="truncate">{t.label}</span>
                        <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground" title={tl(
                          `${t.gained} started naming it, ${t.lost} stopped; chance not ruled out (q ${t.q_value != null ? fixed(t.q_value, t.q_value < 0.1 ? 3 : 2) : '–'})`,
                          `${t.gained} nennen es neu, ${t.lost} nicht mehr; Zufall nicht ausgeschlossen (q ${t.q_value != null ? fixed(t.q_value, t.q_value < 0.1 ? 3 : 2) : '–'})`,
                        )}>+{net(t)} {tl('net', 'netto')} · q {t.q_value != null ? fixed(t.q_value, t.q_value < 0.1 ? 3 : 2) : '–'}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {fading.length > 0 && (
              <details className="border-t">
                <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">{tl('Fading', 'Rückläufig')} <span className="font-normal text-muted-foreground">· {tl(
                  `${fading.length} ${fading.length === 1 ? 'theme' : 'themes'} named by fewer companies`,
                  `${fading.length} ${fading.length === 1 ? 'Thema' : 'Themen'}, von weniger Unternehmen genannt`,
                )}</span></summary>
                <ul className="divide-y">
                  {fading.map((t) => (
                    <li key={t.id}>
                      <button type="button" onClick={() => set({ theme: t.id })} className="flex w-full items-center justify-between gap-3 px-4 py-2 text-left text-sm hover:bg-muted">
                        <span className="truncate">{t.label}</span>
                        <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground">{pts(t.change)} · {frac(t.share, 0)}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </Card>
        </div>
      )}
      {d && <p className="mt-6 max-w-[80ch] text-xs text-muted-foreground">{d.method}</p>}

      {/* the theme: a side panel beside the radar, or large in the middle of the page (wide, kept in the URL) */}
      {(() => {
        const title = (d?.themes ?? []).find((t) => t.id === sp.theme)?.label ?? tl('Theme', 'Thema')
        const close = (o: boolean) => { if (!o) set({ theme: undefined, wide: undefined }) }
        const body = sp.theme !== undefined && (
          <>
            <div className="mb-3 flex items-center gap-2 pr-8">
              <button type="button" onClick={() => void navigate({ search: (s) => ({ ...s, wide: sp.wide ? undefined : true }), replace: true })}
                className="inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium hover:bg-muted">
                {sp.wide ? <><PanelRight className="size-3.5" aria-hidden="true" />{tl('Side panel', 'Seitenleiste')}</> : <><Maximize2 className="size-3.5" aria-hidden="true" />{tl('Enlarge', 'Vergrößern')}</>}
              </button>
              <Link to="/trends/$id" params={{ id: String(sp.theme) }} search={{ scope: sp.scope }} className="text-xs font-medium text-link hover:underline">{tl('Open as a page →', 'Als Seite öffnen →')}</Link>
            </div>
            <ThemeBody id={sp.theme} scope={scope} />
          </>
        )
        return sp.wide ? (
          <Dialog open={sp.theme !== undefined} onOpenChange={close}>
            <DialogContent className="block max-h-[90vh] overflow-y-auto p-6 sm:max-w-5xl">
              <DialogTitle className="sr-only">{title}</DialogTitle>
              <DialogDescription className="sr-only">{tl('Numbers and passages of the theme', 'Zahlen und Textstellen des Themas')}</DialogDescription>
              {body}
            </DialogContent>
          </Dialog>
        ) : (
          <Sheet open={sp.theme !== undefined} onOpenChange={close}>
            <SheetContent className="w-full overflow-y-auto p-5 sm:max-w-xl">
              <SheetTitle className="sr-only">{title}</SheetTitle>
              <SheetDescription className="sr-only">{tl('Numbers and passages of the theme', 'Zahlen und Textstellen des Themas')}</SheetDescription>
              {body}
            </SheetContent>
          </Sheet>
        )
      })()}
    </Page>
  )
}
