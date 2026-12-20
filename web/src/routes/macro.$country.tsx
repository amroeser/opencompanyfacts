import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Download, Globe2 } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { MultiLineChart, Sparkline } from '#/components/of/multi-line-chart'
import { Page } from '#/components/of/shell'
import { fmtPeriod, fmtValue, type CountryIndicator, type MacroData, type MacroRef, MacroApiError, qmc, seriesCsvUrl } from '#/lib/macro-api'
import { tr, useT, type T, numLocale } from '#/lib/i18n'

type Years = 5 | 10 | 25 | 0
interface Search { years?: Years }

export const Route = createFileRoute('/macro/$country')({
  validateSearch: (s: Record<string, unknown>): Search => ([5, 10, 25, 0].includes(Number(s.years)) && s.years !== undefined ? { years: Number(s.years) as Years } : {}),
  head: ({ params }) => ({ meta: [{ title: tr(`Macro ${params.country.toUpperCase()} · Open Company Facts`, `Makro ${params.country.toUpperCase()} · Open Company Facts`) }] }),
  component: CountryMacro,
})

const TILES = ['gdp_growth_q', 'gdp_growth_y', 'cpi_yoy', 'core_cpi_yoy', 'unemployment', 'policy_rate', 'yield_10y', 'gov_debt', 'gov_balance', 'current_account']
const CATEGORY_ORDER = ['Growth', 'Prices', 'Labour', 'Rates', 'Public finances', 'External', 'Money', 'FX']

/** Direct-label text from the indicator label: the qualifier after the last comma ("2 years"), else its last two words. */
function shortLabel(label: string): string {
  const t = label.includes(', ') ? (label.split(', ').at(-1) ?? label) : label.split(' ').slice(-2).join(' ')
  return t.charAt(0).toUpperCase() + t.slice(1)
}

function changeText(it: CountryIndicator, t: T): string | null {
  const h = it.headline
  if (it.change === null || !h.previous_period) return null
  const sign = it.change > 0 ? '+' : it.change < 0 ? '−' : '±'
  const v = Math.abs(it.change).toLocaleString(numLocale(), { maximumFractionDigits: 2 })
  return `${sign}${v} ${it.change_kind === 'pp' ? t('pp', 'Pp.') : '%'} ${t('vs', 'ggü.')} ${fmtPeriod(h.previous_period, h.frequency)}`
}

