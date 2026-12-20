import AxeBuilder from '@axe-core/playwright'
import { expect as baseExpect, test } from '@playwright/test'

// Tables view in the filing viewer and the Reported KPIs panel on the Financials tab
const expect = baseExpect.configure({ timeout: 20_000 })
test.setTimeout(90_000)
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']
const SIEMENS_AR = 'baad7ade-935d-49ea-8422-be9fcb7d836b'

test.describe('report tables and reported KPIs', () => {
  test('filing viewer shows the Tables view with page and CSV', async ({ page }) => {
    await page.goto(`/filings/${SIEMENS_AR}?view=tables`)
    await expect(page.getByText(/tables found in this document/)).toBeVisible()
    const first = page.getByRole('region', { name: /Table \d+, scrolls sideways/ }).first()
    await expect(first).toBeVisible()
    await expect(first.getByRole('rowheader').first()).toBeVisible()
    await expect(page.getByRole('button', { name: /Download table \d+ as CSV/ }).first()).toBeVisible()
    const r = await new AxeBuilder({ page }).withTags(TAGS).analyze()
    expect(r.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])
  })

  test('Financials tab shows Reported KPIs with source links, oldest year left', async ({ page }) => {
    await page.goto('/companies/siemens-aktiengesellschaft/financials')
    const panel = page.getByRole('region', { name: 'Reported KPIs, scrolls sideways' })
    await expect(page.getByRole('heading', { name: 'Reported KPIs' })).toBeVisible()
    const heads = await panel.getByRole('columnheader').allInnerTexts()
    const years = heads.filter((h) => /^FY\d{4}$/.test(h)).map((h) => Number(h.slice(2)))
    expect(years).toEqual([...years].sort((a, b) => a - b))
    const link = panel.getByRole('link').first()
    await expect(link).toHaveAttribute('href', /\/filings\/.+view=tables/)
    const r = await new AxeBuilder({ page }).include('#rk-h').include('[aria-label="Reported KPIs, scrolls sideways"]').withTags(TAGS).analyze()
    expect(r.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])
  })
})
