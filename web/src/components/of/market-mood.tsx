/* Market mood: the OCF sentiment index with its components, CFTC positioning, prediction markets and crypto.
 * Numbers are always written out next to any colour or shape (WCAG 1.4.1). Backend: see #/lib/market-mood-api */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useId, useState } from 'react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { LineChart } from '#/components/of/line-chart'
import { numLocale, useT } from '#/lib/i18n'
import { compact } from '#/lib/indices-api'
import { type PredictionMarket, qMood, type Sentiment } from '#/lib/market-mood-api'

const fmt = (v: number | null | undefined, digits = 0) => (v == null ? '—' : v.toLocaleString(numLocale(), { maximumFractionDigits: digits }))
const pp = (v: number | null | undefined) => (v == null ? '—' : `${v > 0 ? '+' : ''}${(v * 100).toLocaleString(numLocale(), { maximumFractionDigits: 1 })} pp`)
const pct = (v: number | null | undefined, digits = 1) => (v == null ? '—' : `${(v * 100).toLocaleString(numLocale(), { maximumFractionDigits: digits })} %`)

/** Half-circle gauge 0-100 with the score written in the middle; the band in words below (never colour alone). */
export function SentimentGauge({ score, label }: { score: number | null; label: string | null }) {
  const t = useT()
  const r = 80, cx = 100, cy = 95
  const a = Math.PI * (1 - (score ?? 50) / 100)
  const nx = cx + (r - 14) * Math.cos(a), ny = cy - (r - 14) * Math.sin(a)
  const arc = (from: number, to: number) => {
    const a0 = Math.PI * (1 - from / 100), a1 = Math.PI * (1 - to / 100)
    return `M ${cx + r * Math.cos(a0)} ${cy - r * Math.sin(a0)} A ${r} ${r} 0 0 1 ${cx + r * Math.cos(a1)} ${cy - r * Math.sin(a1)}`
  }
  const bands: [number, number, string][] = [[0, 20, 'var(--chart-5)'], [20, 40, 'var(--chart-4)'], [40, 60, 'var(--muted-foreground)'], [60, 80, 'var(--chart-2)'], [80, 100, 'var(--chart-1)']]
  return (
    <figure className="w-full max-w-xs">
      <svg viewBox="0 0 200 110" role="img" aria-label={score == null ? t('No value yet', 'Noch kein Wert') : t(`Score ${fmt(score)} of 100: ${label}`, `Wert ${fmt(score)} von 100: ${label}`)}>
        {bands.map(([f, to, c]) => <path key={f} d={arc(f + 0.6, to - 0.6)} stroke={c} strokeWidth="14" fill="none" opacity="0.55" />)}
        {score != null && <line x1={cx} y1={cy} x2={nx} y2={ny} stroke="currentColor" strokeWidth="3" strokeLinecap="round" />}
        <circle cx={cx} cy={cy} r="5" fill="currentColor" />
        <text x="12" y="108" fontSize="9" fill="currentColor" opacity="0.7">0</text>
        <text x="180" y="108" fontSize="9" fill="currentColor" opacity="0.7">100</text>
      </svg>
      <figcaption className="text-center">
        <span className="font-mono text-3xl font-semibold tabular-nums">{fmt(score)}</span>
        <span className="block text-sm font-medium">{label ?? t('No value yet', 'Noch kein Wert')}</span>
      </figcaption>
    </figure>
  )
}

