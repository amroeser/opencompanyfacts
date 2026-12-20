import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

//: explain this number, glossary hints, freshness badge, multiples history,
// index bulk downloads. Run against the dev server: npx playwright test -c playwright.dev.config.ts tests/trust.spec.ts
const axe = async (page: import('@playwright/test').Page, include?: string) => {
  let b = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
  if (include) b = b.include(include)
  await page.waitForTimeout(400) // let the popover fade-in finish: mid-animation colours are blended
  const r = await b.analyze()
  const msg = r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n')
  expect(r.violations, msg).toEqual([])
}

test('overview figure explains itself: formula, inputs and source filing', async ({ page }) => {
  await page.goto('/companies/sap-se')
  const btn = page.getByRole('button', { name: /Operating margin FY\d{4}, explain this number/ })
  await expect(btn).toBeVisible({ timeout: 30_000 })
  await btn.click()
  const pop = page.getByRole('dialog')
  await expect(pop.getByText('operating_income / revenue')).toBeVisible()
  await expect(pop.getByRole('table', { name: 'Inputs' }).locator('tbody tr')).toHaveCount(2)
  await expect(pop.getByRole('link').first()).toHaveAttribute('href', /\/filings\/[0-9a-f-]{36}/)
  await axe(page, '[role="dialog"]')
  await page.keyboard.press('Escape')
  await expect(pop).toBeHidden()
  await expect(btn).toBeFocused()
})

test('glossary hint switches between English and German', async ({ page }) => {
  await page.goto('/companies/sap-se')
  const hint = page.getByTestId('glossary-equity_ratio')
  await expect(hint).toBeVisible({ timeout: 30_000 })
  await hint.click()
  const pop = page.getByRole('dialog')
  await pop.getByRole('button', { name: 'de' }).click()
  await expect(pop.getByText('Eigenkapitalquote')).toBeVisible()
  await pop.getByRole('button', { name: 'en' }).click()
  await expect(pop.getByText('Equity ratio', { exact: true })).toBeVisible()
})

test('ratios table: every value opens its trace with a prior-year input for averages', async ({ page }) => {
  await page.goto('/companies/sap-se/financials')
  const roe = page.locator('[data-testid^="explain-roe-"]').last()
  await roe.scrollIntoViewIfNeeded({ timeout: 30_000 })
  await roe.click()
  const pop = page.getByRole('dialog')
  await expect(pop.getByText(/average equity_parent/)).toBeVisible()
  await expect(pop.getByRole('table', { name: 'Inputs' }).getByText(/^FY\d{4}$/).first()).toBeVisible()
})

test('freshness badge shows as-of date and opens the details', async ({ page }) => {
  await page.goto('/companies/sap-se')
  const badge = page.getByTestId('freshness-badge')
  await expect(badge).toHaveText(/Figures as of \d{4}-\d{2}-\d{2}/, { timeout: 30_000 })
  await badge.focus()
  await page.keyboard.press('Enter')
  const pop = page.getByRole('dialog')
  await expect(pop.getByText('How current is this page?')).toBeVisible()
  await expect(pop.getByText(/after the fiscal year end/)).toBeVisible()
  await axe(page, '[role="dialog"]')
})

test('multiples history: chart with toggle, or an honest empty state', async ({ page }) => {
  await page.goto('/companies/sap-se/analysis')
  const sec = page.getByTestId('multiples-history')
  await sec.scrollIntoViewIfNeeded({ timeout: 30_000 })
  await expect(sec.getByRole('heading', { name: 'Multiples over time' })).toBeVisible()
  const empty = sec.getByTestId('multiples-empty')
  if (await empty.isVisible().catch(() => false)) {
    await expect(empty).toContainText(/price|figures|split|overlap/i)
    return
  }
  await sec.getByRole('radio', { name: 'EV/EBITDA' }).click()
  await expect(sec.getByText('EV/EBITDA per week')).toBeVisible()
  await expect(sec.getByText(/never exported/)).toBeVisible()
})

test('index page offers the bulk download with licence rules', async ({ page }) => {
  await page.goto('/indices/DAX')
  const sec = page.getByTestId('index-bulk')
  await sec.scrollIntoViewIfNeeded({ timeout: 30_000 })
  await expect(sec.getByRole('heading', { name: 'Download annual reports' })).toBeVisible()
  await expect(sec.getByTestId('bulk-manifest')).toHaveAttribute('href', /reports\?fiscal_year=\d{4}.*format=csv/)
  await expect(sec.getByText(/Never included: share prices/)).toBeVisible()
  await expect(sec.getByLabel('Fiscal year')).toBeVisible()
  await axe(page, '[data-testid="index-bulk"]')
})

test('financials and analysis pages with the new controls have no AA violations', async ({ page }) => {
  await page.goto('/companies/sap-se/financials')
  await page.locator('[data-testid^="explain-roe-"]').last().scrollIntoViewIfNeeded({ timeout: 30_000 })
  await axe(page, 'main')
  await page.goto('/companies/sap-se/analysis')
  await page.getByTestId('multiples-history').scrollIntoViewIfNeeded({ timeout: 30_000 })
  await axe(page, '[data-testid="multiples-history"]')
})

test('390px: explain popover and freshness badge stay inside the viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/companies/sap-se')
  const btn = page.getByRole('button', { name: /Operating margin FY\d{4}, explain this number/ })
  await btn.scrollIntoViewIfNeeded({ timeout: 30_000 })
  await btn.click()
  const box = await page.getByRole('dialog').boundingBox()
  expect(box && box.x >= 0 && box.x + box.width <= 390).toBeTruthy()
  const scrollW = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(scrollW).toBeLessThanOrEqual(390)
})
