import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test.describe('company news', () => {
  test.use({ actionTimeout: 15_000 })

  test('News tab lists headlines that open in a new tab, plus regulatory announcements', async ({ page }) => {
    await page.goto('/companies/nokia-oyj/news')
    await expect(page.getByRole('heading', { name: /News about Nokia/i })).toBeVisible({ timeout: 15_000 })
    const links = page.locator('ul a[target="_blank"]')
    await expect(links.first()).toBeVisible({ timeout: 15_000 })
    await expect(links.first()).toHaveAttribute('rel', /noopener/)
    await expect(links.first()).toHaveAttribute('rel', /noreferrer/)
    await expect(links.first()).toContainText(/opens the original article in a new tab/i)
    await expect(page.getByRole('heading', { name: 'Regulatory announcements' })).toBeVisible()
    await expect(page.getByText(/GDELT Project/).first()).toBeVisible()
  })

  test('News tab is reachable from the company tabs and marked current', async ({ page }) => {
    test.skip(test.info().project.name.startsWith('mobile'), 'desktop section nav; on phones it is a select, covered in company-ia.spec')
    await page.goto('/companies/nokia-oyj')
    // News is a page of the Documents section (pill navigation)
    await page.getByRole('navigation', { name: 'Company sections' }).getByRole('link', { name: /^Documents/ }).click()
    const tab = page.getByRole('navigation', { name: 'Documents pages' }).getByRole('link', { name: 'News' })
    await tab.click()
    await expect(page).toHaveURL(/\/companies\/nokia-oyj\/news$/)
    await expect(tab).toHaveAttribute('aria-current', 'page')
  })

  test('Overview shows the latest news card when there is news', async ({ page }) => {
    await page.goto('/companies/nokia-oyj')
    await expect(page.getByRole('heading', { name: 'News', exact: true })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('link', { name: /All news/ })).toBeVisible()
  })

  test('News tab has no WCAG 2.2 AA violations', async ({ page }) => {
    await page.goto('/companies/nokia-oyj/news')
    await expect(page.locator('ul a[target="_blank"]').first()).toBeVisible({ timeout: 15_000 })
    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    const summary = results.violations.map((v) => `${v.id}: ${v.nodes.length}× ${v.help}`)
    expect(summary, summary.join('\n')).toEqual([])
  })
})
