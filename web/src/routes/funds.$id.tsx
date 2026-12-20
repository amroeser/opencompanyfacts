import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { Layers } from 'lucide-react'
import { useState } from 'react'

import { useDebounced } from '#/lib/use-debounced'

import { FundAnalysisSections } from '#/components/of/fund-analysis'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, StatTile } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { num, usd } from '#/lib/market-api'
import { FundApiError, type Mix, pct, qf } from '#/lib/funds-api'
import { type Lang, type T, tr, useLang, useT } from '#/lib/i18n'

type FundSearch = { other?: string; comp?: string; part?: string }
const str = (v: unknown) => (typeof v === 'string' && v ? v : undefined)

export const Route = createFileRoute('/funds/$id')({
  // the compared fund and the composition chart's view live in the URL, so a link or a reload shows the same thing
  validateSearch: (s: Record<string, unknown>): FundSearch => ({ other: str(s.other), comp: str(s.comp), part: str(s.part) }),
  head: () => ({ meta: [{ title: tr('Fund look-through · Open Company Facts', 'Fonds-Durchschau · Open Company Facts') }] }),
  // both requests start at once (and on hover), not one after the other (browser only: SSR cannot reach the API)
  loader: ({ context, params }) => {
    if (typeof window === 'undefined') return
    void context.queryClient.prefetchQuery(qf.lookThrough(params.id))
    void context.queryClient.prefetchQuery(qf.analysis(params.id))
  },
  component: FundPage,
})

/** Bars of a mix in % of net assets; negative weights (shorts, derivatives) are shown as numbers only. */
function MixBars({ title, rows, labels }: { title: string; rows: { key: string; label: string; pct: number }[]; labels?: string }) {
  const shown = rows.filter((r) => Math.abs(r.pct) >= 0.05)
  // a single part at (about) 100 % says nothing a bar could show: "all of it is US shares" is in the other cards
  if (shown.length === 1 && shown[0].pct >= 99.95) return null
  const max = Math.max(1, ...rows.map((r) => Math.abs(r.pct)))
  return (
    <Card className="gap-0 p-4 shadow-none">
      <h3 className="text-sm font-semibold">{title}</h3>
      <ul className="mt-3 space-y-1.5 text-sm" aria-label={labels ?? title}>
        {shown.map((r) => (
          <li key={r.key} className="grid grid-cols-[minmax(0,1fr)_4.5rem] items-center gap-x-3 gap-y-1 sm:grid-cols-[minmax(0,1fr)_7rem_4.5rem]">
            <span className="text-pretty">{r.label}</span>
            <span className="order-last col-span-2 h-1.5 overflow-hidden rounded-full bg-muted sm:order-none sm:col-span-1" aria-hidden="true"><span className="block h-full bg-chart-1" style={{ width: `${Math.max(0, (r.pct / max) * 100)}%` }} /></span>
            <span className="text-right font-mono whitespace-nowrap tabular-nums">{pct(share(r.pct))}</span>
          </li>
        ))}
      </ul>
    </Card>
  )
}

// the browser's own country names (CLDR) in the site language, so a code reads as "United Kingdom"; codes it doesn't
// know stay as filed
const regionNames: Partial<Record<Lang, Intl.DisplayNames | null>> = {}
const regions = (lang: Lang) =>
  (regionNames[lang] ??= typeof Intl !== 'undefined' && 'DisplayNames' in Intl ? new Intl.DisplayNames([lang], { type: 'region' }) : null)
function countryName(code: string | null | undefined, lang: Lang): string {
  if (!code || /^(n\/?a|xx|\?)$/i.test(code)) return '—'
  try { return (/^[A-Z]{2}$/.test(code) && regions(lang)?.of(code)) || code } catch { return code }
}

/** The first screen of a fund page at its real size: title, subtitle, the four stat tiles, two mix cards, the report row. */
function FundSkeleton() {
  const t = useT()
  return (
    <div role="status" aria-label={t('Loading fund', 'Fonds wird geladen')} className="min-h-svh">
      <Skeleton className="h-10 w-3/4 max-w-xl" />
      <Skeleton className="mt-2 h-5 w-2/3 max-w-md" />
      <Skeleton className="mt-6 h-[17.5rem] lg:h-36" />
      <Skeleton className="mt-8 h-7 w-48" />
      <div className="mt-3 grid items-start gap-4 lg:grid-cols-2">
        <Skeleton className="h-56" />
        <Skeleton className="h-56" />
      </div>
    </div>
  )
}

