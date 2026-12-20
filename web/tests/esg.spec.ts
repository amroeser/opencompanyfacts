import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test('sustainability panel shows values with sources and passes axe', async ({ page }) => {
  await page.goto('/companies/asml-holding-n-v/financials')
  const region = page.getByRole('region', { name: /Sustainability figures/ })
  await expect(region).toBeVisible({ timeout: 20_000 })
  await expect(region.getByRole('rowheader', { name: 'Gross Scope 1 GHG emissions' })).toBeVisible()
  await expect(region.getByRole('link', { name: /Report table|XBRL tag/ }).first()).toHaveAttribute('href', /\/filings\/[0-9a-f-]{36}/)
  const res = await new AxeBuilder({ page }).include('[aria-label^="Sustainability figures"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  expect(res.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])
})

test('no sustainability panel for a company without ESG values', async ({ page }) => {
  await page.goto('/companies/siemens-aktiengesellschaft/financials')
  await expect(page.locator('table').first()).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('region', { name: /Sustainability figures/ })).toHaveCount(0)
})
