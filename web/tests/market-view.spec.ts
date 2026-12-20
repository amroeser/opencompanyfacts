import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Market view panels from open sources: consensus compiled by the company, net short positions, 13F holders.
// Runs against the dev API with consensus and short positions loaded (python -m app.consensus; python -m app.shorts).
const axe = async (page: import('@playwright/test').Page) => {
  const r = await new AxeBuilder({ page }).include('main').withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze()
  expect(r.violations, r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n')).toEqual([])
}

test.describe('Market view: open sources', () => {
  test('company-compiled consensus shows its source, date and the not-independent label', async ({ page }) => {
    await page.goto('/companies/deutsche-b-rse-aktiengesellschaft/market')
    const panel = page.locator('section[aria-labelledby="h-issuer-consensus"]')
    await expect(panel.getByRole('heading', { name: 'Consensus compiled by the company' })).toBeVisible({ timeout: 20_000 })
    const table = panel.getByRole('table', { name: /Key items/ })
    await expect(table.getByText('Revenue').first()).toBeVisible()
    await expect(panel.getByTestId('issuer-consensus-label')).toContainText('not independent')
    await expect(panel.getByRole('link', { name: 'Open the source file' })).toHaveAttribute('href', /deutsche-boerse\.com/)
    await panel.getByRole('button', { name: /Show all \d+ other items/ }).click()
    await expect(panel.getByRole('table', { name: /Other items/ })).toBeVisible()
    await axe(page)
  })

  test('company without a published consensus gets an empty state', async ({ page }) => {
    await page.goto('/companies/sap-se/market')
    const panel = page.locator('section[aria-labelledby="h-issuer-consensus"]')
    await expect(panel.getByText('No company-compiled consensus')).toBeVisible({ timeout: 20_000 })
  })

  test('short positions: chart, current holders and sources', async ({ page }) => {
    await page.goto('/companies/valeo/market')
    const panel = page.locator('section[aria-labelledby="h-shorts"]')
    await expect(panel.getByRole('heading', { name: 'Net short positions' })).toBeVisible({ timeout: 20_000 })
    await expect(panel.getByRole('table', { name: 'Current disclosed net short positions' }).locator('tbody tr').first()).toBeVisible()
    await expect(panel.getByText(/Licence Ouverte 2\.0/)).toBeVisible()
    await expect(panel.getByText('positions below are not published')).toBeVisible()
    await axe(page)
  })

  test('works at phone width without sideways scrolling', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto('/companies/valeo/market')
    await expect(page.locator('section[aria-labelledby="h-shorts"]').getByRole('heading', { name: 'Net short positions' })).toBeVisible({ timeout: 20_000 })
    await page.waitForLoadState('networkidle')
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(overflow).toBeLessThanOrEqual(1)
  })
})
