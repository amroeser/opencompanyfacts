import AxeBuilder from '@axe-core/playwright'
import { expect as baseExpect, test } from '@playwright/test'

// SSR + API under parallel ingest load can exceed the 5 s default; data screens get 15 s
const expect = baseExpect.configure({ timeout: 15_000 })
test.setTimeout(60_000)

const BASE = '/companies/asml-holding-n-v'
const TABS = [
  { id: 'S03a', path: '', heading: /Latest filings/ },
  { id: 'S03b', path: '/filings', heading: /filing/ },
  { id: 'S03c', path: '/financials', heading: null },
  { id: 'S03d', path: '/peers', heading: /Basis: / },
  { id: 'S03e', path: '/api', heading: /via the API/ },
] as const

test.describe('company page (S03a–e)', () => {
  test('tabs are keyboard reachable and change the URL', async ({ page }) => {
    test.skip(test.info().project.name.startsWith('mobile'), 'desktop section nav; on phones it is a select, covered in company-ia.spec')
    await page.goto(BASE)
    await expect(page.getByRole('heading', { level: 1, name: /^ASML Holding/i })).toBeVisible()
    const nav = page.getByRole('navigation', { name: 'Company sections' })
    await expect(nav.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
    // filings live in the Documents section (first page of it)
    await nav.getByRole('link', { name: /^Documents/ }).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/companies\/asml-holding-n-v\/filings/)
    // the section link points at the page now shown, so the router marks it aria-current="page" (correct ARIA)
    await expect(nav.getByRole('link', { name: /^Documents/ })).toHaveAttribute('aria-current', 'page')
    await nav.getByRole('link', { name: 'Financials' }).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/financials/)
  })

  test('document type multi-select and file format live in the URL', async ({ page }) => {
    const SIE = '/companies/siemens-aktiengesellschaft/filings'
    await page.goto(SIE)
    await expect(page.getByRole('heading', { name: 'Document type' })).toBeVisible()
    await page.waitForLoadState('networkidle')
    const types = page.getByRole('group', { name: /^Document types/ })
    await types.getByRole('checkbox', { name: /^Annual report/ }).check()
    await expect(page).toHaveURL(/type=AR(&|$)/)
    await types.getByRole('checkbox', { name: /^Sustainability report/ }).check()
    await expect(page).toHaveURL(/type=AR%2CSR|type=AR,SR/)
    // only the chosen types are listed
    const rows = page.locator('section[aria-label*="filings"] li')
    await expect(rows.first()).toBeVisible()
    for (const txt of await rows.allInnerTexts()) expect(txt).toMatch(/Annual report|Sustainability report/)
    // chips remove a single value
    await page.getByRole('button', { name: 'Remove filter Sustainability report' }).click()
    await expect(page).not.toHaveURL(/SR/)
    await expect(page).toHaveURL(/type=AR/)
    // file format
    await page.getByRole('group', { name: /^File formats/ }).getByLabel('PDF', { exact: true }).check()
    await expect(page).toHaveURL(/format=pdf/)
    for (const txt of await rows.allInnerTexts()) expect(txt).toContain('PDF')
    await page.getByRole('button', { name: 'Clear' }).first().click()
    await expect(page).not.toHaveURL(/type=|format=/)
  })

  test('category checkbox selects all its types', async ({ page }) => {
    await page.goto('/companies/siemens-aktiengesellschaft/filings')
    await page.waitForLoadState('networkidle')
    await page.getByRole('group', { name: /^Document types/ }).getByRole('checkbox', { name: 'All Corporate governance' }).check()
    await expect(page).toHaveURL(/type=CGS%2CREM|type=CGS,REM/)
  })

  test('invalid date range is reported and blocks apply', async ({ page }) => {
    await page.goto(`${BASE}/filings`)
    await page.getByLabel('From', { exact: true }).fill('2025-01-01')
    await page.getByLabel('To', { exact: true }).fill('2024-01-01')
    await expect(page.getByText('End date is before start date.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Apply' })).toBeDisabled()
  })

  test('year tile filters the filings tab', async ({ page }) => {
    // the year grid left the overview; the year filter is a URL parameter of the filings page
    await page.goto(`${BASE}/filings?year=2025`)
    await expect(page).toHaveURL(/\/filings\?year=\d{4}/)
    await expect(page.getByText(/Showing fiscal year/)).toBeVisible()
  })

  test('financials show a table or an honest empty state', async ({ page }) => {
    await page.goto(`${BASE}/financials`)
    const table = page.getByRole('region', { name: /Standardised figures/ })
    const empty = page.getByText(/No standardised .*figures yet|No interim figures/)
    await expect(table.or(empty)).toBeVisible()
  })

  test('unknown company shows not-found state', async ({ page }) => {
    await page.goto('/companies/no-such-company-xyz/financials')
    await expect(page.getByText('Company not found')).toBeVisible()
  })

  for (const t of TABS) {
    test(`${t.id} has no WCAG 2.2 AA violations and is screenshotted`, async ({ page }, info) => {
      await page.goto(`${BASE}${t.path}`)
      await expect(page.getByRole('heading', { level: 1, name: /^ASML Holding/i })).toBeVisible()
      await page.waitForLoadState('networkidle')
      if (t.heading) await expect(page.getByText(t.heading).first()).toBeVisible()
      const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
      const summary = results.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`)
      expect(summary, summary.join('\n')).toEqual([])
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
      expect(overflow).toBeLessThanOrEqual(0)
      await page.screenshot({ path: `test-results/screens/${t.id}-v2-${info.project.name}.png`, fullPage: true })
    })
  }
})
