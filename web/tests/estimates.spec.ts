import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Market view > Consensus (licensed). The empty state uses the real API (no provider is configured on test
// instances). The filled state intercepts the estimates request with a payload shaped like the fake provider's,
// because the running API's provider setting cannot be changed from a browser test.
const FAKE = {
  company_id: 'x', provider: 'fake', instrument: 'DE0007164600',
  consensus: [
    { metric: 'eps', fiscal_period: 'FY2026', period_end: '2026-12-31', mean: 6.4, median: 6.45, high: 6.9, low: 5.8, n: 24, currency: 'EUR', as_of: '2026-11-05' },
    { metric: 'revenue', fiscal_period: 'FY2026', period_end: '2026-12-31', mean: 36.9e9, median: null, high: 37.6e9, low: 36.1e9, n: 23, currency: 'EUR', as_of: '2026-11-05' },
  ],
  ratings: { strong_buy: 9, buy: 12, hold: 6, sell: 1, strong_sell: 0, mean: 1.96, label: 'Buy', as_of: '2026-11-05' },
  price_target: { mean: 281.5, median: 285, high: 320, low: 210, n: 27, currency: 'EUR', as_of: '2026-11-05' },
  notes: ['Fake provider: invented numbers for tests.'], fetched_at: '2026-11-08T22:00:00+00:00', cached: false,
  attribution: 'Source: Fake provider (tests only), licensed to this instance. Not redistributed.',
  licence: 'Licensed to this instance. Shown here only; never exported or redistributed.',
}

test.describe('Market view: licensed consensus', () => {
  test('empty state points to the data-source settings', async ({ page }) => {
    await page.goto('/companies/sap-se/market')
    const panel = page.locator('section[aria-labelledby="h-consensus"]')
    await expect(panel.getByRole('heading', { name: 'Consensus (licensed)' })).toBeVisible({ timeout: 20_000 })
    await expect(panel.getByText('No analyst data connected')).toBeVisible()
    await expect(panel.getByRole('link', { name: /Data sources & API keys/ })).toHaveAttribute('href', '/settings/data-sources')
    const axe = await new AxeBuilder({ page }).include('main').withTags(['wcag2a', 'wcag2aa', 'wcag22aa']).analyze()
    expect(axe.violations).toEqual([])
  })

  test('filled state shows values with the provider attribution', async ({ page }) => {
    await page.route('**/v1/companies/*/estimates', (route) => route.fulfill({ json: FAKE }))
    await page.goto('/companies/sap-se/market')
    const panel = page.locator('section[aria-labelledby="h-consensus"]')
    await expect(panel.getByText('281.50 EUR')).toBeVisible({ timeout: 20_000 })
    await expect(panel.getByText('Buy', { exact: true })).toBeVisible()
    await expect(panel.getByRole('cell', { name: '36.90 bn' })).toBeVisible()
    await expect(panel.getByTestId('estimates-attribution')).toContainText('licensed to this instance')
    await expect(panel.getByRole('img', { name: /Strong buy 9/ })).toBeVisible()
    const axe = await new AxeBuilder({ page }).include('main').withTags(['wcag2a', 'wcag2aa', 'wcag22aa']).analyze()
    expect(axe.violations).toEqual([])
  })

  test('the company navigation links to Market view', async ({ page }) => {
    await page.goto('/companies/sap-se/decision')
    await page.getByRole('link', { name: 'Market view' }).first().click()
    await expect(page).toHaveURL(/\/companies\/sap-se\/market/)
  })
})
