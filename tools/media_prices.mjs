// Recordings for the README and the paper show no provider prices.
//
// Why: share and index prices on a development instance come from an opt-in provider (yfinance / Yahoo Finance),
// whose terms allow personal and educational use only. Committed screenshots and videos are redistribution, so no
// provider price, nor anything computed from one (market cap, market multiples, upside, price lines), may appear.
//
// How: every browser context used for media goes through `withoutProviderPrices`. It makes the instance behave as
// one without a price provider, which is the default for a self-hosted installation:
//   - price endpoints answer exactly as the API does when no prices are stored (404 "No price data ...", empty
//     price lines, no index level);
//   - analysis requests ignore stored prices (`use_market=false`, an existing API option), unless the recording
//     enters a price itself through the app's own manual price input; that price is a clearly fictitious 100.00
//     and the app labels it as entered by the user.
// No other data is changed. Views that cannot avoid provider-derived figures are cropped or not shown.

const NO_PRICES = 'No price data for this company in this instance'

function problem(route, detail, instance) {
  return route.fulfill({
    status: 404,
    contentType: 'application/problem+json',
    body: JSON.stringify({ type: 'https://opencompanyfacts.example.edu/problems/not-found', title: 'Not Found', status: 404, detail, instance }),
  })
}

async function patchJson(route, patch) {
  const res = await route.fetch()
  if (!res.ok()) return route.fulfill({ response: res })
  const body = await res.json()
  patch(body)
  return route.fulfill({ response: res, json: body })
}

export async function withoutProviderPrices(ctx, api) {
  const origin = new URL(api).origin
  await ctx.route((url) => url.origin === origin && url.pathname.startsWith('/v1/'), async (route) => {
    const req = route.request()
    const url = new URL(req.url())
    const p = url.pathname
    if (/^\/v1\/companies\/[^/]+\/(market|prices)$/.test(p)) return problem(route, NO_PRICES, p)
    if (/^\/v1\/indices\/[^/]+\/levels$/.test(p)) return problem(route, 'No index levels in this instance', p)
    if (/^\/v1\/indices\/[^/]+$/.test(p)) return patchJson(route, (b) => { b.level = null })
    if (/^\/v1\/companies\/[^/]+\/multiples-history$/.test(p)) return patchJson(route, (b) => { b.points = []; b.fiscal_years = [] })
    if (/^\/v1\/companies\/[^/]+\/analysis\/fair-value-history$/.test(p)) return patchJson(route, (b) => { b.stored_prices = null })
    if (/^\/v1\/companies\/[^/]+\/valuation\/workbench$/.test(p)) {
      // the workbench has no switch for stored prices: drop the price it reports (the recording shows only the
      // forecast model, which uses no prices)
      return patchJson(route, (b) => { b.price = null })
    }
    if (/^\/v1\/companies\/[^/]+\/analysis\/(dcf|reverse-dcf)$/.test(p)) {
      if (req.method() === 'GET') {
        if (!url.searchParams.has('price') && !url.searchParams.has('use_market')) url.searchParams.set('use_market', 'false')
        return route.continue({ url: url.toString() })
      }
      const body = req.postDataJSON?.() ?? {}
      if (body && typeof body === 'object' && body.price == null && body.use_market == null) body.use_market = false
      return route.continue({ postData: JSON.stringify(body), headers: { ...req.headers(), 'content-type': 'application/json' } })
    }
    return route.continue()
  })
}

// the app's manual price input: a fictitious, round price per share, labelled by the app as entered by the user
export const MANUAL_PRICE = 100
