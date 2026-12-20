/* One theme of the trend radar: its numbers, where it rises, and the passages that count each company. Used in the side
   panel of the radar and on the theme's own page. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'

import { TrendReportButton } from '#/components/of/trend-report-button'
import { ArrowUpRight } from 'lucide-react'
import { useState } from 'react'

import { Skeleton } from '#/components/ui/skeleton'
import { frac } from '#/lib/format'
import { type T, useLang, useT } from '#/lib/i18n'
import { type Mention, type Quote, pts, qt, sectionName } from '#/lib/trends-api'
import { cn } from '#/lib/utils'
import { BarChart } from './bar-chart'
import { TrendSignals } from './trend-signals'

/** A false discovery rate as a reader says it ("0.3 %", "96 %"). Pure. */
const fdr = (q: number | null | undefined, t: T) => q === null || q === undefined ? t('n/a', 'k. A.') : q < 0.001 ? t('below 0.1 %', 'unter 0,1 %') : frac(q, q < 0.1 ? 1 : 0)

/** The snippet with the counted phrase marked (first occurrence, any case). */
function Marked({ text, phrase }: { text: string; phrase: string | null }) {
  const i = phrase ? text.toLowerCase().indexOf(phrase.toLowerCase()) : -1
  if (!phrase) return <>{text}</>
  if (i < 0) return <>{text}</>
  return <>{text.slice(0, i)}<mark className="rounded-sm bg-cite-mark px-0.5 text-foreground">{text.slice(i, i + phrase.length)}</mark>{text.slice(i + phrase.length)}</>
}

function Passage({ m }: { m: Mention }) {
  const t = useT()
  return (
    <li className="rounded-md border-l-2 border-brand bg-muted/60 px-3 py-2.5">
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1 text-sm">
        <Link to="/companies/$slug" params={{ slug: m.slug }} className="font-medium hover:underline">{m.name}</Link>
        {m.new && <span className="rounded-full bg-success-soft px-2 py-0.5 text-xs text-foreground">{t(`new in FY${m.year}`, `neu im FY${m.year}`)}</span>}
        <span className="text-xs text-muted-foreground">FY{m.year} · {sectionName(m.section)}{m.page ? ` · ${t('p.', 'S.')} ${m.page}` : ''}{m.passages > 1 ? ` · ${m.passages} ${t('passages', 'Textstellen')}` : ''}</span>
      </div>
      <blockquote className="mt-1 text-sm leading-relaxed text-pretty">“<Marked text={m.snippet} phrase={m.phrase} />”</blockquote>
      <Link to="/filings/$id" params={{ id: m.filing_id }} search={{ at: m.at, hl: m.phrase ?? undefined }}
        className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-link hover:underline">
        {m.page ? t(`Open page ${m.page} in the report`, `Seite ${m.page} im Bericht öffnen`) : t('Open the passage in the report', 'Textstelle im Bericht öffnen')} <ArrowUpRight className="size-3" aria-hidden="true" />
      </Link>
    </li>
  )
}

/** One of the passages nearest the topic's centre: what a company writes about it, as context. */
function QuoteCard({ m }: { m: Quote }) {
  const t = useT()
  return (
    <figure className="flex flex-col rounded-md bg-muted/60 p-3">
      <blockquote className="text-sm leading-relaxed text-pretty">“{m.snippet}”</blockquote>
      <figcaption className="mt-auto pt-2 text-xs text-muted-foreground">
        <Link to="/companies/$slug" params={{ slug: m.slug }} className="font-medium text-foreground hover:underline">{m.name}</Link>
        {' · '}FY{m.year} · {sectionName(m.section)}{m.page ? ` · ` : ''}
        {m.page && <Link to="/filings/$id" params={{ id: m.filing_id }} search={{ at: m.at, hl: m.phrase ?? undefined }} className="text-link hover:underline">{t('p.', 'S.')} {m.page}</Link>}
      </figcaption>
    </figure>
  )
}

/** A country scope ("c:DE") named in the site language; the server knows English country names only. */
function scopeName(scope: string, name: string, lang: string): string {
  if (!scope.startsWith('c:') || typeof Intl === 'undefined' || !('DisplayNames' in Intl)) return name
  try { return new Intl.DisplayNames([lang], { type: 'region' }).of(scope.slice(2)) ?? name } catch { return name }
}

