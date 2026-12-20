import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

const API = 'http://localhost:8765'
const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']

async function axe(page: Page, exclude: string[] = []) {
  let b = new AxeBuilder({ page }).withTags(AXE_TAGS)
  for (const sel of exclude) b = b.exclude(sel)
  const r = await b.analyze()
  const summary = r.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)
  expect(summary, summary.join('\n')).toEqual([])
}

/** First filing of a company that has a text version (the latest annual report). */
async function filingWithText(request: import('@playwright/test').APIRequestContext) {
  // the latest annual report may now be an SEC 20-F without a text version: pick the newest annual report with text
  const list = (await (await request.get(`${API}/v1/companies/asml-holding-n-v/filings?limit=200`)).json()) as { id: string; type_code: string | null; has_text: boolean }[]
  return list.find((f) => f.type_code === 'AR' && f.has_text)!.id
}

test.describe('S04 filings browse', () => {
  test('lists filings, filters by country via the URL, loads more', async ({ page, request, isMobile }) => {
    const probe = await request.get(`${API}/v1/filings?limit=1`)
    test.skip(probe.status() === 404, 'GET /v1/filings not available yet')

    await page.goto('/filings')
    await expect(page.getByRole('heading', { name: 'Filings', level: 1 })).toBeVisible()
    await expect(page.getByText(/Showing [\d,]+ of [\d,]+ · newest first/)).toBeVisible()

    // country filter (desktop: sidebar; mobile: sheet)
    if (isMobile) await page.getByRole('button', { name: /^Filters/ }).click()
    const panel = isMobile ? page.getByRole('dialog') : page.getByRole('complementary', { name: 'Filters' })
    await panel.getByLabel(/Denmark/).click()
    await expect(page).toHaveURL(/country=/)
    await expect(page).toHaveURL(/country=DK/)
    if (isMobile) await page.keyboard.press('Escape')
    const visibleRows = isMobile ? page.locator('ul[aria-label="Filings, newest first"] > li') : page.locator('table tbody tr')
    await expect(visibleRows.first()).toBeVisible()
    const countryCells = isMobile ? page.locator('ul[aria-label="Filings, newest first"] > li') : page.locator('table tbody tr td:first-child')
    for (const t of await countryCells.allInnerTexts()) expect(t).toContain('DK')

    // load more (Novo Nordisk has more than one page of 25)
    const before = await visibleRows.count()
    const more = page.getByRole('button', { name: /^Load \d+ more$/ })
    if (await more.isVisible()) {
      await more.click()
      await expect.poll(() => visibleRows.count()).toBeGreaterThan(before)
    }
  })

  test('empty state for filters without results', async ({ page, request }) => {
    const probe = await request.get(`${API}/v1/filings?limit=1`)
    test.skip(probe.status() === 404, 'GET /v1/filings not available yet')
    await page.goto('/filings?company_q=zzzz-no-such-company')
    await expect(page.getByText('No filings match these filters')).toBeVisible()
  })

  test('axe WCAG 2.2 AA', async ({ page }, info) => {
    await page.goto('/filings')
    await page.waitForLoadState('networkidle')
    await axe(page)
    await page.screenshot({ path: `test-results/screens/S04-v2-${info.project.name}.png`, fullPage: true })
  })
})

