import AxeBuilder from '@axe-core/playwright'
import { expect as baseExpect, type Page, test } from '@playwright/test'

// v3 screens: Financials tab v3, /search v3, /data, /developers, company feed link.
// Backend routes may still be landing; every assertion accepts the honest empty state as well.
const expect = baseExpect.configure({ timeout: 15_000 })
test.setTimeout(90_000)
const SHOTS = 'test-results/screens'
const CO = '/companies/asml-holding-n-v'

async function axe(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  const summary = r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)
  expect(summary, summary.join('\n')).toEqual([])
}
async function noOverflow(page: Page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0)
}

test.describe('financials v3 (S03c)', () => {
  test('standardised view: table or empty state, statement switch and units live in the URL', async ({ page }) => {
    await page.goto(`${CO}/financials`)
    const table = page.getByRole('region', { name: /Standardised figures/ })
    const empty = page.getByText(/No standardised .*figures yet/)
    await expect(table.or(empty)).toBeVisible()
    await page.getByRole('navigation', { name: 'Statement' }).getByRole('button', { name: 'Balance sheet' }).click()
    await expect(page).toHaveURL(/statement=BS/)
    await page.getByRole('radio', { name: 'Exact' }).click()
    await expect(page).toHaveURL(/units=exact/)
  })

  test('as reported and interim views degrade honestly', async ({ page }) => {
    await page.goto(`${CO}/financials`)
    await page.getByRole('radio', { name: 'As reported' }).click()
    await expect(page).toHaveURL(/view=as_reported/)
    await expect(page.getByRole('region', { name: /scrolls sideways/ }).first().or(page.getByText(/as reported for this selection|not available yet/))).toBeVisible()
    await page.goto(`${CO}/financials?period=interim`)
    await expect(page.getByRole('region', { name: /Standardised figures/ }).or(page.getByText('No interim figures for this company'))).toBeVisible()
  })

  test('CSV download contains the line items', async ({ page, isMobile }) => {
    // Playwright's mobile emulation does not emit download events for blob links; covered on desktop
    test.skip(isMobile, 'download events not emitted in mobile emulation')
    await page.goto(`${CO}/financials?statement=all`)
    const table = page.getByRole('region', { name: /Standardised figures/ })
    await expect(table.or(page.getByText(/No standardised .*figures yet/))).toBeVisible()
    if (!(await table.isVisible())) test.skip(true, 'no standardised data on this instance')
    const [dl] = await Promise.all([page.waitForEvent('download'), page.getByRole('button', { name: 'CSV' }).first().click()])
    expect(dl.suggestedFilename()).toMatch(/asml-holding-n-v-standardised-all-annual\.csv/)
    const path = await dl.path()
    const text = path ? (await import('node:fs')).readFileSync(path, 'utf8') : ''
    expect(text).toContain('Line item')
    expect(text).toMatch(/Revenue/)
  })

  for (const view of ['standardized', 'as_reported'] as const) {
    test(`axe AA + screenshot: financials ${view}`, async ({ page }, info) => {
      await page.goto(`${CO}/financials${view === 'as_reported' ? '?view=as_reported' : ''}`)
      await expect(page.getByRole('heading', { level: 1, name: /^ASML Holding/i })).toBeVisible()
      await page.waitForLoadState('networkidle')
      await axe(page)
      await noOverflow(page)
      await page.screenshot({ path: `${SHOTS}/S03c-v3-${view}-${info.project.name}.png`, fullPage: true })
    })
  }
})

test.describe('search v3 (F05)', () => {
  test('mode, filters and passage link', async ({ page, isMobile }) => {
    await page.goto('/search?q=hydrogen')
    const first = page.getByRole('link', { name: 'Open passage' }).first()
    await expect(first).toBeVisible()
    await expect(first).toHaveAttribute('href', /at=\d+/)
    await page.getByRole('radio', { name: 'Exact words' }).click()
    await expect(page).toHaveURL(/mode=text/)
    await page.getByRole('button', { name: /Filters/ }).click()
    await page.getByLabel('Country').selectOption({ index: 1 })
    await expect(page).toHaveURL(/country=[A-Z]{2}/)
    await page.getByRole('button', { name: 'Clear filters' }).click()
    await expect(page).not.toHaveURL(/country=/)
    // context expands in place
    await page.getByRole('button', { name: 'Show context' }).first().click()
    await expect(page.getByRole('region', { name: 'Surrounding text' }).or(page.getByText(/Surrounding text is not available yet/)).first()).toBeVisible()
    if (!isMobile) {
      await page.getByRole('link', { name: 'Open passage' }).first().click()
      await expect(page).toHaveURL(/\/filings\/[0-9a-f-]+\?.*at=\d+/)
      await expect(page.locator('mark').first()).toBeVisible()
    }
  })

  test('axe AA + screenshot: search', async ({ page }, info) => {
    await page.goto('/search?q=hydrogen')
    await expect(page.getByRole('link', { name: 'Open passage' }).first()).toBeVisible()
    await page.getByRole('button', { name: /Filters/ }).click()
    await page.waitForLoadState('networkidle')
    await axe(page)
    await noOverflow(page)
    await page.screenshot({ path: `${SHOTS}/F05-search-v3-${info.project.name}.png`, fullPage: true })
  })
})

test.describe('/data and /developers', () => {
  for (const tab of ['', 'line-items', 'quality'] as const) {
    test(`data ${tab || 'exports'}: content or empty state, axe AA`, async ({ page }, info) => {
      await page.goto(`/data${tab ? `?tab=${tab}` : ''}`)
      await expect(page.getByRole('heading', { level: 1, name: 'Data' })).toBeVisible()
      await page.waitForLoadState('networkidle')
      const content = tab === '' ? page.getByRole('region', { name: /Export files/ }).or(page.getByText(/No export has been built yet/))
        : tab === 'line-items' ? page.getByRole('region', { name: /Line items/ }).or(page.getByText(/not published yet/))
        : page.getByRole('region', { name: /Flagged values/ }).or(page.getByText(/No value is flagged|not published yet/))
      await expect(content.first()).toBeVisible()
      await axe(page)
      await noOverflow(page)
      await page.screenshot({ path: `${SHOTS}/data-${tab || 'exports'}-v3-${info.project.name}.png`, fullPage: true })
    })
  }

  test('line items filter narrows the list', async ({ page }) => {
    await page.goto('/data?tab=line-items')
    const region = page.getByRole('region', { name: /Line items/ })
    await expect(region.or(page.getByText(/not published yet/))).toBeVisible()
    if (!(await region.isVisible())) test.skip(true, 'line items not published')
    await page.getByLabel('Filter by name, code or concept').fill('revenue')
    await expect(region.getByRole('rowheader').first()).toContainText(/Revenue/i)
  })

  test('developers: MCP + API examples with copy, axe AA', async ({ page }, info) => {
    await page.goto('/developers')
    await expect(page.getByRole('heading', { level: 1, name: 'API and MCP' })).toBeVisible()
    await expect(page.getByRole('button', { name: /Copy: Add the MCP server/ })).toBeVisible()
    await page.waitForLoadState('networkidle')
    await axe(page)
    await noOverflow(page)
    await page.screenshot({ path: `${SHOTS}/developers-v3-${info.project.name}.png`, fullPage: true })
  })

  test('company page links its Atom feed', async ({ page }) => {
    await page.goto(CO)
    await expect(page.getByRole('link', { name: /Feed of new filings by ASML/ })).toHaveAttribute('href', /\/v1\/companies\/[0-9a-f-]+\/feed\.atom$/)
  })
})
