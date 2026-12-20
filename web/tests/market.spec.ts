import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// ownership (13F + insiders), dividends, featured investors, calendar, macro.
// Run against the dev server: npx playwright test -c playwright.dev.config.ts tests/market.spec.ts
const axe = async (page: import('@playwright/test').Page) => {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  const msg = r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n')
  expect(r.violations, msg).toEqual([])
}

test('ownership tab: holders and insiders for Apple, filter via URL', async ({ page }) => {
  await page.goto('/companies/apple-inc/ownership')
  await expect(page.getByRole('heading', { name: 'Institutional holders' })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('table', { name: /Top institutional holders/ })).toBeVisible()
  await expect(page.getByRole('table', { name: /Insider transactions/ })).toBeVisible()
  await page.getByRole('button', { name: /^Sales/ }).click()
  await expect(page).toHaveURL(/code=S/)
  await axe(page)
})

test('ownership tab: non-US company shows an honest empty state', async ({ page }) => {
  await page.goto('/companies/siemens-aktiengesellschaft/ownership')
  await expect(page.getByText(/No 13F holdings|Top 25 by value/).first()).toBeVisible({ timeout: 20_000 })
})

test('dividends tab: history, yield from user price', async ({ page }) => {
  await page.goto('/companies/apple-inc/dividends')
  await expect(page.getByRole('table', { name: /Dividend history/ })).toBeVisible({ timeout: 20_000 })
  await page.getByLabel(/Share price/).fill('250')
  await expect(page.getByText(/%/).first()).toBeVisible()
  await axe(page)
})

test('featured investor portfolio with changes', async ({ page }) => {
  await page.goto('/managers')
  await expect(page.getByRole('heading', { name: 'Featured investors' })).toBeVisible()
  await page.goto('/managers/0001067983')
  await expect(page.getByRole('table', { name: /Portfolio positions/ })).toBeVisible({ timeout: 20_000 })
  await axe(page)
})

test('calendar: estimates grouped by day, country filter in URL', async ({ page }) => {
  await page.goto('/calendar')
  await expect(page.getByRole('heading', { name: 'Reporting calendar' })).toBeVisible()
  await expect(page.getByText(/expected/).first()).toBeVisible({ timeout: 20_000 })
  await page.getByLabel('Country (ISO code)').fill('DE')
  await expect(page).toHaveURL(/country=DE/)
  await axe(page)
})

// The macro dashboard was rebuilt (country pages, comparison); its tests live in macro.spec.ts.