function CountryMacro() {
  const t = useT()
  const { country } = Route.useParams()
  const code = country.toUpperCase()
  const { years = 25 } = Route.useSearch()
  const navigate = Route.useNavigate()
  const start = years ? `${new Date().getFullYear() - years}-01-01` : '1990-01-01'
  const q = useQuery(qmc.country(code, start))
  const name = q.data?.country.name ?? code
  const crumbs = [{ label: t('Home', 'Startseite'), to: '/' }, { label: t('Macro', 'Makro'), to: '/macro' }, { label: name }]

  if (q.isError) {
    const notFound = q.error instanceof MacroApiError && q.error.status === 404
    return (
      <Page crumbs={crumbs}>
        {/* held at a screen's height: the loading state is (a valid country is much longer than a screen), so the
            footer does not fly up when the answer is "no such country" */}
        <div className="min-h-svh"><EmptyState icon={<Globe2 className="size-5" aria-hidden="true" />} title={notFound ? t(`No macro data for “${code}”`, `Keine Makrodaten für „${code}“`) : t('The country page could not be loaded', 'Die Länderseite konnte nicht geladen werden')}
          body={notFound ? t('Pick a country from the macro overview.', 'Bitte ein Land aus der Makroübersicht wählen.') : t('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')}
          action={<Link to="/macro" className="text-link hover:underline">{t('Macro overview', 'Makroübersicht')}</Link>} /></div>
      </Page>
    )
  }

  const items = q.data?.indicators ?? []
  const byCode = new Map(items.map((i) => [i.indicator.code, i]))
  const tiles = TILES.map((c) => byCode.get(c)).filter((x): x is CountryIndicator => !!x)
  const cats = CATEGORY_ORDER.map((cat) => [cat, items.filter((i) => i.indicator.category === cat)] as const).filter(([, l]) => l.length > 0)
  // slot = position of the code in this list, so a country without a 2-year yield keeps the 10-year line's colour
  const rates = ['policy_rate', 'yield_2y', 'yield_10y'].flatMap((c, slot) => { const it = byCode.get(c); return it ? [{ it, slot }] : [] })
  const others = q.data?.other_series ?? []
  const isEaMember = q.data?.country.groups.includes('EA')

  return (
    <Page crumbs={crumbs}>
      {/* the range toggle sits under the title below lg and beside it from lg, whatever the subtitle's length */}
      <header className="flex flex-wrap items-end justify-between gap-4 lg:flex-nowrap">
        <div className="w-full min-w-0 lg:w-auto lg:flex-1">
          <p className="caps">{t('Macro', 'Makro')} · {q.data?.country.region ?? '…'}</p>
          <h1 className="mt-1 font-display text-headline font-semibold">{name}</h1>
          {q.isPending && <Skeleton className="mt-2 h-6 w-full max-w-[60ch]" />}
          {q.data && (
            <p className="mt-2 max-w-[70ch] text-muted-foreground">
              {t(`${q.data.indicators.length} indicators from ${q.data.sources.length} official publishers`, `${q.data.indicators.length} Indikatoren von ${q.data.sources.length} amtlichen Herausgebern`)}{q.data.country.groups.filter((g) => g !== 'aggregate').length ? ` · ${q.data.country.groups.filter((g) => g !== 'aggregate').join(', ')}` : ''}.
              {isEaMember ? t(' Policy rate and M3 are the euro area’s.', ' Leitzins und M3 beziehen sich auf den Euroraum.') : ''}
            </p>
          )}
        </div>
        <fieldset className="shrink-0">
          <legend className="sr-only">{t('Time range', 'Zeitraum')}</legend>
          <div className="inline-flex rounded-md border bg-muted p-0.5">
            {([5, 10, 25, 0] as Years[]).map((y) => (
              <label key={y} className="cursor-pointer">
                <input type="radio" className="peer sr-only" name="years" checked={years === y} onChange={() => navigate({ search: y === 25 ? {} : { years: y }, replace: true, resetScroll: false })} />
                <span className="inline-flex h-8 items-center rounded-sm px-3 text-sm text-muted-foreground peer-checked:bg-background peer-checked:font-medium peer-checked:text-foreground peer-checked:shadow-sm hover:text-foreground transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-ring">{y ? t(`${y} years`, `${y} Jahre`) : t('All', 'Alle')}</span>
              </label>
            ))}
          </div>
        </fieldset>
      </header>

      {q.isPending ? (
        // the key-figure grid at its real size (ten tiles, five a row at lg) and the first chart under it
        <div role="status" aria-label={t('Loading country data', 'Länderdaten werden geladen')}>
          <div className="mt-6 grid gap-px sm:grid-cols-2 lg:grid-cols-5">{TILES.map((c) => <Skeleton key={c} className="h-[9.25rem] rounded-none lg:h-[10.25rem]" />)}</div>
          <Skeleton className="mt-10 h-7 w-80 max-w-full" />
          <Skeleton className="mt-3 h-[22rem]" />
        </div>
      ) : (
        <>
          {tiles.length > 0 && (
            <section aria-labelledby="mc-key" className="mt-6">
              <h2 id="mc-key" className="sr-only">{t('Key figures', 'Kennzahlen')}</h2>
              <ul className="grid gap-px overflow-hidden rounded-lg border bg-border sm:grid-cols-2 lg:grid-cols-5">
                {tiles.map((it) => {
                  const h = it.headline
                  return (
                    <li key={it.indicator.code} className="relative min-w-0 bg-card p-4">
                      <a href={`#ind-${it.indicator.code}`} title={it.indicator.label} className="caps line-clamp-2 after:absolute after:inset-0 hover:text-link">{it.indicator.label}</a>
                      <p className="mt-2 font-mono text-xl">{fmtValue(h.latest_value, h.unit)}</p>
                      <p className="mt-0.5 text-xs text-muted-foreground">{fmtPeriod(h.latest_period, h.frequency)} · {h.source_key.toUpperCase()}{it.inherited_from ? t(' · euro area', ' · Euroraum') : ''}</p>
                      {changeText(it, t) && <p className="text-xs text-muted-foreground">{changeText(it, t)}</p>}
                      <Sparkline points={h.observations.filter(([p]) => !h.projection_from || p < h.projection_from)} className="mt-2 h-6 w-full" />
                    </li>
                  )
                })}
              </ul>
            </section>
          )}

          {rates.length >= 2 && (
            <section aria-labelledby="mc-curve" className="mt-10">
              <h2 id="mc-curve" className="text-lg font-semibold">{t('Policy rate and government bond yields', 'Leitzins und Renditen von Staatsanleihen')}</h2>
              <Card className="mt-3 p-5 shadow-none">
                <MultiLineChart
                  title={t(`${name}: policy rate and yields (%)`, `${name}: Leitzins und Renditen (%)`)}
                  unit="%"
                  series={rates.map(({ it: r, slot }) => ({ key: r.headline.id, slot, label: `${r.indicator.label} (${r.headline.source_key.toUpperCase()})`, short: shortLabel(r.indicator.label), points: r.headline.observations }))}
                  formatValue={(v) => fmtValue(v, '%')}
                  footer={<span>{rates.map(({ it: r }, i) => <span key={r.headline.id}>{i > 0 && ' · '}<a href={r.headline.source_url} target="_blank" rel="noopener noreferrer" className="text-link underline">{r.headline.source}</a></span>)}. {t('Same scale for all lines; the 10-year minus 2-year spread shows the slope of the curve.', 'Gleiche Skala für alle Linien; der Abstand zwischen 10- und 2-jähriger Rendite zeigt die Steigung der Zinsstrukturkurve.')}</span>}
                />
              </Card>
            </section>
          )}

          {cats.map(([cat, list]) => (
            <section key={cat} aria-labelledby={`cat-${cat}`} className="mt-10">
              <h2 id={`cat-${cat}`} className="text-lg font-semibold">{list[0]?.indicator.category_label ?? cat}</h2>
              <div className="mt-3 grid gap-4 lg:grid-cols-2 [&>*]:min-w-0">
                {list.map((it) => <IndicatorCard key={it.indicator.code} it={it} code={code} start={start} />)}
              </div>
            </section>
          ))}

          {others.length > 0 && (
            <section aria-labelledby="mc-other" className="mt-10">
              <h2 id="mc-other" className="text-lg font-semibold">{code === 'WLD' ? t('Commodities and other series', 'Rohstoffe und weitere Reihen') : t('Other series', 'Weitere Reihen')}</h2>
              <div className="mt-3 grid gap-4 md:grid-cols-2 xl:grid-cols-3 [&>*]:min-w-0">
                {others.map((s) => <SeriesCard key={s.id} s={s} start={start} />)}
              </div>
            </section>
          )}

          {q.data && (
            <section aria-labelledby="mc-src" className="mt-12">
              <h2 id="mc-src" className="text-lg font-semibold">{t('Sources and licences', 'Quellen und Lizenzen')}</h2>
              <ul className="mt-2 space-y-1 text-sm text-muted-foreground">
                {q.data.sources.map((s) => <li key={s.source}><span className="text-foreground">{s.source}</span>: {s.licence} ({t(`${s.series} series`, `${s.series} Reihen`)})</li>)}
              </ul>
              <p className="mt-2 text-sm text-muted-foreground">{t('Headline series follow a fixed source order per indicator; other publishers’ versions are listed under each chart. Method:', 'Die Hauptreihen folgen je Indikator einer festen Quellenreihenfolge; Fassungen anderer Herausgeber stehen unter jedem Diagramm. Methode:')} <code></code>.</p>
            </section>
          )}
        </>
      )}
    </Page>
  )
}

