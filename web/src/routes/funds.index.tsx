import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { useState } from 'react'

import { useDebounced } from '#/lib/use-debounced'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { Page } from '#/components/of/shell'
import { num, usd } from '#/lib/market-api'
import { pct, qf } from '#/lib/funds-api'
import { tr, useT } from '#/lib/i18n'

export const Route = createFileRoute('/funds/')({
  head: () => ({ meta: [{ title: tr('Funds and ETFs · Open Company Facts', 'Fonds und ETFs · Open Company Facts') }] }),
  // search and type filter live in the URL: shareable, and Back restores them
  validateSearch: (s: Record<string, unknown>): { q?: string; type?: 'etf' | 'other' } => ({
    q: typeof s.q === 'string' && s.q ? s.q : undefined,
    type: s.type === 'etf' || s.type === 'other' ? s.type : undefined,
  }),
  component: FundsPage,
})

/** US-registered funds and ETFs from SEC Form N-PORT, largest first; search by name. */
function FundsPage() {
  const tx = useT()
  const sp = Route.useSearch()
  const navigate = useNavigate({ from: '/funds/' })
  const [q, setQ] = useState(sp.q ?? '')
  const etf = sp.type === 'etf' ? true : sp.type === 'other' ? false : null
  const setEtf = (v: boolean | null) => void navigate({ search: (p) => ({ ...p, type: v === null ? undefined : v ? 'etf' : 'other' }), replace: true })
  const query = useDebounced(q.trim())
  const setQuery = (v: string) => {
    setQ(v)
    void navigate({ search: (p) => ({ ...p, q: v.trim() || undefined }), replace: true })
  }
  const list = useQuery(qf.search(query, etf))
  return (
    <Page>
      <p className="caps">SEC Form N-PORT</p>
      <h1 className="mt-2 font-display text-headline font-semibold text-balance">{tx('Funds and ETFs', 'Fonds und ETFs')}</h1>
      <p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">
        {tx(
          'Every US-registered fund reports its whole portfolio each quarter. Pick one to look through it: asset classes, countries, sectors, the largest issuers and how concentrated it is.',
          'Jeder in den USA registrierte Fonds meldet jedes Quartal sein gesamtes Portfolio. Einen Fonds auswählen, um ihn zu durchleuchten: Anlageklassen, Länder, Sektoren, die größten Emittenten und wie konzentriert er ist.',
        )}
      </p>
      <div className="mt-6 flex flex-wrap items-center gap-3">
        <label className="sr-only" htmlFor="fund-q">{tx('Fund name', 'Fondsname')}</label>
        <input id="fund-q" type="search" name="fund" autoComplete="off" spellCheck={false} value={q} onChange={(e) => setQuery(e.target.value)}
          placeholder={tx('Fund name or ticker, e.g. S&P 500 or VOO…', 'Fondsname oder Ticker, z. B. S&P 500 oder VOO …')} className="h-9 w-full rounded-md border bg-background px-3 text-base sm:w-80 md:text-sm" />
        {/* one of three, never none: the segmented control (options level) */}
        <ToggleGroup type="single" variant="outline" aria-label={tx('Fund type', 'Fondsart')} value={etf === null ? 'all' : etf ? 'etf' : 'other'}
          onValueChange={(v) => v && setEtf(v === 'all' ? null : v === 'etf')}>
          <ToggleGroupItem value="all">{tx('All', 'Alle')}</ToggleGroupItem>
          <ToggleGroupItem value="etf">ETFs</ToggleGroupItem>
          <ToggleGroupItem value="other">{tx('Other funds', 'Andere Fonds')}</ToggleGroupItem>
        </ToggleGroup>
      </div>
      <Card className="mt-4 gap-0 overflow-x-auto p-0 shadow-none">
        {list.isPending ? (
          <div role="status" aria-label={tx('Loading funds', 'Fonds werden geladen')} className="space-y-2 p-4">{["a","b","c","d","e","f","g","h","i","j","k","l"].map((k) => <Skeleton key={k} className="h-10" />)}</div>
        ) : list.isError ? (
          <div role="alert" className="p-4 text-sm">
            {tx('The fund list could not be loaded.', 'Die Fondsliste konnte nicht geladen werden.')} <button type="button" onClick={() => void list.refetch()} className="text-link underline underline-offset-2">{tx('Try again', 'Erneut versuchen')}</button>
          </div>
        ) : (list.data?.funds.length ?? 0) === 0 ? (
          <p className="p-4 text-sm text-muted-foreground">{tx(`No fund matches “${query}”. Try part of the name or a ticker.`, `Kein Fonds passt zu „${query}“. Einen Teil des Namens oder einen Ticker versuchen.`)}</p>
        ) : (
          <table className={`w-full min-w-[720px] text-sm tabular-nums transition-opacity ${list.isPlaceholderData ? 'opacity-60' : ''}`}>
            <caption className="sr-only">{tx('Funds by net assets. Effective holdings: the number of equal-weight holdings that would be as concentrated as the fund.', 'Fonds nach Nettovermögen. Effektive Positionen: die Zahl gleich gewichteter Positionen, die so konzentriert wäre wie der Fonds.')}</caption>
            <thead className="bg-muted">
              <tr>{[['Fund', tx('Fund', 'Fonds')], ['Net assets', tx('Net assets', 'Nettovermögen')], ['Positions', tx('Positions', 'Positionen')], ['Top 10', tx('Top 10', 'Top 10')], ['Effective holdings', tx('Effective holdings', 'Effektive Positionen')], ['As of', tx('As of', 'Stand')]].map(([t, label], i) => (
                <th key={t} scope="col" className={`caps px-4 py-2.5 font-medium ${i ? 'text-right' : 'text-left'}`}
                  title={t === 'Effective holdings' ? tx('How many equal-weight holdings would be as concentrated as this fund (inverse Herfindahl index)', 'Wie viele gleich gewichtete Positionen so konzentriert wären wie dieser Fonds (inverser Herfindahl-Index)') : undefined}>{label}</th>
              ))}</tr>
            </thead>
            <tbody className="divide-y">
              {list.data?.funds.map((f) => (
                <tr key={f.id}>
                  <th scope="row" className="px-4 py-2.5 text-left font-normal">
                    <Link to="/funds/$id" params={{ id: f.id }} className="text-link hover:underline">{f.name}</Link>
                    {f.is_etf ? <span className="ml-2 rounded bg-muted px-1.5 py-0.5 font-mono text-xs">ETF</span> : null}
                    {f.registrant && f.registrant !== f.name ? <span className="block text-xs text-subtle">{f.registrant}</span> : null}
                  </th>
                  <td className="px-4 py-2.5 text-right font-mono">{usd(f.total_net_assets)}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{f.positions === null ? '—' : num(f.positions)}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{pct(f.top10_pct)}</td>
                  <td className="px-4 py-2.5 text-right font-mono">{f.effective_n === null ? '—' : num(f.effective_n)}</td>
                  <td className="px-4 py-2.5 text-right font-mono whitespace-nowrap">{f.report_date ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {list.data?.funds.length ? <p className="mt-2 text-xs text-muted-foreground">{list.data.funds.length === 50 ? tx('The 50 largest', 'Die 50 größten') : list.data.funds.length} {query ? tx('matching ', 'passenden ') : ''}{tx('funds by net assets', 'Fonds nach Nettovermögen')}{list.data.funds.length === 50 ? tx('; search to find others', '; weitere über die Suche') : ''}.</p> : null}
      <p className="mt-3 text-xs text-muted-foreground">{tx('Source: U.S. Securities and Exchange Commission, Form N-PORT data sets (public domain). Holdings are published with a delay of about 60 days.', 'Quelle: U.S. Securities and Exchange Commission, Datensätze zu Form N-PORT (gemeinfrei). Die Bestände werden mit rund 60 Tagen Verzögerung veröffentlicht.')}</p>
    </Page>
  )
}
