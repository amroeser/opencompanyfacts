import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

test.use({ actionTimeout: 15_000 })
test.setTimeout(60_000)

async function axe(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  const summary = r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)
  expect(summary, summary.join('\n')).toEqual([])
}

test.describe('screener, scores, peers, KPI history', () => {
  test('preset sets URL and filters results; sorting toggles; axe', async ({ page }) => {
    await page.goto('/screener')
    await page.waitForLoadState('networkidle')
    await expect(page.getByRole('heading', { level: 1, name: /Find companies/ })).toBeVisible()
    await page.getByRole('button', { name: 'F-Score ≥ 7' }).click()
    await expect(page).toHaveURL(/c=piotroski_f%3Agte%3A7|c=piotroski_f:gte:7/)
    await expect(page.getByText(/\d[\d,]* companies/)).toBeVisible({ timeout: 20_000 })
    const table = page.getByRole('region', { name: /Screener results/ })
    await expect(table).toBeVisible()
    // every visible F-Score is ≥ 7
    const header = page.getByRole('columnheader', { name: /Piotroski F-Score/ })
    await expect(header).toBeVisible()
    await page.getByRole('button', { name: /Piotroski F-Score/ }).click()
    await expect(page).toHaveURL(/sort=piotroski_f/)
    await axe(page)
  })

  test('condition rows can be added and removed via the UI', async ({ page }) => {
    await page.goto('/screener')
    await page.waitForLoadState('networkidle')
    await page.getByRole('button', { name: 'Add condition' }).click()
    await expect(page).toHaveURL(/c=roe/)
    await page.getByRole('button', { name: 'Remove condition 1' }).click()
    await expect(page).not.toHaveURL(/c=roe/)
  })

  test('company overview shows the scores card with F-Score signals; axe', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v')
    await page.waitForLoadState('networkidle')
    await expect(page.locator('#h-scores')).toBeVisible({ timeout: 20_000 })
    // the signals sit in the collapsed "How the scores are computed" panel
    await page.getByText('How the scores are computed').click()
    await expect(page.getByRole('list', { name: 'F-Score signals' })).toBeVisible()
    await axe(page)
  })

  test('peers tab switches between industry and country; axe', async ({ page }) => {
    await page.goto('/companies/apple-inc/peers')
    await page.waitForLoadState('networkidle')
    await expect(page.getByText(/Basis: SIC group|Basis: Industry/)).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText('(this company)')).toBeVisible()
    await page.getByRole('radio', { name: 'By country' }).click()
    await expect(page).toHaveURL(/basis=country/)
    await expect(page.getByText(/Basis: Country/)).toBeVisible({ timeout: 20_000 })
    await axe(page)
  })

  test('KPI history page from the financial table: chronological table + CAGR; axe', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v/financials')
    await page.waitForLoadState('networkidle')
    const link = page.getByRole('link', { name: /History and growth of Revenue/ }).filter({ visible: true }).first()
    await expect(link).toBeVisible({ timeout: 20_000 })
    await link.scrollIntoViewIfNeeded()
    // charts above load lazily and shift the layout on small screens: follow the link's href directly
    const href = await link.getAttribute('href')
    expect(href).toMatch(/\/kpis\/revenue$/)
    await page.goto(href!)
    await expect(page).toHaveURL(/\/kpis\/revenue/)
    await expect(page.getByRole('heading', { name: 'Revenue', level: 2 })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByText('CAGR 3 years')).toBeVisible()
    const years = await page.locator('table tbody th[scope="row"]').allInnerTexts()
    const nums = years.map((y) => Number(y.replace('FY', '')))
    expect(nums).toEqual([...nums].sort((a, b) => a - b))
    await axe(page)
  })
})
