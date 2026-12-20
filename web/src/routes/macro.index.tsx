import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Download, Globe2, X } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Card } from '#/components/ui/card'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { type ChartSeries, MultiLineChart, PaletteStyle, seriesColor } from '#/components/of/multi-line-chart'
import { PredictionMarketsSection } from '#/components/of/market-mood'
import { Page } from '#/components/of/shell'
import { API_URL } from '#/lib/api'
import { tr, useT, apiFetch } from '#/lib/i18n'
import { compareUrl, fmtPeriod, fmtValue, type MacroCountry, type MacroData, type MacroIndicator, type MacroRef, qmc } from '#/lib/macro-api'

/* URL state. `countries` keeps empty slots ("_") so a removed country never repaints the others (colour follows the country). */
type Years = 5 | 10 | 25 | 0
interface Search { indicator?: string; countries?: string; years?: Years; source?: string }
const DEFAULT_COUNTRIES = 'EA,US,GB,JP,CN'
const MAX = 8

export const Route = createFileRoute('/macro/')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    indicator: typeof s.indicator === 'string' && /^[a-z0-9_]{2,40}$/.test(s.indicator) ? s.indicator : undefined,
    countries: typeof s.countries === 'string' && /^([A-Z]{2,3}|_)(,([A-Z]{2,3}|_)){0,7}$/.test(s.countries) ? s.countries : undefined,
    years: [5, 10, 25, 0].includes(Number(s.years)) && s.years !== undefined ? (Number(s.years) as Years) : undefined,
    source: typeof s.source === 'string' && /^[a-z]{2,6}$/.test(s.source) ? s.source : undefined,
  }),
  head: () => ({ meta: [{ title: tr('Macro · Open Company Facts', 'Makro · Open Company Facts') }, { name: 'description', content: tr('Official macroeconomic statistics by country, with comparisons, sources and licences.', 'Amtliche Makrostatistiken nach Ländern, mit Vergleichen, Quellen und Lizenzen.') }] }),
  component: MacroOverview,
})

const startFor = (years: Years) => (years ? `${new Date().getFullYear() - years}-01-01` : undefined)