/** Sentiment index for one region: gauge, one-year history, components with raw value and percentile. */
export function SentimentPanel() {
  const t = useT()
  const id = useId()
  const [region, setRegion] = useState('US')
  const q = useQuery(qMood.sentiment(region))
  const from = new Date(Date.now() - 365 * 86400_000).toISOString().slice(0, 10)
  const h = useQuery(qMood.history(region, from))
  const d: Sentiment | undefined = q.data
  if (q.isPending) return <Skeleton className="mt-8 h-64 w-full" />
  if (!d || (!d.score && !d.regions.some((r) => r.available))) return null
  return (
    <section aria-labelledby={id} className="mt-10">
      <h2 id={id} className="text-lg font-semibold">{d.name}</h2>
      <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label={t('Region', 'Region')}>
        {d.regions.map((r) => (
          <button key={r.code} type="button" aria-pressed={r.code === region} disabled={!r.available} onClick={() => setRegion(r.code)}
            className="rounded-md border px-3 py-1 text-sm aria-pressed:bg-foreground aria-pressed:text-background disabled:opacity-50">{r.label}</button>
        ))}
      </div>
      <Card className="mt-3 grid gap-6 p-4 shadow-none md:grid-cols-[minmax(0,18rem)_1fr]">
        <div>
          <SentimentGauge score={d.score} label={d.label} />
          <p className="mt-2 text-center text-xs text-muted-foreground">
            {d.date ? t(`As of ${d.date}`, `Stand ${d.date}`) : ''}
            {d.score_1w_ago != null ? t(` · a week ago ${fmt(d.score_1w_ago)}`, ` · vor einer Woche ${fmt(d.score_1w_ago)}`) : ''}
            {d.score_1m_ago != null ? t(` · a month ago ${fmt(d.score_1m_ago)}`, ` · vor einem Monat ${fmt(d.score_1m_ago)}`) : ''}
          </p>
        </div>
        <div className="min-w-0">
          {h.data && h.data.items.length > 1 && (
            <LineChart title={t(`${d.name}, ${d.region_label}, last 12 months`, `${d.name}, ${d.region_label}, letzte 12 Monate`)} unit="" height={160}
              points={h.data.items.map((p) => [p.date, p.score] as [string, number])} />
          )}
          <table className="mt-4 w-full text-sm">
            <caption className="sr-only">{t('Components of the index', 'Komponenten des Index')}</caption>
            <thead><tr className="text-left text-xs text-muted-foreground"><th scope="col" className="py-1 font-medium">{t('Component', 'Komponente')}</th><th scope="col" className="py-1 text-right font-medium">{t('Percentile', 'Perzentil')}</th><th scope="col" className="py-1 pl-3 font-medium">{t('Reading', 'Einordnung')}</th></tr></thead>
            <tbody className="divide-y">
              {d.components.map((c) => (
                <tr key={c.key}>
                  <th scope="row" className="py-1.5 pr-2 text-left font-normal">
                    <span className="block">{c.label}</span>
                    <span className="block text-xs text-muted-foreground">{c.available ? c.explanation : t('No data for this region', 'Keine Daten für diese Region')}</span>
                  </th>
                  <td className="py-1.5 text-right font-mono tabular-nums">
                    {c.percentile == null ? '—' : fmt(c.percentile)}
                    {c.percentile != null && <span aria-hidden="true" className="ml-2 inline-block h-1.5 w-16 overflow-hidden rounded-full bg-muted align-middle"><span className="block h-full bg-chart-1/70" style={{ width: `${c.percentile}%` }} /></span>}
                  </td>
                  <td className="py-1.5 pl-3 text-muted-foreground">{c.band ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{d.method}</p>
    </section>
  )
}

/** CFTC Commitments of Traders: speculators' net positions of the tracked contracts. */
export function CotSection() {
  const t = useT()
  const id = useId()
  const q = useQuery(qMood.cot())
  if (!q.data?.items.length) return null
  return (
    <section aria-labelledby={id} className="mt-10">
      <h2 id={id} className="text-lg font-semibold">{t('Futures positioning (CFTC)', 'Futures-Positionierung (CFTC)')}</h2>
      <Card className="mt-3 overflow-x-auto p-0 shadow-none">
        <table className="w-full text-sm">
          <caption className="sr-only">{t('Net position of speculators by contract', 'Netto-Position der Spekulanten je Kontrakt')}</caption>
          <thead><tr className="text-left text-xs text-muted-foreground">
            <th scope="col" className="px-3 py-2 font-medium">{t('Contract', 'Kontrakt')}</th>
            <th scope="col" className="px-3 py-2 font-medium">{t('Group', 'Gruppe')}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{t('Net speculative', 'Netto spekulativ')}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{t('Share of open interest', 'Anteil am offenen Interesse')}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{t('Change in a week', 'Änderung zur Vorwoche')}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{t('Percentile (3 years)', 'Perzentil (3 Jahre)')}</th>
          </tr></thead>
          <tbody className="divide-y">
            {q.data.items.map((c) => (
              <tr key={c.code}>
                <th scope="row" className="px-3 py-1.5 text-left font-normal">{c.name.split(' - ')[0]}<span className="block text-xs text-muted-foreground">{c.report_date}</span></th>
                <td className="px-3 py-1.5 text-muted-foreground">{c.category_label}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{fmt(c.net_speculative)}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{pct(c.net_share_of_open_interest)}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{c.change_week == null ? '—' : `${c.change_week > 0 ? '+' : ''}${fmt(c.change_week)}`}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{fmt(c.percentile_3y)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{q.data.note} <a className="underline" href={q.data.source_url}>{q.data.source}</a></p>
    </section>
  )
}

function MarketRows({ items, showCompany }: { items: PredictionMarket[]; showCompany?: boolean }) {
  const t = useT()
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">{t('Prediction markets', 'Prognosemärkte')}</caption>
      <thead><tr className="text-left text-xs text-muted-foreground">
        <th scope="col" className="px-3 py-2 font-medium">{t('Question', 'Frage')}</th>
        <th scope="col" className="px-3 py-2 text-right font-medium">{t('Market price (probability)', 'Marktpreis (Wahrscheinlichkeit)')}</th>
        <th scope="col" className="px-3 py-2 text-right font-medium">{t('7 days', '7 Tage')}</th>
        <th scope="col" className="px-3 py-2 text-right font-medium">{t('Volume (USD)', 'Volumen (USD)')}</th>
      </tr></thead>
      <tbody className="divide-y">
        {items.map((m) => (
          <tr key={m.id}>
            <th scope="row" className="px-3 py-1.5 text-left font-normal">
              <a href={m.url} rel="noopener" className="hover:text-link hover:underline">{m.question}</a>
              <span className="block text-xs text-muted-foreground">
                {m.source_name}{m.theme_label ? ` · ${m.theme_label}` : ''}{m.end_date ? t(` · ends ${m.end_date.slice(0, 10)}`, ` · endet ${m.end_date.slice(0, 10)}`) : ''}
                {showCompany && m.company ? <> · <Link to="/companies/$slug" params={{ slug: m.company.slug }} className="underline">{m.company.name}</Link></> : null}
              </span>
            </th>
            <td className="px-3 py-1.5 text-right font-mono tabular-nums">{pct(m.probability, 0)}</td>
            <td className="px-3 py-1.5 text-right font-mono tabular-nums">{pp(m.change_7d)}</td>
            <td className="px-3 py-1.5 text-right font-mono tabular-nums">{compact(m.volume_usd)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

/** Macro page: markets by theme (rates, inflation, growth, tariffs, elections). */
export function PredictionMarketsSection() {
  const t = useT()
  const id = useId()
  const themes = useQuery(qMood.themes())
  const avail = themes.data?.items.filter((x) => x.theme !== 'company' && x.markets > 0) ?? []
  const [theme, setTheme] = useState<string | undefined>(undefined)
  const current = theme ?? avail[0]?.theme
  const q = useQuery({ ...qMood.markets({ theme: current, limit: 15 }), enabled: !!current })
  if (!avail.length) return null
  return (
    <section aria-labelledby={id} className="mt-12">
      <h2 id={id} className="text-lg font-semibold">{t('Prediction markets', 'Prognosemärkte')}</h2>
      <div className="mt-2 flex flex-wrap gap-2" role="group" aria-label={t('Theme', 'Thema')}>
        {avail.map((x) => (
          <button key={x.theme} type="button" aria-pressed={x.theme === current} onClick={() => setTheme(x.theme)}
            className="rounded-md border px-3 py-1 text-sm aria-pressed:bg-foreground aria-pressed:text-background">{x.label} <span className="font-mono tabular-nums">({x.markets})</span></button>
        ))}
      </div>
      <Card className="mt-3 overflow-x-auto p-0 shadow-none">{q.data ? <MarketRows items={q.data.items} /> : <Skeleton className="h-40 w-full" />}</Card>
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{themes.data?.disclaimer}</p>
    </section>
  )
}

/** Company page: markets that name the company (nothing is shown when there are none). */
export function CompanyPredictionMarkets({ companyId }: { companyId: string }) {
  const t = useT()
  const id = useId()
  const q = useQuery(qMood.markets({ company: companyId, limit: 10 }))
  if (!q.data?.items.length) return null
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="text-lg font-semibold">{t('Prediction markets', 'Prognosemärkte')}</h2>
      <Card className="mt-3 overflow-x-auto p-0 shadow-none"><MarketRows items={q.data.items} /></Card>
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{q.data.disclaimer}</p>
    </section>
  )
}

/** Company page: crypto holdings from filings, valued now (nothing is shown without holdings). */
export function CompanyCryptoPanel({ companyId }: { companyId: string }) {
  const t = useT()
  const id = useId()
  const q = useQuery(qMood.companyCrypto(companyId))
  const d = q.data
  if (!d?.holdings.length) return null
  const l = d.latest
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="text-lg font-semibold">{t('Crypto holdings', 'Krypto-Bestände')}</h2>
      {d.platform_note && <p className="mt-1 text-sm text-muted-foreground">{d.platform_note}</p>}
      {l && (
        <dl className="mt-3 grid gap-3 sm:grid-cols-4">
          <div><dt className="text-xs text-muted-foreground">{t('Value now (USD)', 'Wert heute (USD)')}</dt><dd className="font-mono text-lg tabular-nums">{compact(l.value_usd)}</dd><dd className="text-xs text-muted-foreground">{l.basis_label}</dd></div>
          <div><dt className="text-xs text-muted-foreground">{t('Share of market cap', 'Anteil an der Marktkapitalisierung')}</dt><dd className="font-mono text-lg tabular-nums">{pct(l.share_of_market_cap)}</dd></div>
          <div><dt className="text-xs text-muted-foreground">mNAV</dt><dd className="font-mono text-lg tabular-nums">{fmt(l.mnav, 2)}</dd></div>
          <div><dt className="text-xs text-muted-foreground">{t('Crypto price ±10 %', 'Kryptokurs ±10 %')}</dt><dd className="font-mono text-lg tabular-nums">{l.sensitivity_10pct == null ? '—' : `±${pct(l.sensitivity_10pct)}`}</dd><dd className="text-xs text-muted-foreground">{t('of market cap', 'der Marktkapitalisierung')}</dd></div>
        </dl>
      )}
      <Card className="mt-3 overflow-x-auto p-0 shadow-none">
        <table className="w-full text-sm">
          <caption className="sr-only">{t('Holdings by report date', 'Bestände je Berichtsstichtag')}</caption>
          <thead><tr className="text-left text-xs text-muted-foreground">
            <th scope="col" className="px-3 py-2 font-medium">{t('As of', 'Stichtag')}</th>
            <th scope="col" className="px-3 py-2 font-medium">{t('Asset', 'Wert')}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{t('Units', 'Einheiten')}</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">{t('Fair value', 'Zeitwert')}</th>
            <th scope="col" className="px-3 py-2 font-medium">{t('Source', 'Quelle')}</th>
          </tr></thead>
          <tbody className="divide-y">
            {d.holdings.map((h) => (
              <tr key={`${h.as_of}-${h.asset}-${h.source}`}>
                <td className="px-3 py-1.5 font-mono tabular-nums">{h.as_of}</td>
                <td className="px-3 py-1.5">{h.asset === 'CRYPTO' ? t('Crypto assets (total)', 'Krypto-Vermögenswerte (gesamt)') : h.asset}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{fmt(h.quantity, 2)}</td>
                <td className="px-3 py-1.5 text-right font-mono tabular-nums">{h.fair_value == null ? '—' : `${compact(h.fair_value)} ${h.currency ?? ''}`}</td>
                <td className="px-3 py-1.5 text-muted-foreground">
                  {h.filing_id ? <Link to="/filings/$id" params={{ id: h.filing_id }} className="underline">{h.source_label}</Link> : h.source_url ? <a href={h.source_url} className="underline">{h.source_label}</a> : h.source_label}
                  {h.excerpt && <span className="block text-xs italic">“{h.excerpt}”</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{d.method} {d.attribution.join(' · ')}</p>
    </section>
  )
}
