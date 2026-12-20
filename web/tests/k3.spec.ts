import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

const axe = async (page: import('@playwright/test').Page) => {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}

test.describe('watchlist and portfolio (local-first)', () => {
  test('follow a company, it appears in the watchlist, export button enabled', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v')
    const follow = page.getByRole('button', { name: /^Follow(ing)?$/ })
    await expect(follow).toBeVisible({ timeout: 20_000 })
    if ((await follow.getAttribute('aria-pressed')) === 'true') await follow.click()
    await follow.click()
    await expect(follow).toHaveAttribute('aria-pressed', 'true')
    await page.goto('/watchlist')
    await expect(page.getByRole('link', { name: /^ASML Holding/i })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Export' })).toBeEnabled()
    await axe(page)
    await page.getByRole('button', { name: /Remove ASML/ }).click()
    await expect(page.getByText('Your watchlist is empty')).toBeVisible()
  })

  test('portfolio computes weights and risk or explains why not', async ({ page }) => {
    await page.goto('/portfolio')
    await page.evaluate(() => localStorage.setItem('of.portfolio.v1', JSON.stringify([
      { slug: 'asml-holding-n-v', name: 'ASML Holding N.V.', shares: 10, buy_price: 500 },
      { slug: 'nokia-oyj', name: 'Nokia Oyj', shares: 100, price: 5 },
    ])))
    await page.reload()
    await expect(page.getByRole('region', { name: /Positions/ })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByRole('heading', { name: 'By country' })).toBeVisible({ timeout: 20_000 })
    await expect(page.getByRole('heading', { name: 'Risk' })).toBeVisible()
    await axe(page)
  })

  test('portfolio empty state', async ({ page }) => {
    await page.goto('/portfolio')
    await page.evaluate(() => localStorage.removeItem('of.portfolio.v1'))
    await page.reload()
    await expect(page.getByText('No positions yet')).toBeVisible({ timeout: 20_000 })
    await axe(page)
  })
})

test('news tab shows headline tone when scored headlines exist', async ({ page }) => {
  await page.goto('/companies/koninklijke-philips-n-v/news')
  await expect(page.getByRole('heading', { name: /News about/ })).toBeVisible({ timeout: 20_000 })
  const fig = page.getByText(/Headline tone, last/)
  if (await fig.count()) await expect(fig).toBeVisible()
  await axe(page)
})

test('calendar month view toggle', async ({ page }) => {
  await page.goto('/calendar?view=month')
  await expect(page.getByRole('heading', { name: 'Reporting calendar' })).toBeVisible({ timeout: 20_000 })
  const grid = page.getByRole('table', { name: /Expected reports in/ })
  const empty = page.getByText('No expected reports in this range')
  await expect(grid.or(empty).first()).toBeVisible({ timeout: 20_000 })
  if (await grid.count()) {
    await page.getByRole('button', { name: 'Next month' }).click()
    await expect(page).toHaveURL(/month=\d{4}-\d{2}/)
  }
  await page.getByRole('button', { name: 'List', exact: true }).click()
  await expect(page).not.toHaveURL(/view=month/)
  await axe(page)
})
