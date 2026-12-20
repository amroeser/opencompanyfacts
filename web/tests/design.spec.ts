import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test.describe('design system page', () => {
  test('has no WCAG 2.2 AA violations', async ({ page }) => {
    await page.goto('/design')
    await page.waitForLoadState('networkidle')
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
      .analyze()
    const summary = results.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length}× ${v.help}\n  ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join('\n  ')}`)
    expect(summary, summary.join('\n')).toEqual([])
  })

  test('does not scroll horizontally', async ({ page }) => {
    await page.goto('/design')
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(overflow).toBeLessThanOrEqual(0)
  })

  test('screenshot', async ({ page }, info) => {
    await page.goto('/design')
    await page.waitForLoadState('networkidle')
    await page.screenshot({ path: `test-results/screens/design-${info.project.name}.png`, fullPage: true })
  })

  test('keyboard: combobox opens and arrow keys move', async ({ page }) => {
    await page.goto('/design')
    const input = page.getByRole('combobox', { name: 'Search companies' }).first()
    await input.focus()
    await expect(page.getByRole('option').first()).toBeVisible()
    await page.keyboard.press('ArrowDown')
    await expect(page.locator('[cmdk-item][data-selected="true"]').first()).toBeVisible()
  })
})