/** One indicator: headline series with a source switch to the alternatives, CSV download and a compare link. */
function IndicatorCard({ it, code, start }: { it: CountryIndicator; code: string; start: string }) {
  const t = useT()
  const [pick, setPick] = useState(it.headline.id)
  const alt = useQuery({ ...qmc.series(pick, start), enabled: pick !== it.headline.id })
  const s: MacroData | undefined = pick === it.headline.id ? it.headline : alt.data
  const options: MacroRef[] = [it.headline, ...it.alternatives]
  const sel = `src-${it.indicator.code}`
  const compareWith = code === 'EA' ? 'EA,US' : code === 'US' ? 'US,EA' : `${code},EA,US`
  return (
    <Card id={`ind-${it.indicator.code}`} className="scroll-mt-24 gap-3 p-5 shadow-none">
      {options.length > 1 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Label htmlFor={sel} className="text-muted-foreground">{t('Source', 'Quelle')}</Label>
          <select id={sel} className="h-8 min-w-0 max-w-full rounded-md border border-input bg-background px-2 text-sm" value={pick} onChange={(e) => setPick(e.target.value)}>
            {options.map((o, i) => <option key={o.id} value={o.id}>{o.source_key.toUpperCase()} · {o.frequency}{i === 0 ? t(' (headline)', ' (Hauptreihe)') : ''} · {t('to', 'bis')} {fmtPeriod(o.latest_period, o.frequency)}</option>)}
          </select>
        </div>
      )}
      {!s ? <Skeleton className="h-64 w-full" /> : (
        <MultiLineChart
          title={`${s.label} (${s.unit})`}
          unit={s.unit}
          series={[{ key: s.id, slot: 0, label: s.label, points: s.observations, projectionFrom: s.projection_from }]}
          formatValue={(v) => fmtValue(v, s.unit)}
          formatDate={(p) => fmtPeriod(p, s.frequency)}
          footer={
            <span>
              {t('Source:', 'Quelle:')} <a href={s.source_url} target="_blank" rel="noopener noreferrer" className="text-link underline">{s.source}</a> · {s.licence}
              {it.inherited_from && t(' · euro area series', ' · Reihe des Euroraums')}
              {s.is_derived && t(' · derived here', ' · hier abgeleitet')}
            </span>
          }
        />
      )}
      {s?.notes && <p className="text-xs text-muted-foreground">{s.notes}</p>}
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {s && <a href={seriesCsvUrl(s.id, start)} download className="inline-flex min-h-6 items-center gap-1.5 text-link hover:underline"><Download className="size-4" aria-hidden="true" />CSV</a>}
        <Link to="/macro" search={{ indicator: it.indicator.code, countries: compareWith }} className="inline-flex min-h-6 items-center text-link hover:underline">{t('Compare with other countries', 'Mit anderen Ländern vergleichen')}</Link>
      </div>
    </Card>
  )
}

function SeriesCard({ s, start }: { s: MacroRef; start: string }) {
  const t = useT()
  const q = useQuery(qmc.series(s.id, start))
  return (
    <Card className="gap-3 p-4 shadow-none">
      {!q.data ? <Skeleton className="h-48 w-full" /> : (
        <MultiLineChart title={s.label} unit={s.unit} height={200}
          series={[{ key: s.id, slot: 0, label: s.label, points: q.data.observations }]}
          formatValue={(v) => fmtValue(v, s.unit)} formatDate={(p) => fmtPeriod(p, s.frequency)}
          footer={<span>{t('Source:', 'Quelle:')} <a href={s.source_url} target="_blank" rel="noopener noreferrer" className="text-link underline">{s.source}</a> · {s.licence}</span>} />
      )}
      <a href={seriesCsvUrl(s.id, start)} download className="inline-flex min-h-6 items-center gap-1.5 text-sm text-link hover:underline"><Download className="size-4" aria-hidden="true" />CSV</a>
    </Card>
  )
}
