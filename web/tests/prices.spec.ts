import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Prices come from an opt-in provider; the card hides itself when a company has no price data.
test.describe('share price card', () => {
  test('ASML overview shows price chart, ranges, KPIs, attribution; axe AA', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v')
    const card = page.getByRole('heading', { name: 'Share price' })
    const visible = await card.waitFor({ state: 'visible', timeout: 20_000 }).then(() => true, () => false)
    test.skip(!visible, 'no price data in this DB')
    await expect(page.getByRole('img', { name: /Closing price/ })).toBeVisible()
    await expect(page.getByText(/Yahoo Finance via yfinance/).first()).toBeVisible()
    await expect(page.getByText('P/E', { exact: true })).toBeVisible()
    await page.getByRole('radio', { name: 'Range 5Y' }).click()
    await expect(page.getByRole('img', { name: /Closing price/ })).toBeVisible()
    // keyboard crosshair
    await page.getByRole('img', { name: /Closing price/ }).focus()
    await page.keyboard.press('ArrowLeft')
    await expect(page.getByText(/close EUR/)).toBeVisible()
    // data table toggle
    // the multiples-history chart has its own "Show data" button; take the one of the price chart
    await page.getByRole('img', { name: /Closing price/ }).locator('xpath=ancestor::section[1]').getByRole('button', { name: 'Show data' }).click()
    await expect(page.getByRole('region', { name: /Price data/ })).toBeVisible()
    const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
    expect(results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
  })

  test('price and multiple tiles show full labels and values in the overview column', async ({ page }) => {
    await page.goto('/companies/sap-se')
    const dl = page.locator('dl[aria-label="Price and multiples"]')
    const visible = await dl.waitFor({ state: 'visible', timeout: 20_000 }).then(() => true, () => false)
    test.skip(!visible, 'no price data in this DB')
    // labels wrap instead of being cut ("MARKET C…"), values fit their tile ("128.32 – 215…")
    const cut = await dl.evaluate((el) => [...el.querySelectorAll('dt span, dt, dd')]
      .filter((n) => (n as HTMLElement).scrollWidth > (n as HTMLElement).clientWidth + 1)
      .map((n) => (n.textContent ?? '').trim()))
    expect(cut).toEqual([])
    await expect(dl.getByText('Market cap', { exact: false }).first()).toBeVisible()
  })

  test('fair value section offers the last close from the feed', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v/analysis')
    const btn = page.getByRole('button', { name: /Use last close/ })
    const visible = await btn.waitFor({ state: 'visible', timeout: 25_000 }).then(() => true, () => false)
    test.skip(!visible, 'no price feed or currency mismatch')
    await btn.click()
    await expect(page).toHaveURL(/[?&]p=\d/)
  })
})
