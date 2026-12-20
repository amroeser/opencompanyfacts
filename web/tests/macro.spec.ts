import AxeBuilder from '@axe-core/playwright'
import { expect as baseExpect, test } from '@playwright/test'

const expect = baseExpect.configure({ timeout: 45_000 }) // the shared dev machine is often under heavy load

// macro overview, comparison, country dashboard. Needs data from `python -m app.macro`.
// MC_API=http://127.0.0.1:8767 sends API calls to a private, non-reloading API instance (the shared :8765 reloads often).
test.use({ actionTimeout: 20_000 })
test.setTimeout(120_000)

test.beforeEach(async ({ page }) => {
  const alt = process.env.MC_API
  if (alt) await page.route(/^http:\/\/localhost:8765\//, (r) => r.continue({ url: r.request().url().replace('http://localhost:8765', alt) }))
})

async function axe(page: import('@playwright/test').Page) {
  const res = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze()
  expect(res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

test('overview: comparison chart, legend, data table, CSV link, country table', async ({ page }) => {
  await page.goto('/macro?indicator=cpi_yoy&countries=EA,US,JP')
  await expect(page.getByRole('heading', { level: 1, name: 'Macro' })).toBeVisible()
  const fig = page.locator('figure').filter({ has: page.getByText(/Consumer prices, annual rate/) }).first()
  await expect(fig.getByRole('img')).toBeVisible()
  await expect(fig.getByRole('list', { name: 'Legend' }).getByRole('listitem')).toHaveCount(3)
  // keyboard crosshair names every series
  await fig.getByRole('img').focus()
  await page.keyboard.press('End')
  await expect(fig.getByRole('status')).toContainText('Japan')
  await fig.getByRole('button', { name: 'Show data' }).click()
  await expect(fig.getByRole('table')).toBeVisible()
  await expect(fig.getByRole('columnheader', { name: 'United States' })).toBeVisible()
  const csv = page.getByRole('link', { name: /Download CSV/ })
  await expect(csv).toHaveAttribute('href', /\/v1\/macro\/compare\?indicator=cpi_yoy&countries=EA%2CUS%2CJP&format=csv/)
  await expect(page.getByRole('link', { name: 'Germany', exact: true })).toBeVisible()
  await axe(page)
})

test('comparison keeps colours when a country is removed', async ({ page }) => {
  await page.goto('/macro?indicator=gdp_growth_y&countries=DE,FR,US')
  await page.getByRole('button', { name: 'Remove France' }).click()
  await expect(page).toHaveURL(/countries=DE%2C_%2CUS|countries=DE,_,US/)
  await page.getByLabel('Add a country').selectOption('JP')
  await expect(page).toHaveURL(/countries=DE%2CJP%2CUS|countries=DE,JP,US/)
})

test('country page: tiles, charts with sources, source switch, CSV', async ({ page }) => {
  await page.goto('/macro/DE')
  await expect(page.getByRole('heading', { level: 1, name: 'Germany' })).toBeVisible()
  await expect(page.getByRole('navigation', { name: 'Breadcrumb' }).getByRole('link', { name: 'Macro' })).toBeVisible()
  await expect(page.getByRole('link', { name: 'Consumer prices, annual rate', exact: true })).toBeVisible()
  const card = page.locator('#ind-cpi_yoy')
  await expect(card.getByText(/Eurostat/).first()).toBeVisible()
  const imf = await card.getByLabel('Source').locator('option', { hasText: 'IMF' }).first().getAttribute('value')
  await card.getByLabel('Source').selectOption(imf!)
  await expect(card.getByText(/International Monetary Fund/).first()).toBeVisible()
  await expect(card.getByRole('link', { name: 'CSV' })).toHaveAttribute('href', /format=csv/)
  await expect(page.getByRole('heading', { name: 'Policy rate and government bond yields' })).toBeVisible()
  await axe(page)
})

test('unknown country shows an empty state', async ({ page }) => {
  await page.goto('/macro/XX')
  await expect(page.getByText('No macro data for “XX”')).toBeVisible()
})

test('country page has no horizontal scroll on a phone', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/macro/US')
  await expect(page.getByRole('heading', { level: 1, name: 'United States' })).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})
