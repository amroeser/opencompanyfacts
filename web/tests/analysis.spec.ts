import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

test.describe('Analysis tab (DCF + cash-flow quality)', () => {
  test('renders charts, result and trace for ASML', async ({ page }, info) => {
    await page.goto('/companies/asml-holding-n-v/analysis')
    await expect(page.getByRole('heading', { name: 'Valuation and cash-flow quality' })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByRole('heading', { name: 'From cash flows to equity value' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Free cash flow to the firm' })).toBeVisible()
    await expect(page.getByRole('heading', { name: /Sensitivity/ })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Valuation ranges' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Profit and operating cash flow' })).toBeVisible()
    await page.waitForLoadState('networkidle')
    await page.screenshot({ path: `test-results/screens/S03f-analysis-${info.project.name}.png`, fullPage: true })
  })

  test('assumptions are in the URL and change the result', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v/analysis?wacc=0.12')
    // scoped to the DCF section: the fair value chart above has its own live region
    const hero = page.locator('section[aria-labelledby="dcf-h"] [aria-live="polite"]').first()
    await expect(hero).toBeVisible({ timeout: 20_000 })
    const high = await hero.innerText()
    await page.goto('/companies/asml-holding-n-v/analysis?wacc=0.07')
    await expect(hero).not.toHaveText(high, { timeout: 20_000 })
    await page.locator('section[aria-labelledby="dcf-h"]').getByRole('radio', { name: 'Bear' }).click()
    await expect(page).toHaveURL(/s=bear/)
  })

  test('a moved slider keeps its value after the result recalculates', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v/analysis')
    const slider = page.locator('#a-g')
    await expect(slider).toBeVisible({ timeout: 20_000 })
    await slider.fill('0.25')
    await expect(page).toHaveURL(/[?&]g=0\.25/, { timeout: 10_000 })
    await page.waitForLoadState('networkidle')
    await expect(slider).toHaveValue('0.25')
    await expect(page.locator('output[for="a-g"]')).toContainText('25')
  })

  test('company without debt data shows the net-debt note', async ({ page }) => {
    await page.goto('/companies/siemens-aktiengesellschaft/analysis')
    await expect(page.locator('section[aria-labelledby="dcf-h"]').getByText(/net debt is unknown/i).first()).toBeVisible({ timeout: 20_000 })
  })

  test('no WCAG 2.2 AA violations', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v/analysis')
    await expect(page.getByRole('heading', { name: 'Valuation ranges' })).toBeVisible({ timeout: 20_000 })
    await page.waitForLoadState('networkidle')
    const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    const summary = r.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length}× ${v.help}\n  ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join('\n  ')}`)
    expect(summary, summary.join('\n')).toEqual([])
  })
})