// a share of net assets is shown at most at 100.0 %: the filed sum can run over by rounding or leverage, which the
// figure "of net assets" would not explain
const share = (v: number | null) => (v == null ? v : Math.min(v, 100))

const mix = (m: Mix[], t: T) => m.map((x) => ({ key: x.code, label: x.code === 'other' ? t('Other', 'Sonstige') : x.label ?? x.code, pct: x.pct }))

function FundPage() {
  const { id } = Route.useParams()
  const t = useT()
  const [lang] = useLang()
  const f = useQuery(qf.lookThrough(id))
  // the look-through names the newest report itself, so the "older report" notice comes with the page and the page
  // does not wait for the (slower) analysis, whose sections reserve their place while they load
  const newer = f.data?.latest_id && f.data.latest_id !== id ? f.data.latest_id : null
  if (f.isPending) return <Page crumbs={[{ label: t('Funds', 'Fonds'), to: '/funds' }, { label: t('Fund', 'Fonds') }]}><FundSkeleton /></Page>
  if (f.isError || !f.data) {
    const nf = f.error instanceof FundApiError && f.error.status === 404
    return <Page crumbs={[{ label: t('Funds', 'Fonds'), to: '/funds' }, { label: nf ? t('Not found', 'Nicht gefunden') : t('Fund', 'Fonds') }]}><Card className="p-0"><EmptyState icon={<Layers className="size-5" aria-hidden="true" />} title={nf ? t('Fund not found', 'Fonds nicht gefunden') : t('Fund could not be loaded', 'Fonds konnte nicht geladen werden')} body={t('Funds come from the SEC Form N-PORT data sets.', 'Die Fonds stammen aus den Datensätzen zum SEC-Formular N-PORT.')} action={<Link to="/funds" className="text-link hover:underline">{t('All funds', 'Alle Fonds')}</Link>} /></Card></Page>
  }
  const d = f.data
  const assetLabel = Object.fromEntries((d.asset_classes ?? []).map((a) => [a.code, a.label ?? a.code]))
  return (
    <Page crumbs={[{ label: t('Funds', 'Fonds'), to: '/funds' }, { label: d.name }]}>
      <h1 className="font-display text-headline font-semibold text-balance">{d.name}{d.is_etf ? <span className="ml-2 rounded bg-muted px-1.5 py-0.5 align-middle font-mono text-xs">ETF</span> : null}</h1>
      <p className="mt-1 text-sm text-muted-foreground">{d.registrant ? <>{d.registrant} · </> : null}{t('portfolio as of ', 'Portfolio zum ')}<span className="font-mono">{d.report_date ?? '—'}</span>{d.series_id ? <> · {t('series', 'Serie')} <span className="font-mono" translate="no">{d.series_id}</span></> : null}</p>
      {newer ? (
        <p role="status" className="mt-3 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-sm">
          {t('This is an older report of the fund.', 'Dies ist ein älterer Bericht des Fonds.')} <Link to="/funds/$id" params={{ id: newer }} className="text-link underline underline-offset-2">{t('Open the newest report', 'Neuesten Bericht öffnen')}</Link>
        </p>
      ) : null}
      {d.look_through === null ? (
        <><Card className="mt-6 p-4 text-sm text-muted-foreground shadow-none">{d.why}</Card><FundAnalysisSections id={id} assetLabel={assetLabel} /></>
      ) : (
        <>
          <Card className="mt-6 grid grid-cols-2 gap-px overflow-hidden bg-border p-0 py-0 shadow-none lg:grid-cols-4 [&>*]:bg-card">
            <StatTile label={t('Net assets', 'Nettovermögen')} value={usd(d.total_net_assets)} sub={t('as reported', 'wie berichtet')} />
            <StatTile label={t('Issuers', 'Emittenten')} value={num(d.issuers)} sub={t(`${num(d.positions)} positions`, `${num(d.positions)} Positionen`)} />
            <StatTile label={t('Top 10 weight', 'Gewicht der Top 10')} value={pct(share(d.concentration.top10_pct))} sub={t('of net assets', 'des Nettovermögens')} />
            <StatTile label={t('Concentration', 'Konzentration')} value={num(d.concentration.effective_n)}
              sub={t(
                `as concentrated as this many equal holdings${d.top[0] ? `; largest ${pct(d.top[0].pct)}` : ''}`,
                `so konzentriert wie so viele gleich gewichtete Positionen${d.top[0] ? `; größte ${pct(d.top[0].pct)}` : ''}`,
              )} />
          </Card>

          <section aria-labelledby="h-mix" className="mt-8">
            <h2 id="h-mix" className="text-lg font-semibold">{t('What the fund holds', 'Was der Fonds hält')}</h2>
            <div className="mt-3 grid items-start gap-4 lg:grid-cols-2">
              <MixBars title={t('Asset classes', 'Anlageklassen')} rows={mix(d.asset_classes, t)} />
              <MixBars title={t('Countries', 'Länder')} rows={d.countries.map((c) => ({ key: c.code, label: c.code === 'other' ? t('Other', 'Sonstige') : c.code === '?' ? t('Not stated', 'Nicht angegeben') : c.label ?? c.code, pct: c.pct }))} />
              <MixBars title={t('Issuer types', 'Emittentenarten')} rows={mix(d.issuer_types, t)} />
              {d.sectors.rows.length ? <Card className="gap-0 p-4 shadow-none">
                <h3 className="text-sm font-semibold">{t('Sectors of the shares', 'Sektoren der Aktien')}</h3>
                <p className="mt-1 text-xs text-muted-foreground">
                  {t(
                    `Shares are ${pct(d.sectors.of_equity_pct)} of net assets; ${pct(d.sectors.covered_pct)} are companies covered here`,
                    `Aktien machen ${pct(d.sectors.of_equity_pct)} des Nettovermögens aus; ${pct(d.sectors.covered_pct)} entfallen auf hier erfasste Unternehmen`,
                  )}
                  {d.sectors.coverage !== null ? <> ({(d.sectors.coverage * 100).toFixed(0)} % {t('of the shares', 'der Aktien')})</> : null}. {t('Sectors by OICS.', 'Sektoren nach OICS.')}
                </p>
                <ul className="mt-3 space-y-1.5 text-sm">
                  {d.sectors.rows.map((r) => (
                    <li key={r.code} className="flex justify-between gap-3"><span>{r.name} <span className="text-xs text-subtle">({num(r.companies)})</span></span><span className="font-mono tabular-nums">{pct(share(r.pct))}</span></li>
                  ))}
                </ul>
              </Card> : null}
            </div>
          </section>

          <FundAnalysisSections id={id} assetLabel={assetLabel} />

          <section aria-labelledby="h-top" className="mt-8 space-y-3">
            <h2 id="h-top" className="text-lg font-semibold">{t('Largest issuers', 'Größte Emittenten')}</h2>
            <Card className="gap-0 overflow-x-auto p-0 shadow-none">
              <table className="w-full min-w-[640px] text-sm">
                <caption className="sr-only">{t(`The 25 largest issuers of ${d.name}`, `Die 25 größten Emittenten von ${d.name}`)}</caption>
                <thead className="bg-muted"><tr>{[t('Issuer', 'Emittent'), t('Asset class', 'Anlageklasse'), t('Country', 'Land'), t('Value', 'Wert'), t('Weight', 'Gewicht')].map((h, i) => <th key={i} scope="col" className={`caps px-4 py-2.5 font-medium ${i > 2 ? 'text-right' : 'text-left'}`}>{h}</th>)}</tr></thead>
                <tbody className="divide-y">
                  {d.top.map((h) => (
                    <tr key={`${h.lei ?? h.cusip ?? h.name}`}>
                      <th scope="row" className="px-4 py-2.5 text-left font-normal">{h.slug ? <Link to="/companies/$slug" params={{ slug: h.slug }} className="text-link hover:underline">{h.name}</Link> : h.name}</th>
                      <td className="px-4 py-2.5 text-xs">{assetLabel[h.asset] ?? h.asset}</td>
                      <td className="px-4 py-2.5 text-xs">{countryName(h.country, lang)}</td>
                      <td className="px-4 py-2.5 text-right font-mono">{usd(h.value_usd)}</td>
                      <td className="px-4 py-2.5 text-right font-mono">{pct(h.pct, 2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </section>

          <FundOverlap id={id} />
          <p className="mt-6 text-xs text-muted-foreground">{t('Source: U.S. Securities and Exchange Commission, Form N-PORT data sets (public domain).', 'Quelle: U.S. Securities and Exchange Commission, Datensätze zum Formular N-PORT (gemeinfrei).')} {d.note}</p>
        </>
      )}
    </Page>
  )
}

/** "Compare with another fund": its own search box and queries, so typing re-renders this section only. */
function FundOverlap({ id }: { id: string }) {
  const { other = '' } = Route.useSearch()
  const t = useT()
  const navigate = useNavigate({ from: '/funds/$id' })
  const setOther = (o: string) => navigate({ search: (prev) => ({ ...prev, other: o || undefined }), replace: true, resetScroll: false })
  const [q, setQ] = useState('')
  const dq = useDebounced(q.trim())
  const found = useQuery({ ...qf.search(dq, null), enabled: dq.length >= 2 })
  const ov = useQuery(qf.overlap(id, other))
  return (
    <section aria-labelledby="h-ov" className="mt-8 space-y-3">
      <h2 id="h-ov" className="text-lg font-semibold">{t('Compare with another fund', 'Mit einem anderen Fonds vergleichen')}</h2>
      <label className="sr-only" htmlFor="ov-q">{t('Second fund', 'Zweiter Fonds')}</label>
      <input id="ov-q" type="search" name="other-fund" autoComplete="off" spellCheck={false} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Name or ticker of a second fund…', 'Name oder Ticker eines zweiten Fonds…')} className="h-9 w-full rounded-md border bg-background px-3 text-base sm:w-80 md:text-sm" />
      {found.data && dq.length >= 2 && q.trim().length >= 2 ? (
        <ul className="max-w-xl divide-y rounded-md border text-sm">
          {found.data.funds.filter((x) => x.id !== id).slice(0, 6).map((x) => (
            <li key={x.id}><button type="button" onClick={() => { setOther(x.id); setQ('') }} className="w-full px-3 py-2 text-left transition-colors hover:bg-muted focus-visible:bg-muted">{x.name}</button></li>
          ))}
        </ul>
      ) : null}
      {ov.data ? (
        <Card className="gap-0 p-4 shadow-none">
          <p className="text-sm">
            {t('Overlap by weight: ', 'Überschneidung nach Gewicht: ')}<strong className="font-mono">{pct(ov.data.overlap_pct)}</strong>
            {t(
              ` (the smaller weight of each of ${num(ov.data.common)} common holdings, summed). `,
              ` (Summe des jeweils kleineren Gewichts der ${num(ov.data.common)} gemeinsamen Positionen). `,
            )}
            <strong className="font-mono">{pct(ov.data.a_in_b_pct)}</strong>
            {t(
              ` of ${ov.data.a.name} is in holdings that ${ov.data.b.name} also owns.`,
              ` von ${ov.data.a.name} liegen in Positionen, die auch ${ov.data.b.name} hält.`,
            )}
          </p>
          <p className="mt-1 text-xs text-muted-foreground">{ov.data.note} {t(`Known part: ${pct(ov.data.a.known_pct)} and ${pct(ov.data.b.known_pct)} of net assets.`, `Bekannter Anteil: ${pct(ov.data.a.known_pct)} und ${pct(ov.data.b.known_pct)} des Nettovermögens.`)}</p>
          <ul className="mt-3 space-y-1 text-sm">{ov.data.top.map((h) => <li key={h.name} className="flex justify-between gap-3"><span>{h.name}</span><span className="font-mono">{pct(h.pct, 2)}</span></li>)}</ul>
        </Card>
      ) : null}
    </section>
  )
}
