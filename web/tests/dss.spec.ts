import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Decision support after Röser (2026). Dev server: npx playwright test -c playwright.dev.config.ts tests/dss.spec.ts
const URL = '/companies/mercedes-benz-group-ag/decision'

test.describe('risk profile questionnaire', () => {
  test('ten answers give the lower category and stay in the URL', async ({ page }) => {
    await page.goto('/profile')
    await expect(page.getByRole('heading', { name: 'Your risk profile' })).toBeVisible()
    const groups = page.locator('fieldset')
    await expect(groups).toHaveCount(10, { timeout: 15_000 })
    // tolerance: all "high" (5) -> 25 seeking; willingness: all "moderate" (3) -> 15 neutral => profile neutral
    for (let i = 0; i < 5; i++) await groups.nth(i).getByRole('radio').nth(2).check()
    for (let i = 5; i < 10; i++) await groups.nth(i).getByRole('radio').nth(1).check()
    await expect(page.getByTestId('profile-result')).toHaveText('Risk-neutral')
    await expect(page).toHaveURL(/t=hhhhh/)
    await expect(page).toHaveURL(/w=mmmmm/)
    const axe = await new AxeBuilder({ page }).analyze()
    expect(axe.violations).toEqual([])
  })
})

test.describe('decision support tab', () => {
  test('shows total, six categories, VaR chart and the disclaimer', async ({ page }) => {
    await page.goto(URL)
    // the pill link exists on desktop; on phones the section nav is a select (company-ia.spec)
    if (!test.info().project.name.startsWith('mobile')) await expect(page.getByRole('link', { name: 'Decision support' })).toBeVisible()
    await expect(page.getByTestId('dss-profile-chip')).toContainText('not investment advice')
    await expect(page.getByRole('img', { name: /Total score/ })).toBeVisible({ timeout: 60_000 })
    for (const k of ['fundamentals', 'risk', 'performance', 'hedging', 'sentiment', 'esg']) await expect(page.getByTestId(`dss-cat-${k}`)).toBeVisible()
    await expect(page.getByRole('heading', { name: /Value-at-Risk/ })).toBeVisible()
    await expect(page.getByText('Röser, A. M. (2026)')).toBeVisible()
    const axe = await new AxeBuilder({ page }).analyze()
    expect(axe.violations).toEqual([])
  })

  test('switching the profile changes the URL and the weights', async ({ page }) => {
    await page.goto(URL)
    await expect(page.getByRole('img', { name: /Total score/ })).toBeVisible({ timeout: 60_000 })
    const done = page.waitForResponse((r) => r.url().includes('decision-support?profile=averse'))
    await page.getByRole('radio', { name: 'Risk-averse' }).click()
    await done
    await expect(page).toHaveURL(/p=averse/)
    await expect(page.getByRole('img', { name: /risk-averse weights/ })).toBeVisible()
  })

  test('the VaR chart can be read with the keyboard', async ({ page }) => {
    await page.goto(URL)
    const chart = page.getByRole('img', { name: /Daily returns and 99% Value-at-Risk/ })
    await expect(chart).toBeVisible({ timeout: 60_000 })
    await chart.focus()
    await page.keyboard.press('ArrowLeft')
    await expect(page.getByRole('status').filter({ hasText: 'EGARCH VaR 99%' })).toBeVisible()
  })
})
