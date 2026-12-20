/**
 * Vertical-slice end-to-end tests. Need the API on http://localhost:8765 with the slice data
 * (app/ingest_esef.py) and run against the production build (playwright.config.ts).
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

const SHOTS = 'test-results/screens'

async function axe(page: Page, exclude: string[] = []) {
  let b = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
  for (const sel of exclude) b = b.exclude(sel)
  const r = await b.analyze()
  const summary = r.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length}× ${v.nodes.slice(0, 2).map((n) => n.target.join(' ')).join(' | ')}`)
  expect(summary, summary.join('\n')).toEqual([])
}

test('F01: home → autocomplete → company → annual report text', async ({ page }, info) => {
  await page.goto('/')
  await page.waitForLoadState('networkidle')
  await axe(page)
  await page.screenshot({ path: `${SHOTS}/S01-${info.project.name}.png`, fullPage: true })

  const box = page.getByRole('combobox', { name: 'Search companies' })
  await box.fill('asml')
  const option = page.getByRole('option', { name: /ASML Holding/i })
  await expect(option).toBeVisible()
  await option.click()

  await expect(page).toHaveURL(/\/companies\/asml-holding-n-v$/)
  await expect(page.getByRole('heading', { level: 1, name: /^ASML Holding/i })).toBeVisible()
  const report = page.getByRole('link', { name: /^Annual (financial )?report.*2025/ }).first()
  await expect(report).toBeVisible()
  await page.waitForLoadState('networkidle')
  await axe(page)
  await page.screenshot({ path: `${SHOTS}/S03a-${info.project.name}.png`, fullPage: true })

  await report.click()
  await expect(page).toHaveURL(/\/filings\//)
  const article = page.locator('article[aria-label="Filing text"]')
  await expect(article).toBeVisible()
  await expect(article.locator('p').first()).toBeVisible()
  await page.waitForLoadState('networkidle')
  // The rendered Markdown is third-party filing content (converted iXBRL). Its own structure
  // (e.g. empty table headers, heading order) is not ours to fix here, so it is excluded from axe;
  // everything around it (header, actions, licence line) is checked.
  await axe(page, ['article[aria-label="Filing text"]'])
  await page.screenshot({ path: `${SHOTS}/S05-${info.project.name}.png`, fullPage: false })
})

test('F05: full-text search shows marked passages', async ({ page }, info) => {
  await page.goto('/search?q=lithography')
  await expect(page.locator('mark').first()).toBeVisible()
  await expect(page.getByText(/\d+ passages/)).toBeVisible()
  await page.waitForLoadState('networkidle')
  await axe(page)
  await page.screenshot({ path: `${SHOTS}/F05-search-${info.project.name}.png`, fullPage: true })
})

test('unknown company shows the not-found state', async ({ page }) => {
  await page.goto('/companies/nope')
  await expect(page.getByText('Company not found')).toBeVisible()
  await axe(page)
})

test('unknown route shows the root not-found page', async ({ page }) => {
  await page.goto('/this/does/not/exist')
  await expect(page.getByText('This page does not exist')).toBeVisible()
})
