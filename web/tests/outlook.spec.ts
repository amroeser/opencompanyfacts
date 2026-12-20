import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Outlook section on the Analysis tab (company guidance from forecast reports and earnings releases).
// Needs the guidance sample loaded on the dev instance: python -m app.guidance.run --no-sec --company sap-se ...
test.describe('Outlook (company guidance)', () => {
  test('statements quote their sentence and link to the passage', async ({ page }) => {
    await page.goto('/companies/sap-se/analysis')
    const section = page.getByTestId('outlook')
    await expect(section.getByRole('heading', { name: 'Outlook' })).toBeVisible({ timeout: 20_000 })
    await expect(section.locator('blockquote').first()).toBeVisible()
    const link = section.getByRole('link', { name: /Annual report|annual financial report/i }).first()
    await expect(link).toHaveAttribute('href', /\/filings\/[0-9a-f-]{36}\?offset=\d+/)
    await expect(section.getByText(/Not analyst estimates/)).toBeVisible()
  })

  test('segments are hidden until asked for', async ({ page }) => {
    await page.goto('/companies/siemens-aktiengesellschaft/analysis')
    const section = page.getByTestId('outlook')
    await expect(section.getByRole('heading', { name: 'Outlook' })).toBeVisible({ timeout: 20_000 })
    await expect(section.getByText('Digital Industries', { exact: false })).toHaveCount(0)
    await section.getByRole('radio', { name: 'Group and segments' }).click()
    await expect(section.getByText(/Digital Industries/).first()).toBeVisible()
  })

  test('company without a forecast report shows the empty state', async ({ page }) => {
    await page.goto('/companies/rheinmetall-aktiengesellschaft/analysis')
    await expect(page.getByTestId('outlook').getByText('No outlook found')).toBeVisible({ timeout: 20_000 })
  })

  test('no WCAG 2.2 AA violations in the outlook section', async ({ page }) => {
    await page.goto('/companies/sap-se/analysis')
    await expect(page.getByTestId('outlook').getByRole('heading', { name: 'Outlook' })).toBeVisible({ timeout: 20_000 })
    const r = await new AxeBuilder({ page }).include('[data-testid="outlook"]').withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze()
    expect(r.violations).toEqual([])
  })
})
