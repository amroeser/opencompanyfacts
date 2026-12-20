import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// index list, index page (members, sectors, level chart), index filter in screener and directory.
// Run against the dev server: npx playwright test -c playwright.dev.config.ts tests/indices.spec.ts
const axe = async (page: import('@playwright/test').Page) => {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  const msg = r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n')
  expect(r.violations, msg).toEqual([])
}

test('indices overview lists German, European and US indices', async ({ page }) => {
  await page.goto('/indices')
  await expect(page.getByRole('heading', { name: 'Indices', level: 1 })).toBeVisible()
  await expect(page.getByRole('link', { name: 'DAX', exact: true })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('link', { name: 'S&P 500' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Europe' })).toBeVisible()
  await axe(page)
})

test('DAX page: source citation, members table, sort in URL, sectors', async ({ page }) => {
  await page.goto('/indices/DAX')
  await expect(page.getByRole('heading', { name: 'DAX', level: 1 })).toBeVisible({ timeout: 20_000 })
  await expect(page.getByRole('link', { name: /Wikipedia \(en\): DAX/ })).toHaveAttribute('href', /oldid=\d+/)
  const table = page.getByRole('table', { name: /Members of DAX/ })
  await expect(table).toBeVisible({ timeout: 20_000 })
  await expect(table.getByRole('row')).toHaveCount(41)
  await page.getByRole('button', { name: 'Revenue' }).click()
  await expect(page).toHaveURL(/sort=revenue/)
  await expect(page.getByRole('list', { name: 'Sector breakdown' })).toBeVisible()
  await page.getByLabel('Filter members').fill('SAP')
  await expect(page).toHaveURL(/q=SAP/)
  await expect(table.getByRole('link', { name: /^SAP/ })).toBeVisible()
  await axe(page)
})

test('unknown index shows a not-found state', async ({ page }) => {
  await page.goto('/indices/NOPE')
  // a 404 is not retried, so the state shows within a few seconds (three retries took about 7 s behind skeletons)
  await expect(page.getByText('Index not found')).toBeVisible({ timeout: 5_000 })
})

test('screener: index select limits results and is kept in the URL', async ({ page }) => {
  await page.goto('/screener')
  const sel = page.getByLabel('Index')
  await expect(sel.locator('option', { hasText: 'DAX' }).first()).toBeAttached({ timeout: 20_000 })
  await sel.selectOption('DAX')
  await expect(page).toHaveURL(/index=DAX/)
  await expect(page.getByText(/^\d+ companies$/)).toBeVisible({ timeout: 20_000 })
  await axe(page)
})

test('companies directory has the index select', async ({ page }) => {
  await page.goto('/companies?index=MDAX')
  await expect(page.getByLabel('Index')).toHaveValue('MDAX', { timeout: 20_000 })
  await axe(page)
})
