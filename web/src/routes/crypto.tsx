import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Bitcoin } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { numLocale, tr, useT } from '#/lib/i18n'
import { compact, signedPct } from '#/lib/indices-api'
import { qMood } from '#/lib/market-mood-api'

export const Route = createFileRoute('/crypto')({
  head: () => ({ meta: [{ title: tr('Crypto and companies · Open Company Facts', 'Krypto und Unternehmen · Open Company Facts') }] }),
  component: CryptoPage,
})

const pct = (v: number | null | undefined) => (v == null ? '—' : `${(v * 100).toLocaleString(numLocale(), { maximumFractionDigits: 1 })} %`)

/** Crypto from the companies' side: which companies hold crypto according to their filings, what it is worth now and
 * how much of their market value it makes up; plus the daily closes of the largest crypto assets. */
function CryptoPage() {
  const t = useT()
  const holders = useQuery(qMood.cryptoHolders())
  const assets = useQuery(qMood.cryptoAssets())
  return (
    <Page>
      <header className="max-w-3xl">
        <h1 className="font-display text-headline font-semibold">{t('Crypto and companies', 'Krypto und Unternehmen')}</h1>
        <p className="mt-2 text-muted-foreground">
          {t('Companies that report crypto assets in their filings (SEC XBRL and report text), valued at the latest daily close, and the largest crypto assets by market value. Not a trading venue and not advice.',
            'Unternehmen, die in ihren Berichten Krypto-Vermögenswerte ausweisen (SEC-XBRL und Berichtstext), bewertet zum letzten Tagesschluss, und die größten Kryptowerte nach Marktwert. Kein Handelsplatz und keine Empfehlung.')}
        </p>
      </header>

      <section aria-labelledby="cr-holders" className="mt-8">
        <h2 id="cr-holders" className="text-lg font-semibold">{t('Companies holding crypto', 'Unternehmen mit Krypto-Beständen')}</h2>
        {holders.isPending ? <Skeleton className="mt-3 h-48 w-full" /> : !holders.data?.items.length ? (
          <EmptyState size="compact" icon={<Bitcoin className="size-5" aria-hidden="true" />} title={t('No holdings found yet', 'Noch keine Bestände gefunden')}
            body={t('Holdings appear after the crypto job has read the SEC frames and report texts.', 'Bestände erscheinen, sobald der Krypto-Job die SEC-Frames und Berichtstexte gelesen hat.')} />
        ) : (
          <Card className="mt-3 overflow-x-auto p-0 shadow-none">
            <table className="w-full text-sm">
              <caption className="sr-only">{t('Companies ranked by the value of their crypto holdings', 'Unternehmen nach Wert ihrer Krypto-Bestände')}</caption>
              <thead><tr className="text-left text-xs text-muted-foreground">
                <th scope="col" className="px-3 py-2 font-medium">{t('Company', 'Unternehmen')}</th>
                <th scope="col" className="px-3 py-2 font-medium">{t('As of', 'Stichtag')}</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">{t('Value now (USD)', 'Wert heute (USD)')}</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">{t('Share of market cap', 'Anteil an der Marktkap.')}</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">mNAV</th>
                <th scope="col" className="px-3 py-2 font-medium">{t('Basis', 'Grundlage')}</th>
              </tr></thead>
              <tbody className="divide-y">
                {holders.data.items.map((h) => (
                  <tr key={h.company_id}>
                    <th scope="row" className="px-3 py-1.5 text-left font-normal"><Link to="/companies/$slug/market" params={{ slug: h.slug }} className="hover:text-link hover:underline">{h.name}</Link></th>
                    <td className="px-3 py-1.5 font-mono tabular-nums">{h.as_of}</td>
                    <td className="px-3 py-1.5 text-right font-mono tabular-nums">{compact(h.value_usd)}</td>
                    <td className="px-3 py-1.5 text-right font-mono tabular-nums">{pct(h.share_of_market_cap)}</td>
                    <td className="px-3 py-1.5 text-right font-mono tabular-nums">{h.mnav == null ? '—' : h.mnav.toLocaleString(numLocale(), { maximumFractionDigits: 2 })}</td>
                    <td className="px-3 py-1.5 text-muted-foreground">{h.basis_label}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )}
        {holders.data && <p className="mt-2 max-w-3xl text-xs text-muted-foreground">{holders.data.method} {t('Brokers and crypto platforms, whose reported value may include customers\' assets, are not ranked.', 'Broker und Krypto-Plattformen, deren gemeldeter Wert Kundenbestände enthalten kann, werden nicht gelistet.')}</p>}
      </section>

      <section aria-labelledby="cr-assets" className="mt-10">
        <h2 id="cr-assets" className="text-lg font-semibold">{t('Largest crypto assets', 'Größte Kryptowerte')}</h2>
        {assets.data?.items.length ? (
          <Card className="mt-3 overflow-x-auto p-0 shadow-none">
            <table className="w-full text-sm">
              <caption className="sr-only">{t('Daily closes of the largest crypto assets', 'Tagesschlusskurse der größten Kryptowerte')}</caption>
              <thead><tr className="text-left text-xs text-muted-foreground">
                <th scope="col" className="px-3 py-2 font-medium">{t('Asset', 'Wert')}</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">{t('Close (USD)', 'Schluss (USD)')}</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">{t('1 day', '1 Tag')}</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">{t('30 days', '30 Tage')}</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">{t('Market value (USD)', 'Marktwert (USD)')}</th>
              </tr></thead>
              <tbody className="divide-y">
                {assets.data.items.map((a) => (
                  <tr key={a.id}>
                    <th scope="row" className="px-3 py-1.5 text-left font-normal">{a.name} <span className="font-mono text-xs text-subtle" translate="no">{a.symbol}</span></th>
                    <td className="px-3 py-1.5 text-right font-mono tabular-nums">{a.close_usd == null ? '—' : a.close_usd.toLocaleString(numLocale(), { maximumSignificantDigits: 6 })}</td>
                    <td className="px-3 py-1.5 text-right font-mono tabular-nums">{signedPct(a.change_1d == null ? null : a.change_1d * 100)}</td>
                    <td className="px-3 py-1.5 text-right font-mono tabular-nums">{signedPct(a.change_30d == null ? null : a.change_30d * 100)}</td>
                    <td className="px-3 py-1.5 text-right font-mono tabular-nums">{compact((a as { market_cap_usd?: number | null }).market_cap_usd ?? null)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        ) : assets.isPending ? <Skeleton className="mt-3 h-40 w-full" /> : null}
        {assets.data && (
          <p className="mt-2 max-w-3xl text-xs text-muted-foreground">
            {assets.data.note} {assets.data.excluded.length ? t(`Not listed by rule: ${assets.data.excluded.map((x) => `${x.symbol} (${x.label})`).join(', ')}.`, `Nach Regel nicht gelistet: ${assets.data.excluded.map((x) => `${x.symbol} (${x.label})`).join(', ')}.`) : ''} {assets.data.attribution.join(' · ')}
          </p>
        )}
      </section>
    </Page>
  )
}
