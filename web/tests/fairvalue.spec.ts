import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Fair value chart. Run against the dev server: npx playwright test -c playwright.dev.config.ts tests/fairvalue.spec.ts
const URL = '/companies/asml-holding-n-v/analysis'

test.describe('fair value over time', () => {
  test('renders history, band and assumption handles', async ({ page }) => {
    await page.goto(URL)
    const section = page.locator('section[aria-labelledby="fv-h"]')
    await expect(section.getByRole('heading', { name: 'Fair value over time' })).toBeVisible({ timeout: 20_000 })
    await expect(section.locator('svg title').first()).toHaveText(/Fair value per share over time/)
    await expect(section.getByRole('slider', { name: 'Terminal growth' })).toBeVisible()
    await expect(section.getByRole('slider', { name: 'Target margin' })).toBeVisible()
  })

  test('keyboard on a handle changes terminal growth in the URL and recomputes the history', async ({ page }) => {
    await page.goto(URL)
    // desktop: in-chart handle (aria-valuenow); small screens: native range input (value) — same state
    const handle = page.locator('section[aria-labelledby="fv-h"]').getByRole('slider', { name: 'Terminal growth' }).filter({ visible: true }).first()
    await expect(handle).toBeVisible({ timeout: 20_000 })
    const value = async () => Number((await handle.getAttribute('aria-valuenow')) ?? (await handle.inputValue()))
    const before = await value()
    await handle.focus()
    const refetch = page.waitForResponse((r) => r.url().includes('fair-value-history') && r.url().includes('terminal_growth='), { timeout: 15_000 })
    for (let i = 0; i < 5; i++) await page.keyboard.press('ArrowUp')
    await refetch
    await expect(page).toHaveURL(/[?&]tg=0\.0[0-9]+/)
    expect(await value()).toBeGreaterThan(before)
  })

  test('crosshair works with the keyboard and announces the point', async ({ page }) => {
    await page.goto(URL)
    const hit = page.getByRole('button', { name: /Chart points/ })
    await expect(hit).toBeVisible({ timeout: 20_000 })
    await hit.focus()
    await page.keyboard.press('ArrowRight')
    await expect(page.locator('section[aria-labelledby="fv-h"] [aria-live="polite"]').filter({ hasText: /Fiscal year \d{4}/ })).toHaveCount(1)
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog', { name: 'Valuation details' })).toBeVisible()
    await expect(page.getByRole('dialog', { name: 'Valuation details' }).getByRole('link')).toHaveAttribute('href', /\/filings\//)
  })

  test('a price shows the margin of safety and the implied growth', async ({ page }) => {
    await page.goto(URL)
    await page.getByLabel(/Price per share/).fill('640')
    await page.getByRole('button', { name: 'Compare' }).click()
    await expect(page).toHaveURL(/[?&]p=640/)
    await expect(page.getByText(/above the fair value|below the fair value/)).toBeVisible({ timeout: 15_000 })
    await expect(page.getByText(/starting revenue growth for \d+ years/)).toBeVisible({ timeout: 15_000 })
  })

  test('pasted prices are parsed and plotted; data table and zoom presets work', async ({ page }) => {
    await page.goto(URL)
    await page.getByText('Paste a price history (date,price)').click()
    await page.getByLabel('Price history as CSV').fill('2023-06-30,560\n2024-06-28,880\n2025-06-30,610')
    await expect(page.getByText('3 prices plotted as a dotted line.')).toBeVisible()
    await page.locator('section[aria-labelledby="fv-h"]').getByText('Show data').click()
    await expect(page.getByRole('region', { name: /Fair value history data/ })).toBeVisible()
    const three = page.getByRole('button', { name: 'Last 3 years' })
    await three.click()
    await expect(three).toHaveAttribute('aria-pressed', 'true')
  })

  test('no WCAG 2.2 AA violations in the fair value section', async ({ page }) => {
    await page.goto(`${URL}?p=640`)
    await expect(page.getByText(/starting revenue growth|cannot reach/)).toBeVisible({ timeout: 20_000 })
    const r = await new AxeBuilder({ page })
      .include('section[aria-labelledby="fv-h"]')
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
      .analyze()
    expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
  })
})

test('reverse DCF is not requested when the model has no value per share', async ({ page }) => {
  // Airbus (no share count in the standardised figures) and Siemens (net debt unknown) used to send a request that
  // could only fail with 422 and showed the error in red
  const calls: string[] = []
  page.on('request', (r) => { if (r.url().includes('/analysis/reverse-dcf')) calls.push(r.url()) })
  await page.goto('/companies/airbus-se/analysis')
  await expect(page.getByRole('heading', { name: 'What the price implies' })).toBeVisible({ timeout: 30_000 })
  const msg = page.getByText(/^(No share count is reported, so a price per share cannot be compared|Net debt is unknown for this company, so a share price)/)
  const shown = await msg.waitFor({ state: 'visible', timeout: 15_000 }).then(() => true, () => false)
  test.skip(!shown, 'the model ends in a value per share for this company now')
  await page.waitForLoadState('networkidle')
  expect(calls).toEqual([])
})