test.describe('S05 filing viewer', () => {
  test('text view, original view, prev/next', async ({ page, request }) => {
    const id = await filingWithText(request)
    await page.goto(`/filings/${id}`)
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Annual financial report')
    await expect(page.getByRole('article', { name: 'Filing text' })).toBeVisible()
    await expect(page.getByText(/of [\d,]+ characters/)).toBeVisible()

    // toggle to original: third-party HTML only in a sandboxed frame on the separate sandbox origin (tests/sandbox.spec.ts)
    await page.getByRole('radio', { name: 'Original' }).click()
    await expect(page).toHaveURL(/view=original/)
    const frame = page.locator('iframe[title="Original filing document"]')
    await expect(frame).toHaveAttribute('sandbox', '')
    await expect(frame).not.toHaveAttribute('src', new RegExp(`^${new URL(page.url()).origin}`))
    await page.getByRole('radio', { name: 'Text' }).click()
    await expect(page).not.toHaveURL(/view=original/)

    // previous/next (needs GET /v1/filings/{id}/neighbors)
    const nb = await request.get(`${API}/v1/filings/${id}/neighbors`)
    if (nb.ok()) {
      const data = await nb.json()
      if (data.previous) {
        await page.getByRole('link', { name: /^Older filing/ }).click()
        await expect(page).toHaveURL(new RegExp(data.previous.id))
        await expect(page.getByRole('heading', { level: 1 })).toContainText(data.previous.title.slice(0, 20))
      }
    }
  })

  test('in-filing search jumps and highlights', async ({ page, request, isMobile }) => {
    const id = await filingWithText(request)
    await page.goto(`/filings/${id}`)
    const box = page.getByRole('searchbox', { name: 'Search in this filing' }).or(page.getByLabel('Search in this filing'))
    if (isMobile) await box.scrollIntoViewIfNeeded()
    await box.fill('lithography')
    await page.getByRole('button', { name: 'Find' }).click()
    const first = page.getByRole('button', { name: /at character/ }).first()
    await expect(first).toBeVisible()
    await first.click()
    await expect(page.locator('article[aria-label="Filing text"] mark[data-hit]').first()).toBeVisible()
    await expect(page.getByText(/^[\d,]+–[\d,]+ of [\d,]+ characters$/)).toBeVisible()
  })

  test('404 state', async ({ page }) => {
    await page.goto('/filings/00000000-0000-0000-0000-000000000000')
    await expect(page.getByText('Filing not found')).toBeVisible()
  })

  test('axe WCAG 2.2 AA', async ({ page, request }, info) => {
    const id = await filingWithText(request)
    await page.goto(`/filings/${id}`)
    await page.waitForLoadState('networkidle')
    // the converted filing text is third-party content; everything around it is checked
    await axe(page, ['article[aria-label="Filing text"]'])
    await page.screenshot({ path: `test-results/screens/S05-v2-${info.project.name}.png`, fullPage: false })
  })
})

test.describe('S04 document type + file format filters', () => {
  test('type=AR,SR via URL lists only those types; format=pdf narrows', async ({ page, request, isMobile }) => {
    const all = await (await request.get(`${API}/v1/filings?limit=1`)).json()
    const pdf = await (await request.get(`${API}/v1/filings?limit=1&format=pdf`)).json()
    expect(pdf.total).toBeGreaterThan(0)
    expect(pdf.total).toBeLessThan(all.total)

    await page.goto('/filings?type=AR,SR')
    await expect(page.getByRole('list', { name: 'Active filters' })).toContainText('Annual report')
    const rows = isMobile ? page.locator('ul[aria-label="Filings, newest first"] > li') : page.locator('table tbody tr')
    await expect(rows.first()).toBeVisible()
    for (const txt of await rows.allInnerTexts()) expect(txt).toMatch(/Annual report|Sustainability report/)

    await page.goto('/filings?format=pdf')
    await expect(rows.first()).toBeVisible()
    for (const txt of await rows.allInnerTexts()) expect(txt).toContain('PDF')
    await expect(page.getByText(new RegExp(`of ${pdf.total.toLocaleString('en')} ·`))).toBeVisible()
  })

  test('document type checklist in the panel updates the URL', async ({ page, isMobile }) => {
    await page.goto('/filings')
    await expect(page.getByText(/Showing [\d,]+ of/)).toBeVisible()
    await page.waitForLoadState('networkidle')
    if (isMobile) await page.getByRole('button', { name: /^Filters/ }).click()
    const panel = isMobile ? page.getByRole('dialog') : page.getByRole('complementary', { name: 'Filters' })
    await panel.getByRole('checkbox', { name: /^Remuneration report/ }).check()
    await expect(page).toHaveURL(/type=REM/)
    await panel.getByRole('checkbox', { name: 'ESEF / iXBRL' }).check()
    await expect(page).toHaveURL(/format=esef/)
    if (isMobile) {
      await page.keyboard.press('Escape')
      await expect(page.getByRole('button', { name: /^Filters \(2\)/ })).toBeVisible()
    }
  })

  test('filtered page has no WCAG 2.2 AA violations', async ({ page }) => {
    await page.goto('/filings?type=AR,SR&format=pdf')
    await page.waitForLoadState('networkidle')
    await axe(page)
  })
})
