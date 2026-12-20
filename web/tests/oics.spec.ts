import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test.describe('OICS', () => {
  test('taxonomy page: tree, search, node panel, axe AA', async ({ page }) => {
    await page.goto('/oics')
    await expect(page.getByRole('heading', { level: 1, name: /OICS/ })).toBeVisible()
    await expect(page.getByRole('list', { name: 'OICS sectors' })).toBeVisible({ timeout: 15_000 })
    await page.getByLabel('Search the taxonomy').fill('semiconductor')
    await expect(page).toHaveURL(/q=semiconductor/)
    await page.goto('/oics?code=TC.SC')
    await expect(page.getByRole('heading', { level: 2, name: /Semiconductors/ })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText(/licensed under CC BY 4.0/)).toBeVisible()
    const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(', ')}`)).toEqual([])
  })

  test('company identity shows the OICS class with a link', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v')
    await page.waitForLoadState('networkidle')
    await page.getByText('Profile & identifiers').click // the identity block is collapsed by default
    const link = page.getByRole('link', { name: /Semiconductors|Chipmaking Equipment/ }).first() // class or its group, depending on the rule that classified ASML
    await expect(link).toBeVisible({ timeout: 15_000 })
    await expect(link).toHaveAttribute('href', /\/oics\?code=TC\.SC/)
  })

  test('directory has an OICS filter that updates the URL', async ({ page }) => {
    await page.goto('/companies')
    const select = page.getByLabel('OICS industry')
    await expect(select).toBeVisible({ timeout: 15_000 })
    await expect(select.locator('option[value="TC"]')).toHaveCount(1, { timeout: 15_000 })
    await select.selectOption('TC')
    await expect(page).toHaveURL(/oics=TC/)
  })
})