export function ThemeBody({ id, scope, headingLevel = 2 }: { id: number; scope: string; headingLevel?: 1 | 2 }) {
  const t = useT()
  const [lang] = useLang()
  const [limit, setLimit] = useState(20)
  const q = useQuery(qt.theme(id, scope, limit))
  const H = headingLevel === 1 ? 'h1' : 'h2'
  if (q.isPending) return (
    <div role="status" aria-label={t('Loading theme', 'Thema wird geladen')} className="space-y-3">
      <Skeleton className="h-8 w-2/3" /><Skeleton className="h-16" /><Skeleton className="h-40" />
      {['a', 'b', 'c', 'd'].map((k) => <Skeleton key={k} className="h-24" />)}
    </div>
  )
  if (q.isError || !q.data) return <p role="alert" className="text-sm">{t('This theme could not be loaded.', 'Dieses Thema konnte nicht geladen werden.')} <button type="button" className="text-link underline" onClick={() => void q.refetch()}>{t('Try again', 'Erneut versuchen')}</button></p>
  const d = q.data
  const last = d.series.find((s) => s.year === d.year) ?? d.series.at(-1)
  // a year with under half the largest panel is still being reported: drawn faint, the page's own year in focus
  const shareRows = d.series.filter((s) => s.panel && s.panel_now != null)
  const fullest = Math.max(0, ...shareRows.map((s) => s.panel ?? 0))
  const bars = shareRows.map((s) => {
    const partial = (s.panel ?? 0) < fullest / 2
    return { year: s.year, partial, label: `FY${s.year}${partial ? t(' so far', ' bisher') : ''}`, value: (100 * (s.panel_now ?? 0)) / (s.panel ?? 1) }
  })
  const w = d.window
  const change = w ? (w.panel_now - w.panel_before) / w.panel : null
  const shown = d.mentions
  return (
    <article className="@container space-y-6">
      <header>
        <p className="text-xs text-muted-foreground">{scopeName(d.scope, d.scope_name, lang)} · FY{d.year}</p>
        <H className={cn('mt-1 font-display font-semibold text-balance', headingLevel === 1 ? 'text-headline' : 'text-2xl')}>{d.label}</H>
        {d.summary && <p className="mt-2 max-w-prose text-base leading-relaxed text-pretty">{d.summary}</p>}
        {d.phrases.length > 0 && (
          <div className="mt-3">
            <p className="sr-only">{t('Key phrases', 'Schlüsselbegriffe')}</p>
            <ul className="flex flex-wrap gap-1.5" aria-label={t('Key phrases: the words that set this topic apart', 'Schlüsselbegriffe: die Wörter, die dieses Thema abgrenzen')}>
              {d.phrases.slice(0, 10).map((p) => <li key={p} className="rounded-full border px-2 py-0.5 text-xs text-muted-foreground">{p}</li>)}
            </ul>
          </div>
        )}
      </header>
      {d.window && <TrendReportButton compact scope={d.scope} year={d.year} name={d.scope_name} theme={{ id: d.id, label: d.label }} />}
      {d.quotes.length > 0 && (
        <section>
          <h3 className="text-sm font-semibold">{t('What companies write', 'Was Unternehmen schreiben')} <span className="font-normal text-muted-foreground">· {t('the passages nearest the topic', 'die Textstellen, die dem Thema am nächsten sind')}</span></h3>
          <div className="mt-2 grid gap-2 @2xl:grid-cols-3">{d.quotes.map((m) => <QuoteCard key={m.company_id} m={m} />)}</div>
        </section>
      )}
      {w ? (
        w.significant
          ? <p className="rounded-md bg-success-soft px-3 py-2 text-sm"><span className="font-semibold">{t('Significant', 'Signifikant')}</span> · {w.direction === 'fading'
              ? t(`since FY${w.base_year}, more of the same companies dropped it than the movement of all topics explains (false discovery rate ${fdr(w.q_value, t)}).`, `seit FY${w.base_year} haben es mehr derselben Unternehmen fallen gelassen, als die Bewegung aller Themen erklärt (Falscherkennungsrate ${fdr(w.q_value, t)}).`)
              : t(`since FY${w.base_year}, more of the same companies took it up than the movement of all topics explains (false discovery rate ${fdr(w.q_value, t)}).`, `seit FY${w.base_year} haben es mehr derselben Unternehmen aufgegriffen, als die Bewegung aller Themen erklärt (Falscherkennungsrate ${fdr(w.q_value, t)}).`)}</p>
          : <p className="rounded-md bg-warning-soft/60 px-3 py-2 text-sm"><span className="font-semibold">{t('Not a trend yet', 'Noch kein Trend')}</span> · {t(`since FY${w.base_year} the change could still be chance (false discovery rate ${fdr(w.q_value, t)}).`, `seit FY${w.base_year} kann die Veränderung noch Zufall sein (Falscherkennungsrate ${fdr(w.q_value, t)}).`)}</p>
      ) : null}
      {w && w.stability != null && (
        <section aria-labelledby="robust-h">
          <h3 id="robust-h" className="text-sm font-semibold">{t('How robust it is', 'Wie belastbar das ist')}</h3>
          <dl className="mt-2 grid gap-px overflow-hidden rounded-md border bg-border text-sm sm:grid-cols-3">
            <div className="bg-background p-3">
              <dt className="text-xs text-muted-foreground">{t('Industries as dependent', 'Branchen als abhängig')}</dt>
              <dd className="mt-1 font-semibold tabular-nums">{w.q_perm != null && w.q_perm < 0.05 ? t('passes', 'bestanden') : t('not passed', 'nicht bestanden')}</dd>
              <dd className="text-xs text-muted-foreground">{t(`random signs per industry group, ${w.clusters ?? '–'} groups · FDR ${fdr(w.q_perm, t)}`, `zufällige Vorzeichen je Branchengruppe, ${w.clusters ?? '–'} Gruppen · FDR ${fdr(w.q_perm, t)}`)}</dd>
            </div>
            <div className="bg-background p-3">
              <dt className="text-xs text-muted-foreground">{t('Stability', 'Stabilität')}</dt>
              <dd className="mt-1 font-semibold tabular-nums">{Math.round(100 * w.stability)} %</dd>
              <dd className="text-xs text-muted-foreground">{t('of 200 resamples of industry groups in which it stays a trend', 'von 200 Stichproben aus Branchengruppen, in denen es ein Trend bleibt')}</dd>
            </div>
            <div className="bg-background p-3">
              <dt className="text-xs text-muted-foreground">{t('Other windows', 'Andere Zeiträume')}</dt>
              <dd className="mt-1 font-semibold tabular-nums">{w.windows_agree ?? 0} / {w.windows_tested ?? 0}</dd>
              <dd className="text-xs text-muted-foreground">{t('of the windows of 2, 3 and 4 years with enough companies in which it is a trend too', 'der Zeiträume von 2, 3 und 4 Jahren mit genug Unternehmen, in denen es ebenfalls ein Trend ist')}</dd>
            </div>
          </dl>
        </section>
      )}
      {last && (
        <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border bg-border sm:grid-cols-3">
          <div className="bg-background p-3"><dt className="text-xs text-muted-foreground">{t('Named by', 'Genannt von')}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{frac(w ? w.panel_now / w.panel : last.base ? last.companies / last.base : null, 0)}</dd><dd className="text-xs text-muted-foreground tabular-nums">{w ? t(`${w.panel_now} of the same ${w.panel} companies`, `${w.panel_now} derselben ${w.panel} Unternehmen`) : t(`${last.companies} of ${last.base} companies`, `${last.companies} von ${last.base} Unternehmen`)}</dd></div>
          <div className="bg-background p-3"><dt className="text-xs text-muted-foreground">{w ? t(`Since FY${w.base_year}`, `Seit FY${w.base_year}`) : t('Change', 'Veränderung')}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{pts(change)}</dd><dd className="text-xs text-muted-foreground tabular-nums">{w ? t(`${w.panel_before} → ${w.panel_now}: ${w.gained} took it up, ${w.lost} dropped it`, `${w.panel_before} → ${w.panel_now}: ${w.gained} aufgegriffen, ${w.lost} fallen gelassen`) : t('no comparable earlier year', 'kein vergleichbares Vorjahr')}</dd></div>
          <div className="col-span-2 bg-background p-3 sm:col-span-1"><dt className="text-xs text-muted-foreground">{t('In the risk section', 'Im Risikobericht')}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{frac(last.risk_share, 0)}</dd><dd className="text-xs text-muted-foreground">{t('of the passages', 'der Textstellen')}</dd></div>
        </dl>
      )}
      {d.series.filter((s) => s.panel).length > 1 && (
        <BarChart title={t('Share of companies naming it', 'Anteil der Unternehmen, die es nennen')} unit={t('% · same companies as the year before', '% · dieselben Unternehmen wie im Vorjahr')} format={(v) => frac(v / 100, 0)}
          highlight={bars.findIndex((b) => b.year === d.year)} data={bars} />
      )}
      {w && w.co.length > 0 && (
        <section>
          <h3 className="text-sm font-semibold">{t('Taken up with it', 'Zusammen damit aufgegriffen')} <span className="font-normal text-muted-foreground">· {t('by largely the same companies, likely one common cause', 'von weitgehend denselben Unternehmen, wahrscheinlich eine gemeinsame Ursache')}</span></h3>
          <ul className="mt-2 flex flex-wrap gap-1.5">
            {w.co.map((c) => <li key={c.id}><Link to="/trends/$id" params={{ id: String(c.id) }} search={{ scope: d.scope === 'all' ? undefined : d.scope }} className="inline-block rounded-full border px-2.5 py-0.5 text-xs hover:bg-muted">{c.label}</Link></li>)}
          </ul>
        </section>
      )}
      <TrendSignals id={d.id} />
      {d.sectors.length > 0 && (
        <section>
          <h3 className="text-sm font-semibold">{t('Where it is named', 'Wo es genannt wird')}</h3>
          <ul className="mt-2 divide-y text-sm">
            {d.sectors.map((s) => {
              const share = s.base ? s.companies / s.base : 0
              const ch = s.panel ? ((s.gained ?? 0) - (s.lost ?? 0)) / s.panel : null
              return (
                <li key={s.scope} className="grid grid-cols-[minmax(0,1fr)_6rem_4.5rem] items-center gap-3 py-1.5">
                  <Link to="/trends/$id" params={{ id: String(d.id) }} search={{ scope: s.scope }} className="truncate hover:underline">{s.name}</Link>
                  <span className="flex items-center gap-2 tabular-nums"><span className="h-1.5 rounded-full bg-chart-1" style={{ width: `${Math.max(2, share * 48)}px` }} />{frac(share, 0)}</span>
                  <span className="text-right font-mono text-xs tabular-nums text-muted-foreground">{s.panel ? pts(ch) : '—'}</span>
                </li>
              )
            })}
          </ul>
        </section>
      )}
      <section>
        <h3 className="text-sm font-semibold">{t('Passages', 'Textstellen')} <span className="font-normal text-muted-foreground">· {t(`${d.mentions_total} company reports, newly naming first`, `${d.mentions_total} Unternehmensberichte, Neunennungen zuerst`)}</span></h3>
        <ul className="mt-2 space-y-2">{shown.map((m) => <Passage key={`${m.company_id}-${m.year}`} m={m} />)}</ul>
        {d.mentions_total > shown.length && (
          <button type="button" onClick={() => setLimit((l) => l + 40)} disabled={q.isFetching}
            className="mt-3 h-9 rounded-md border px-3 text-sm hover:bg-muted disabled:opacity-60">
            {q.isFetching ? t('Loading…', 'Wird geladen…') : t(`Show ${Math.min(40, d.mentions_total - shown.length)} more`, `${Math.min(40, d.mentions_total - shown.length)} weitere anzeigen`)}
          </button>
        )}
      </section>
      <p className="text-xs text-muted-foreground">{d.method}{d.named_note ? ` ${d.named_note}` : ''}</p>
    </article>
  )
}
