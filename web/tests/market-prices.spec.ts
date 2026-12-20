import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Stored prices in the Analysis tab and the pending-figures notice.
// Run: npx playwright test -c playwright.dev.config.ts tests/market-prices.spec.ts --workers=1
const API = process.env.API_URL ?? 'http://localhost:8765'

test('analysis compares the model with the latest stored close automatically', async ({ page, request }) => {
  const dcf = await request.get(`${API}/v1/companies/asml-holding-n-v/analysis/dcf`)
  const body = await dcf.json()
  test.skip(!body.market?.price, 'no stored prices in this instance')
  await page.goto('/companies/asml-holding-n-v/analysis')
  const panel = page.getByTestId('market-comparison')
  await expect(panel).toBeVisible({ timeout: 30_000 })
  await expect(panel.getByText('Upside / downside')).toBeVisible()
  await expect(panel).toContainText('Latest stored close')
  // the fair value block uses the same price without a click, and the reverse DCF runs
  await expect(page.getByTestId('fv-price-note')).toContainText('Compared with the latest stored close', { timeout: 30_000 })
  await expect(page.getByRole('heading', { name: 'What the price implies' })).toBeVisible()
  const a11y = await new AxeBuilder({ page }).include('[data-testid="market-comparison"]').analyze()
  expect(a11y.violations).toEqual([])
})

test('a user price overrides the stored price', async ({ page }) => {
  await page.goto('/companies/asml-holding-n-v/analysis?p=100')
  const panel = page.getByTestId('market-comparison')
  await expect(panel).toBeVisible({ timeout: 30_000 })
  await expect(panel).toContainText('Price entered by you')
})

test('financials explain a queued XBRL report and move it forward', async ({ page, request }) => {
  const slug = process.env.QUEUED_SLUG ?? 'company-32826820'
  const s = await (await request.get(`${API}/v1/companies/${slug}/data-status`)).json()
  test.skip(!['queued', 'running', 'failed'].includes(s.state), 'company no longer pending')
  const bump = page.waitForResponse((r) => r.url().includes('/data-status/prioritise'), { timeout: 30_000 })
  await page.goto(`/companies/${slug}/financials`)
  const note = page.getByTestId('data-pending')
  await expect(note).toBeVisible({ timeout: 30_000 })
  await expect(note).toContainText(/on the way|could not be processed/)
  await bump
  const a11y = await new AxeBuilder({ page }).include('[data-testid="data-pending"]').analyze()
  expect(a11y.violations).toEqual([])
})
