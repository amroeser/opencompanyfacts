import { createFileRoute } from '@tanstack/react-router'

import { useCompany } from '#/components/of/company-sections'
import { ConsensusPanel } from '#/components/of/consensus-panel'
import { CompanyCryptoPanel, CompanyPredictionMarkets } from '#/components/of/market-mood'
import { HoldersSummaryPanel, IssuerConsensusPanel, ShortPositionsPanel } from '#/components/of/market-view-panels'
import { issuerConsensusQuery, shortPositionsQuery } from '#/lib/market-view-api'
import { qm } from '#/lib/market-api'
import { estimatesQuery } from '#/lib/estimates-api'
import { prefetchCompanyTab } from '#/lib/api'
import { tr } from '#/lib/i18n'

export const Route = createFileRoute('/companies/$slug/market')({
  head: () => ({ meta: [{ title: tr('Market view · Open Company Facts', 'Marktsicht · Open Company Facts') }] }),
  loader: ({ context, params }) =>
    prefetchCompanyTab(context.queryClient, params.slug, (id) => [issuerConsensusQuery(id), estimatesQuery(id), shortPositionsQuery(id), qm.holders(id)]),
  component: MarketViewTab,
})

/** Market view: what the market and analysts say about the company. Panels from open sources (company-compiled
 * consensus, short positions) and the licensed consensus panel, which stays empty until the operator connects a
 * provider. New panels go into the list below. */
function MarketViewTab() {
  const { company: c } = useCompany()
  if (!c) return null
  return (
    <div className="space-y-10">
      <IssuerConsensusPanel companyId={c.id} />
      <ConsensusPanel companyId={c.id} />
      <ShortPositionsPanel companyId={c.id} />
      <HoldersSummaryPanel companyId={c.id} slug={c.slug} />
      {/* shown only when the company has crypto holdings in its filings or prediction markets name it */}
      <CompanyCryptoPanel companyId={c.id} />
      <CompanyPredictionMarkets companyId={c.id} />
    </div>
  )
}
