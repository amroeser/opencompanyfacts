import { useMutation, useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Briefcase, Download, Plus, Trash2, Upload } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { q } from '#/lib/api'
import { fixed, pct as fmtPct } from '#/lib/format'
import { numLocale, type T, tr, useT } from '#/lib/i18n'
import { type Analytics, postAnalytics } from '#/lib/k3-api'
import { downloadJson, type Position, usePortfolio } from '#/lib/watchlist'

export const Route = createFileRoute('/portfolio')({
  head: () => ({ meta: [{ title: tr('Portfolio · Open Company Facts', 'Portfolio · Open Company Facts') }] }),
  component: PortfolioPage,
})

const pct = (v: number | null | undefined, d = 1) => (v === null || v === undefined ? '—' : fmtPct(v * 100, d))
const num = (v: number | null | undefined, d = 2) => (v === null || v === undefined ? '—' : v.toLocaleString(numLocale(), { maximumFractionDigits: d }))

function PortfolioPage() {
  const t = useT()
  const { positions, upsert, remove, replace, available } = usePortfolio()
  const [term, setTerm] = useState('')
  const [pick, setPick] = useState<{ slug: string; name: string } | null>(null)
  const [shares, setShares] = useState('')
  const [buy, setBuy] = useState('')
  const [price, setPrice] = useState('')
  const [msg, setMsg] = useState<string | null>(null)
  const file = useRef<HTMLInputElement>(null)
  const latest = useRef(positions)
  latest.current = positions
  const hits = useQuery(q.autocomplete(term))
  // the picked company's last price and its currency, so the form can name the currency it asks for
  const quote = useQuery({
    queryKey: ['portfolio-quote', pick?.slug],
    queryFn: () => postAnalytics([{ company: pick?.slug ?? '', shares: 1 }]),
    enabled: !!pick, staleTime: 300_000,
  })
  const qp = quote.data?.positions[0]
  const ccy = qp?.currency ? ` (${qp.currency})` : ''
  const hasMarket = qp?.price_source === 'price_bars'
  const removeWithUndo = (p: Position) => {
    const at = positions.findIndex((x) => x.slug === p.slug)
    remove(p.slug)
    toast(t(`${p.name} removed from the portfolio.`, `${p.name} aus dem Portfolio entfernt.`), {
      action: {
        label: t('Undo', 'Rückgängig'),
        onClick: () => {
          const now = latest.current.filter((x) => x.slug !== p.slug)
          replace([...now.slice(0, at), p, ...now.slice(at)])
        },
      },
    })
  }
  const run = useMutation({ mutationFn: (ps: Position[]) => postAnalytics(ps.map((p) => ({ company: p.slug, shares: p.shares, buy_price: p.buy_price, price: p.price }))) })

  useEffect(() => {
    if (positions.length) run.mutate(positions)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [JSON.stringify(positions)])

  const add = (e: React.FormEvent) => {
    e.preventDefault()
    const s = Number(shares)
    if (!pick || !(s > 0)) { setMsg(t('Pick a company from the suggestions and enter a positive number of shares.', 'Wählen Sie ein Unternehmen aus den Vorschlägen und geben Sie eine positive Stückzahl ein.')); return }
    upsert({ slug: pick.slug, name: pick.name, shares: s, buy_price: buy ? Number(buy) : null, price: price ? Number(price) : null })
    setPick(null); setTerm(''); setShares(''); setBuy(''); setPrice(''); setMsg(t(`${pick.name} saved.`, `${pick.name} gespeichert.`))
  }

  const onImport = async (f: File | undefined) => {
    if (!f) return
    try {
      const data = JSON.parse(await f.text()) as Position[]
      if (!Array.isArray(data) || !data.every((d) => typeof d.slug === 'string' && typeof d.shares === 'number')) throw new Error('format')
      replace(data)
      setMsg(t(`Imported ${data.length} positions.`, `${data.length} Positionen importiert.`))
    } catch { setMsg(t('This file is not a portfolio export. Choose a file saved with Export on this page.', 'Diese Datei ist kein Portfolio-Export. Wählen Sie eine Datei, die mit „Exportieren“ auf dieser Seite gespeichert wurde.')) }
  }

  const a: Analytics | undefined = run.data
  return (
    <Page>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="caps">{t('Saved in this browser', 'In diesem Browser gespeichert')}</p>
          <h1 className="mt-1 font-display text-headline font-semibold">Portfolio</h1>
          <p className="mt-2 max-w-[62ch] text-muted-foreground">{t('Positions stay in this browser. For the analysis they are sent once to the API, which computes weights, breakdowns and risk and stores nothing.', 'Die Positionen bleiben in diesem Browser. Für die Analyse werden sie einmal an die API gesendet, die Gewichte, Aufteilungen und Risiko berechnet und nichts speichert.')}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => downloadJson('opencompanyfacts-portfolio.json', positions)} disabled={!positions.length} title={positions.length ? undefined : t('Nothing to export yet', 'Noch nichts zu exportieren')}><Download aria-hidden="true" />{t('Export', 'Exportieren')}</Button>
          <Button variant="outline" onClick={() => file.current?.click()} disabled={!available}><Upload aria-hidden="true" />{t('Import', 'Importieren')}</Button>
          <input ref={file} type="file" accept="application/json" className="sr-only" aria-label={t('Import portfolio file', 'Portfoliodatei importieren')} onChange={(e) => onImport(e.target.files?.[0])} />
        </div>
      </header>

      <form onSubmit={add} className="mt-6 grid gap-3 rounded-lg border p-4 md:grid-cols-[2fr_1fr_1fr_1fr_auto] md:items-end [&>*]:min-w-0" aria-label={t('Add a position', 'Position hinzufügen')}>
        <div className="relative space-y-1">
          <Label htmlFor="pf-co">{t('Company', 'Unternehmen')}</Label>
          <Input id="pf-co" value={pick ? pick.name : term} onChange={(e) => { setPick(null); setTerm(e.target.value) }} name="company" placeholder={t('Search by name…', 'Nach Namen suchen…')} autoComplete="off" spellCheck={false} />
          {!pick && term.trim() && (hits.data?.length ?? 0) > 0 && (
            <ul className="absolute inset-x-0 top-full z-20 mt-1 max-h-60 overflow-auto rounded-md border bg-popover shadow-pop" aria-label={t('Matching companies', 'Passende Unternehmen')}>
              {hits.data?.map((h) => (
                <li key={h.id}><button type="button" className="w-full px-3 py-2 text-left text-sm hover:bg-muted" onClick={() => setPick({ slug: h.slug, name: h.name })}>{h.name}<span className="block text-xs text-muted-foreground">{h.meta}</span></button></li>
              ))}
            </ul>
          )}
        </div>
        <div className="space-y-1"><Label htmlFor="pf-sh">{t('Number of shares', 'Stückzahl')}</Label><Input id="pf-sh" name="shares" inputMode="decimal" autoComplete="off" value={shares} onChange={(e) => setShares(e.target.value)} /></div>
        <div className="space-y-1"><Label htmlFor="pf-buy">{t('Buy price per share', 'Kaufkurs je Aktie')}{ccy}</Label><Input id="pf-buy" name="buy-price" inputMode="decimal" autoComplete="off" value={buy} onChange={(e) => setBuy(e.target.value)} placeholder={t('Optional…', 'Optional…')} /></div>
        <div className="space-y-1">
          <Label htmlFor="pf-px">{t('Current price per share', 'Aktueller Kurs je Aktie')}{ccy}</Label>
          <Input id="pf-px" name="current-price" inputMode="decimal" autoComplete="off" value={price} onChange={(e) => setPrice(e.target.value)} aria-describedby="pf-px-h"
            placeholder={hasMarket ? t('Not needed…', 'Nicht nötig…') : t('Optional…', 'Optional…')} />
          <p id="pf-px-h" className="text-xs text-muted-foreground">
            {hasMarket && qp
              ? t(`Market price known: ${num(qp.price)} ${qp.currency ?? ''} (${qp.price_date}).`, `Marktkurs bekannt: ${num(qp.price)} ${qp.currency ?? ''} (${qp.price_date}).`)
              : t('Used only when we have no market price.', 'Wird nur verwendet, wenn kein Marktkurs vorliegt.')}
          </p>
        </div>
        <Button type="submit" disabled={!available}><Plus aria-hidden="true" />{t('Add', 'Hinzufügen')}</Button>
      </form>
      <p className="mt-2 text-sm" role="status">{msg}</p>

      {positions.length === 0 ? (
        <Card className="mt-6 p-0"><EmptyState icon={<Briefcase className="size-5" aria-hidden="true" />} title={t('No positions yet', 'Noch keine Positionen')} body={t('Add a company with the number of shares to see weights, breakdowns and risk.', 'Fügen Sie ein Unternehmen mit Stückzahl hinzu, um Gewichte, Aufteilungen und Risiko zu sehen.')} /></Card>
      ) : (
        <>
          <Card className="mt-6 gap-0 overflow-hidden p-0">
            <div className="overflow-x-auto" role="region" aria-label={t('Positions, scrolls sideways', 'Positionen, seitlich scrollbar')} tabIndex={0}>
              <table className="w-full min-w-[760px] text-sm">
                <caption className="sr-only">{t('Positions with value and weight', 'Positionen mit Wert und Gewicht')}</caption>
                <thead className="bg-muted"><tr>
                  {[t('Company', 'Unternehmen'), t('Shares', 'Stück'), t('Price', 'Kurs'), t('Value', 'Wert'), t('Weight', 'Gewicht'), t('Since buy', 'Seit Kauf'), ''].map((h, i) => <th key={i} scope="col" className="caps px-4 py-3 text-left font-medium">{h}</th>)}
                </tr></thead>
                <tbody className="divide-y">
                  {positions.map((p) => {
                    const r = a?.positions.find((x) => x.slug === p.slug)
                    return (
                      <tr key={p.slug}>
                        <td className="px-4 py-2.5"><Link to="/companies/$slug" params={{ slug: p.slug }} className="font-medium hover:text-link">{p.name}</Link></td>
                        <td className="px-4 py-2.5 font-mono">{num(p.shares, 4)}</td>
                        <td className="px-4 py-2.5 font-mono">{num(r?.price)} {r?.currency ?? ''}<span className="block text-xs text-subtle">{r?.price_source === 'price_bars' ? t(`close ${r.price_date}`, `Schluss ${r.price_date}`) : r?.price_source === 'user' ? t('your price', 'Ihr Kurs') : t('no price', 'kein Kurs')}</span></td>
                        <td className="px-4 py-2.5 font-mono">{num(r?.value, 0)} {r?.value != null ? (r?.currency ?? '') : ''}</td>
                        <td className="px-4 py-2.5 font-mono">{pct(r?.weight)}</td>
                        <td className="px-4 py-2.5 font-mono">{pct(r?.return_since_buy)}</td>
                        <td className="px-2 py-2"><Button variant="ghost" size="icon" onClick={() => removeWithUndo(p)} aria-label={t(`Remove ${p.name}`, `${p.name} entfernen`)}><Trash2 aria-hidden="true" /></Button></td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          {run.isError && <p className="mt-4 text-sm text-danger">{t('The analysis could not be computed. Try again in a moment.', 'Die Analyse konnte nicht berechnet werden. Bitte gleich erneut versuchen.')}</p>}
          {a && (
            <div className="mt-6 grid gap-6 lg:grid-cols-3 [&>*]:min-w-0">
              <Breakdown title={t('By country', 'Nach Land')} data={a.breakdown.country} />
              <Breakdown title={t('By industry', 'Nach Branche')} data={a.breakdown.industry} />
              <Card className="gap-2 p-5">
                <h2 className="caps">{t('Risk', 'Risiko')}</h2>
                {a.risk.result ? (
                  <dl className="grid grid-cols-2 gap-y-2 text-sm">
                    <dt className="text-muted-foreground">{t('Volatility (annual)', 'Volatilität (jährlich)')}</dt><dd className="text-right font-mono">{pct(a.risk.result.volatility_annualised)}</dd>
                    <dt className="text-muted-foreground">{t('Beta to market', 'Beta zum Markt')}</dt><dd className="text-right font-mono">{num(a.risk.result.beta_market)}</dd>
                    {a.risk.result.factor_model && Object.entries(a.risk.result.factor_model.coefficients).filter(([k]) => k !== 'alpha').map(([k, c]) => (
                      <div key={k} className="contents"><dt className="text-muted-foreground">{FACTOR(t)[k] ?? k}</dt><dd className="text-right font-mono">{num(c.value)}{c.t_stat !== null && <span className="text-subtle"> (t {num(c.t_stat, 1)})</span>}</dd></div>
                    ))}
                    <dt className="text-muted-foreground">{t('Window', 'Zeitraum')}</dt><dd className="text-right font-mono text-xs">{a.risk.result.window.from} – {a.risk.result.window.to}</dd>
                  </dl>
                ) : <p className="text-sm text-muted-foreground">{a.risk.null_reason}</p>}
                <p className="text-xs text-muted-foreground">{t('Factors:', 'Faktoren:')} {a.risk.source}.</p>
              </Card>
              {a.risk.result && a.risk.result.correlation.companies.length > 1 && <Correlation c={a.risk.result.correlation} />}
              {a.notes.length > 0 && <ul className="text-sm text-muted-foreground lg:col-span-3">{a.notes.map((n) => <li key={n}>{n}</li>)}</ul>}
            </div>
          )}
        </>
      )}
    </Page>
  )
}

const FACTOR = (t: T): Record<string, string> => ({ mkt_rf: t('Market (Mkt-RF)', 'Markt (Mkt-RF)'), smb: t('Size (SMB)', 'Größe (SMB)'), hml: t('Value (HML)', 'Value (HML)'), mom: t('Momentum (MOM)', 'Momentum (MOM)') })

function Breakdown({ title, data }: { title: string; data: Record<string, number> }) {
  const rows = Object.entries(data).sort((x, y) => y[1] - x[1])
  return (
    <Card className="gap-2 p-5">
      <h2 className="caps">{title}</h2>
      <ul className="space-y-2 text-sm">
        {rows.map(([k, v]) => (
          <li key={k}>
            <div className="flex justify-between gap-2"><span className="truncate">{k}</span><span className="font-mono">{pct(v)}</span></div>
            <div className="mt-1 h-1.5 rounded-full bg-muted" aria-hidden="true"><div className="h-1.5 rounded-full bg-brand" style={{ width: `${Math.min(100, v * 100)}%` }} /></div>
          </li>
        ))}
      </ul>
    </Card>
  )
}

function Correlation({ c }: { c: { companies: string[]; matrix: (number | null)[][] } }) {
  const t = useT()
  return (
    <Card className="gap-2 overflow-x-auto p-5 lg:col-span-3">
      <h2 className="caps">{t('Correlation of monthly returns', 'Korrelation der Monatsrenditen')}</h2>
      <table className="text-xs">
        <caption className="sr-only">{t('Correlation matrix of holdings', 'Korrelationsmatrix der Positionen')}</caption>
        <thead><tr><th scope="col" className="p-2" />{c.companies.map((n) => <th key={n} scope="col" className="max-w-[10ch] truncate p-2 text-left font-medium" title={n}>{n}</th>)}</tr></thead>
        <tbody>
          {c.matrix.map((row, i) => (
            <tr key={c.companies[i]}>
              <th scope="row" className="max-w-[16ch] truncate p-2 text-left font-medium" title={c.companies[i]}>{c.companies[i]}</th>
              {row.map((v, j) => (
                // biome-ignore lint/suspicious/noArrayIndexKey: fixed matrix
                <td key={j} className="p-2 text-center font-mono" style={{ background: v === null ? undefined : `color-mix(in oklch, var(--of-chart-1) ${Math.round(Math.abs(v) * 45)}%, transparent)` }}>{v === null ? '—' : fixed(v, 2)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
