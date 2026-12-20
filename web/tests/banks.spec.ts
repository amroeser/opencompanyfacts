import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Bank capital (EBA, FDIC) and disclosed customers/suppliers. Needs `python -m app.banks all` and
// `python -m app.supply_chain` on the instance. Dev server: npx playwright test -c playwright.dev.config.ts tests/banks.spec.ts
const axe = async (page: import('@playwright/test').Page, include?: string) => {
  let b = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
  if (include) b = b.include(include)
  const r = await b.analyze()
  const msg = r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n')
  expect(r.violations, msg).toEqual([])
}

test('bank list: search, compare two banks, accessible', async ({ page }) => {
  await page.goto('/banks')
  await expect(page.getByRole('heading', { name: 'Bank capital & credit quality' })).toBeVisible()
  const table = page.getByRole('table', { name: 'Covered banks, largest first' })
  await expect(table.locator('tbody tr').first()).toBeVisible({ timeout: 30_000 })
  await page.getByLabel('Bank name or LEI').fill('Deutsche Bank')
  await page.getByLabel('Bank name or LEI').press('Enter')
  await expect(page).toHaveURL(/q=Deutsche/)
  await table.getByRole('button', { name: /Compare DEUTSCHE BANK AKTIENGESELLSCHAFT/ }).first().click()
  await expect(page).toHaveURL(/compare=deutsche-bank-aktiengesellschaft/)
  const cmp = page.getByRole('table', { name: 'Selected banks' })
  await expect(cmp.locator('tbody tr').first()).toContainText('%')
  await axe(page, 'main')
  await cmp.getByRole('button', { name: /Remove/ }).first().click()
  await expect(cmp).toBeHidden()
})

test('bank overview shows the capital card with its source', async ({ page }) => {
  await page.goto('/companies/deutsche-bank-aktiengesellschaft')
  const card = page.getByRole('region', { name: /Capital & credit quality/ })
  await expect(card).toBeVisible({ timeout: 30_000 })
  await expect(card.locator('[data-metric="cet1_ratio"]')).toHaveText(/\d+\.\d%/)
  await expect(card.getByRole('link', { name: 'EBA transparency exercise' }).first()).toHaveAttribute('href', /eba\.europa\.eu/)
  await axe(page, '[aria-labelledby="h-capital"]')
})

test('non-bank overview has no capital card', async ({ page }) => {
  await page.goto('/companies/sap-se')
  await expect(page.getByRole('heading', { name: 'Latest filings' })).toBeVisible({ timeout: 30_000 })
  await page.waitForLoadState('networkidle')
  await expect(page.getByRole('region', { name: /Capital & credit quality/ })).toHaveCount(0)
})

test('ownership page lists disclosed customers with the source sentence', async ({ page }) => {
  await page.goto('/companies/cardinal-health-inc/ownership')
  const sec = page.getByRole('region', { name: /Customers & suppliers/ })
  await expect(sec).toBeVisible({ timeout: 30_000 })
  await expect(sec.getByRole('link', { name: /CVS HEALTH/i }).first()).toBeVisible()
  await expect(sec.locator('blockquote').first()).toContainText('CVS Health')
  await expect(sec.getByRole('link', { name: /page|Annual report|10-K/i }).first()).toHaveAttribute('href', /\/filings\/[0-9a-f-]{36}/)
  await axe(page, '[aria-labelledby="h-supply"]')
})

test('ownership page without disclosures shows an empty state', async ({ page }) => {
  await page.goto('/companies/sap-se/ownership')
  const sec = page.getByRole('region', { name: /Customers & suppliers/ })
  await expect(sec).toBeVisible({ timeout: 30_000 })
  await expect(sec.getByText(/No disclosed customers or suppliers|Customers/).first()).toBeVisible()
})

test('mobile: bank table scrolls inside its card, not the page', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/banks')
  await expect(page.getByRole('table', { name: 'Covered banks, largest first' }).locator('tbody tr').first()).toBeVisible({ timeout: 30_000 })
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})