function MacroOverview() {
  const t = useT()
  const search = Route.useSearch()
  const navigate = Route.useNavigate()
  const set = (patch: Partial<Search>) => navigate({ search: (s: Search) => ({ ...s, ...patch }), replace: true, resetScroll: false })
  const countries = useQuery(qmc.countries())
  const indicators = useQuery(qmc.indicators())
  const sources = useQuery(qmc.sources())

  return (
    <Page>
      <header>
        <p className="caps">{t('Official statistics', 'Amtliche Statistik')}</p>
        <h1 className="mt-1 font-display text-headline font-semibold">{t('Macro', 'Makro')}</h1>
        <p className="mt-2 max-w-[70ch] text-muted-foreground">
          {t(`Growth, prices, labour markets, interest rates, public finances and external balances for ${countries.data ? countries.data.length - 1 : 'about 45'} economies and the world, from central banks, statistical offices and international organisations. Every series names its publisher and licence.`,
            `Wachstum, Preise, Arbeitsmärkte, Zinsen, öffentliche Finanzen und Außenwirtschaft für ${countries.data ? countries.data.length - 1 : 'rund 45'} Volkswirtschaften und die Welt, von Zentralbanken, statistischen Ämtern und internationalen Organisationen. Jede Reihe nennt Herausgeber und Lizenz.`)}
        </p>
      </header>

      <CompareSection search={search} set={set} countries={countries.data ?? []} indicators={indicators.data ?? []} />

      <CountryTable countries={countries.data} isError={countries.isError} />

      <CommoditiesSection years={search.years ?? 10} />

      {/* market prices on Polymarket and Kalshi for rates, inflation, growth, tariffs and elections (hidden without data) */}
      <PredictionMarketsSection />

      <section aria-labelledby="mc-sources" className="mt-12">
        <h2 id="mc-sources" className="text-lg font-semibold">{t('Sources and licences', 'Quellen und Lizenzen')}</h2>
        <p className="mt-1 max-w-[75ch] text-sm text-muted-foreground">
          {t('Data are fetched once a day from official open interfaces and stored with their source. Where several publishers cover the same indicator, the country page shows one headline series and lists the others. IMF values after the latest actual year are projections and are drawn dashed. FRED is not used.',
            'Die Daten werden einmal täglich über amtliche offene Schnittstellen abgerufen und mit ihrer Quelle gespeichert. Decken mehrere Herausgeber denselben Indikator ab, zeigt die Länderseite eine Leitreihe und listet die übrigen. IWF-Werte nach dem letzten Ist-Jahr sind Prognosen und gestrichelt gezeichnet. FRED wird nicht genutzt.')}
        </p>
        {sources.data && (
          <div className="mt-4 overflow-x-auto rounded-lg border" role="region" aria-label={t('Sources, scrolls sideways', 'Quellen, seitlich scrollbar')} tabIndex={0}>
            <table className="w-full min-w-[640px] text-sm">
              <caption className="sr-only">{t('Publishers, licences and number of series', 'Herausgeber, Lizenzen und Zahl der Reihen')}</caption>
              <thead className="bg-muted"><tr>
                <th scope="col" className="caps px-4 py-2 text-left font-medium">{t('Publisher', 'Herausgeber')}</th>
                <th scope="col" className="caps px-4 py-2 text-left font-medium">{t('Licence or terms', 'Lizenz oder Bedingungen')}</th>
                <th scope="col" className="caps px-4 py-2 text-right font-medium">{t('Series', 'Reihen')}</th>
              </tr></thead>
              <tbody className="divide-y">
                {sources.data.map((s) => (
                  <tr key={s.key}>
                    <td className="px-4 py-2"><a href={s.url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-6 items-center text-link hover:underline">{s.name}</a></td>
                    <td className="px-4 py-2 text-muted-foreground">{s.licence}</td>
                    <td className="px-4 py-2 text-right font-mono">{s.series}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </Page>
  )
}

/* ---------------------------------------------------------------- comparison */
function CompareSection({ search, set, countries, indicators }: {
  search: Search; set: (p: Partial<Search>) => void; countries: MacroCountry[]; indicators: MacroIndicator[]
}) {
  const t = useT()
  const indicator = search.indicator ?? 'cpi_yoy'
  const slots = (search.countries ?? DEFAULT_COUNTRIES).split(',')
  const chosen = slots.filter((c) => c !== '_')
  const years = search.years ?? 10
  const start = startFor(years)
  const ind = indicators.find((i) => i.code === indicator)
  const params = { indicator, countries: chosen, start, source: search.source }
  const cmp = useQuery({ ...qmc.compare(params), placeholderData: keepPreviousData })
  const byCode = new Map(countries.map((c) => [c.code, c]))

  const writeSlots = (next: string[]) => {
    while (next.length && next[next.length - 1] === '_') next.pop()
    set({ countries: next.join(',') || '_' })
  }
  const remove = (code: string) => writeSlots(slots.map((c) => (c === code ? '_' : c)))
  const add = (code: string) => {
    if (!code || chosen.includes(code) || chosen.length >= MAX) return
    const i = slots.indexOf('_')
    writeSlots(i >= 0 ? slots.map((c, j) => (j === i ? code : c)) : [...slots, code])
  }

  const unit = cmp.data?.series[0]?.unit ?? ind?.unit ?? ''
  const freq = cmp.data?.series[0]?.frequency ?? 'annual'
  const series: ChartSeries[] = (cmp.data?.series ?? []).map((s: MacroData) => ({
    key: s.id, slot: slots.indexOf(s.country ?? ''), label: `${byCode.get(s.country ?? '')?.name ?? s.country} (${s.source_key.toUpperCase()}, ${s.frequency})`,
    short: byCode.get(s.country ?? '')?.name ?? s.country ?? s.id, points: s.observations, projectionFrom: s.projection_from,
  }))
  const byCategory: Record<string, MacroIndicator[]> = {}
  for (const i of indicators) {
    if (i.code === 'commodity') continue
    byCategory[i.category] = [...(byCategory[i.category] ?? []), i]
  }
  const sourceKeys = [...new Set(indicators.find((i) => i.code === indicator)?.source_priority ?? [])]

  return (
    <section aria-labelledby="mc-compare" className="mt-8">
      <h2 id="mc-compare" className="text-lg font-semibold">{t('Compare countries', 'Länder vergleichen')}</h2>
      <Card className="mc-pal mt-3 gap-0 p-4 shadow-none sm:p-5">
        <PaletteStyle />
        <form className="grid gap-4 md:grid-cols-[2fr_1fr_1fr] [&>*]:min-w-0" onSubmit={(e) => e.preventDefault()}>
          <div className="space-y-1">
            <Label htmlFor="mc-ind">{t('Indicator', 'Indikator')}</Label>
            <select id="mc-ind" className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm" value={indicator} onChange={(e) => set({ indicator: e.target.value, source: undefined })}>
              {Object.entries(byCategory).map(([cat, list]) => (
                <optgroup key={cat} label={list[0]?.category_label ?? cat}>
                  {list.map((i) => <option key={i.code} value={i.code}>{i.label} ({i.countries.length})</option>)}
                </optgroup>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <Label htmlFor="mc-src">{t('Source', 'Quelle')}</Label>
            <select id="mc-src" className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm" value={search.source ?? ''} onChange={(e) => set({ source: e.target.value || undefined })}>
              <option value="">{t('Best available per country', 'Beste verfügbare je Land')}</option>
              {sourceKeys.map((k) => <option key={k} value={k}>{t('Only', 'Nur')} {k.toUpperCase()}</option>)}
            </select>
          </div>
          <fieldset className="space-y-1">
            <legend className="text-xs leading-4 font-medium text-muted-foreground">{t('Time range', 'Zeitraum')}</legend>
            <div className="inline-flex rounded-md border bg-muted p-0.5">
              {([5, 10, 25, 0] as Years[]).map((y) => (
                <label key={y} className="cursor-pointer">
                  <input type="radio" className="peer sr-only" name="mc-years" checked={years === y} onChange={() => set({ years: y === 10 ? undefined : y })} />
                  <span className="inline-flex h-8 items-center rounded-sm px-2.5 text-sm text-muted-foreground peer-checked:bg-background peer-checked:font-medium peer-checked:text-foreground peer-checked:shadow-sm hover:text-foreground transition-colors peer-focus-visible:outline-2 peer-focus-visible:outline-ring">{y ? `${y}${t('y', 'J')}` : t('All', 'Alle')}</span>
                </label>
              ))}
            </div>
          </fieldset>
          <div className="md:col-span-3">
            <p className="text-xs leading-4 font-medium text-muted-foreground" id="mc-chosen">{t(`Countries (${chosen.length} of ${MAX})`, `Länder (${chosen.length} von ${MAX})`)}</p>
            <ul className="mt-1 flex flex-wrap items-center gap-2 md:min-h-[4.5rem] xl:min-h-0" aria-labelledby="mc-chosen">
              {chosen.map((c) => (
                <li key={c}>
                  <span className="inline-flex h-8 items-center gap-1 rounded-full border pl-3 pr-1 text-sm">
                    <span aria-hidden="true" className="mr-1 inline-block h-0.5 w-3" style={{ background: seriesColor(slots.indexOf(c)) }} />
                    {byCode.get(c)?.name ?? c}
                    <button type="button" className="inline-flex size-6 items-center justify-center rounded-full hover:bg-muted" aria-label={t(`Remove ${byCode.get(c)?.name ?? c}`, `${byCode.get(c)?.name ?? c} entfernen`)} onClick={() => remove(c)}>
                      <X className="size-3.5" aria-hidden="true" />
                    </button>
                  </span>
                </li>
              ))}
              <li>
                <label htmlFor="mc-add" className="sr-only">{t('Add a country', 'Land hinzufügen')}</label>
                <select id="mc-add" className="h-8 rounded-md border border-input bg-background px-2 text-sm disabled:opacity-60" value="" disabled={chosen.length >= MAX}
                  onChange={(e) => add(e.target.value)}>
                  <option value="">{chosen.length >= MAX ? t(`At most ${MAX} countries`, `Höchstens ${MAX} Länder`) : t('Add a country…', 'Land hinzufügen…')}</option>
                  {countries.filter((c) => !chosen.includes(c.code) && (!ind || ind.countries.includes(c.code))).map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
                </select>
              </li>
            </ul>
          </div>
        </form>

        <div className={`mt-5 min-h-[300px] transition-opacity ${cmp.isPlaceholderData ? 'opacity-60' : ''}`} aria-busy={cmp.isFetching}>
          {cmp.isPending && chosen.length ? <Skeleton className="h-[300px] w-full" /> : cmp.isError ? (
            <EmptyState icon={<Globe2 className="size-5" aria-hidden="true" />} title={t('The comparison could not be loaded', 'Der Vergleich konnte nicht geladen werden')} body={t('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')} />
          ) : series.length === 0 ? (
            <EmptyState icon={<Globe2 className="size-5" aria-hidden="true" />} title={t('Nothing to compare yet', 'Noch nichts zu vergleichen')} body={t('Add a country that has data for this indicator.', 'Ein Land hinzufügen, das Daten für diesen Indikator hat.')} />
          ) : (
            <MultiLineChart
              title={`${ind?.label ?? indicator} (${unit})`}
              unit={unit}
              series={series}
              formatValue={(v) => fmtValue(v, unit)}
              formatDate={(p) => fmtPeriod(p, freq)}
              footer={
                <span>
                  {cmp.data?.series.map((s, i) => (
                    <span key={s.id}>{i > 0 && ' · '}{byCode.get(s.country ?? '')?.name ?? s.country}: <a href={s.source_url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-6 items-center text-link underline">{s.source}</a> ({s.licence})</span>
                  ))}
                </span>
              }
            />
          )}
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
          {cmp.data && cmp.data.missing.length > 0 && (
            <p className="text-muted-foreground" role="note">{t(`No ${search.source ? `${search.source.toUpperCase()} ` : ''}data for`, `Keine ${search.source ? `${search.source.toUpperCase()}-` : ''}Daten für`)} {cmp.data.missing.map((c) => byCode.get(c)?.name ?? c).join(', ')}.</p>
          )}
          {chosen.length > 0 && (
            <a href={`${API_URL}${compareUrl(params, 'csv')}`} download className="inline-flex min-h-6 items-center gap-1.5 text-link hover:underline">
              <Download className="size-4" aria-hidden="true" />{t('Download CSV (with source and licence per row)', 'CSV herunterladen (mit Quelle und Lizenz je Zeile)')}
            </a>
          )}
          {ind && <p className="text-muted-foreground">{ind.description}</p>}
        </div>
      </Card>
    </section>
  )
}

/* ---------------------------------------------------------------- country table */
const COLS: { code: string; label: string; de: string }[] = [
  { code: 'gdp_growth_y', label: 'GDP growth', de: 'BIP-Wachstum' },
  { code: 'cpi_yoy', label: 'Inflation', de: 'Inflation' },
  { code: 'unemployment', label: 'Unemployment', de: 'Arbeitslosigkeit' },
  { code: 'policy_rate', label: 'Policy rate', de: 'Leitzins' },
]

const DAY = 86_400_000
const ms = (p: string) => { const [y, m, d] = p.split('-').map(Number); return Date.UTC(y, (m || 1) - 1, d || 1) }

/** Age of a headline value, derived from the series itself: the period length is the gap to the previous observation.
 *  A period that has not ended yet cannot hold an actual value (projection); one that ended over a year ago is stale.
 *  A daily series (a policy rate, a yield) is a reading on its date, not a period: it is never a projection by itself. */
function valueAge(h: MacroRef, now: number | null): 'projection' | 'stale' | null {
  if (now === null || !h.latest_period) return null
  if (h.projection_from && h.latest_period >= h.projection_from) return 'projection'
  const start = ms(h.latest_period)
  const step = h.frequency === 'daily' || !h.previous_period ? 0 : start - ms(h.previous_period)
  const end = start + step
  if (end > now) return 'projection'
  if (now - end > 365 * DAY) return 'stale'
  return null
}

function CountryTable({ countries, isError }: { countries?: MacroCountry[]; isError: boolean }) {
  // the clock is read after hydration so server and client render the same markup
  const t = useT()
  const [now, setNow] = useState<number | null>(null)
  useEffect(() => setNow(Date.now()), [])
  const regions: Record<string, MacroCountry[]> = {}
  for (const c of countries ?? []) regions[c.region] = [...(regions[c.region] ?? []), c]
  return (
    <section aria-labelledby="mc-countries" className="mt-12">
      <h2 id="mc-countries" className="text-lg font-semibold">{t('Countries', 'Länder')}</h2>
      <p className="mt-1 text-sm text-muted-foreground">{t('Latest values. Values older than a year are marked', 'Neueste Werte. Werte, die älter als ein Jahr sind, sind markiert als')} <span className="font-medium text-warning">{t('stale', 'veraltet')}</span>{t('; a forecast, or a value for a period that has not ended yet, is marked', '; eine Prognose oder ein Wert für einen noch nicht abgeschlossenen Zeitraum als')} <span className="italic">{t('proj.', 'Progn.')}</span> {t('Open a country for every indicator, its sources and downloads.', 'Ein Land öffnen für alle Indikatoren, ihre Quellen und Downloads.')}</p>
      {isError ? (
        <EmptyState icon={<Globe2 className="size-5" aria-hidden="true" />} title={t('The country list could not be loaded', 'Die Länderliste konnte nicht geladen werden')} body={t('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')} />
      ) : !countries ? (
        <div className="mt-4 space-y-2" role="status" aria-label={t('Loading countries', 'Länder werden geladen')}>{Array.from({ length: 6 }, (_, i) => `sk-${i}`).map((k) => <Skeleton key={k} className="h-9 w-full" />)}</div>
      ) : (
        <div className="mt-4 overflow-x-auto rounded-lg border" role="region" aria-label={t('Countries, scrolls sideways', 'Länder, seitlich scrollbar')} tabIndex={0}>
          <table className="w-full min-w-[760px] text-sm">
            <caption className="sr-only">{t('Countries with the latest GDP growth, inflation, unemployment and policy rate', 'Länder mit neuestem BIP-Wachstum, Inflation, Arbeitslosigkeit und Leitzins')}</caption>
            <thead className="bg-muted">
              <tr>
                <th scope="col" className="caps px-4 py-2 text-left font-medium">{t('Country', 'Land')}</th>
                {COLS.map((c) => <th key={c.code} scope="col" className="caps px-4 py-2 text-right font-medium">{t(c.label, c.de)}</th>)}
                <th scope="col" className="caps px-4 py-2 text-right font-medium">{t('Series', 'Reihen')}</th>
              </tr>
            </thead>
            {Object.entries(regions).map(([region, list]) => (
              <tbody key={region} className="divide-y border-t">
                <tr className="bg-muted/40"><th scope="rowgroup" colSpan={COLS.length + 2} className="px-4 py-1.5 text-left text-xs font-semibold uppercase tracking-wide text-muted-foreground">{region}</th></tr>
                {list.map((c) => (
                  <tr key={c.code} className="hover:bg-muted/50">
                    <th scope="row" className="px-4 py-2 text-left font-normal">
                      <Link to="/macro/$country" params={{ country: c.code }} className="font-medium hover:text-link">{c.name}</Link>
                      {c.groups.length > 0 && <span className="ml-2 text-xs text-subtle">{c.groups.filter((g) => g !== 'aggregate').join(' · ')}</span>}
                    </th>
                    {COLS.map((col) => {
                      const h = c.headline[col.code]
                      const age = h ? valueAge(h, now) : null
                      return (
                        <td key={col.code} className="px-4 py-2 text-right">
                          {h ? (
                            <>
                              <span className={age === 'projection' ? 'font-mono italic text-muted-foreground' : 'font-mono'}>{fmtValue(h.latest_value, h.unit)}</span>
                              <span className={`block text-xs ${age === 'stale' ? 'text-warning' : 'text-subtle'}`}>
                                {fmtPeriod(h.latest_period, h.frequency)} · {h.source_key.toUpperCase()}
                                {age === 'stale' && <span className="font-medium"> · {t('stale', 'veraltet')}</span>}
                                {age === 'projection' && <span className="italic"> · {t('proj.', 'Progn.')}</span>}
                              </span>
                            </>
                          ) : <span className="text-subtle">—</span>}
                        </td>
                      )
                    })}
                    <td className="px-4 py-2 text-right font-mono text-muted-foreground">{c.series}</td>
                  </tr>
                ))}
              </tbody>
            ))}
          </table>
        </div>
      )}
    </section>
  )
}

/* ---------------------------------------------------------------- commodities (World Bank Pink Sheet) */
const COMMODITIES = ['wbcmo.brent', 'wbcmo.ngas_eu', 'wbcmo.gold', 'wbcmo.copper', 'wbcmo.wheat', 'wbcmo.coffee']

function CommoditiesSection({ years }: { years: Years }) {
  const t = useT()
  const start = startFor(years)
  const q = useQuery({
    queryKey: ['macro-commodities', start ?? ''],
    queryFn: async () => Promise.all(COMMODITIES.map((id) => apiFetch(`${API_URL}/v1/macro/series/${id}${start ? `?start=${start}` : ''}`).then((r) => (r.ok ? (r.json() as Promise<MacroData>) : null)))),
    staleTime: 600_000,
    placeholderData: keepPreviousData,
  })
  const list = (q.data ?? []).filter((s): s is MacroData => !!s)
  return (
    <section aria-labelledby="mc-cmo" className="mt-12">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="mc-cmo" className="text-lg font-semibold">{t('Commodities', 'Rohstoffe')}</h2>
        <Link to="/macro/$country" params={{ country: 'WLD' }} className="inline-flex min-h-6 items-center text-sm text-link hover:underline">{t('All commodities and world aggregates', 'Alle Rohstoffe und Weltaggregate')}</Link>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">{t('Monthly averages in nominal US dollars from the World Bank Commodity Price Data (the Pink Sheet), CC BY 4.0.', 'Monatsdurchschnitte in nominalen US-Dollar aus den Commodity Price Data der Weltbank (Pink Sheet), CC BY 4.0.')}</p>
      {q.isPending ? <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3"><Skeleton className="h-56" /><Skeleton className="h-56" /><Skeleton className="h-56" /></div> : (
        <div className={`mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-3 [&>*]:min-w-0 transition-opacity ${q.isPlaceholderData ? 'opacity-60' : ''}`} aria-busy={q.isFetching}>
          {list.map((s) => (
            <Card key={s.id} className="p-4 shadow-none">
              {/* the commodity's name only: unit and averaging already show on the axis, and a one-line title keeps the
                  plots in a row on one baseline */}
              <MultiLineChart title={s.label.replace(/\s*\([^)]*\)\s*$/, '')} unit={s.unit} height={200} series={[{ key: s.id, label: s.label, slot: 0, points: s.observations }]}
                formatValue={(v) => fmtValue(v, s.unit)} formatDate={(p) => fmtPeriod(p, s.frequency)}
                footer={<a href={s.source_url} className="inline-flex min-h-6 items-center text-link underline" target="_blank" rel="noopener noreferrer">{t('World Bank Pink Sheet', 'Pink Sheet der Weltbank')}</a>} />
            </Card>
          ))}
        </div>
      )}
    </section>
  )
}
