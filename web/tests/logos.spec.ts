import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

test.use({ actionTimeout: 15_000 })
test.setTimeout(60_000)

/** Every logo slot is either a loaded image or a monogram; no broken <img> is ever left visible. */
async function noBrokenLogos(page: Page) {
  await page.waitForLoadState('networkidle')
  const broken = await page.locator('[data-logo="image"] img').evaluateAll((imgs) =>
    (imgs as HTMLImageElement[]).filter((i) => i.complete && i.naturalWidth === 0).map((i) => i.src))
  expect(broken).toEqual([])
}

test.describe('company logos (LG)', () => {
  // LG_API=http://127.0.0.1:8766 sends API calls to a private, non-reloading API instance (the shared :8765 restarts often)
  test.beforeEach(async ({ page }) => {
    const alt = process.env.LG_API
    if (alt) await page.route(/^http:\/\/localhost:8765\//, (r) => r.continue({ url: r.request().url().replace('http://localhost:8765', alt) }))
  })
  test('directory shows real logos with 2x srcset and monograms otherwise', async ({ page }) => {
    await page.goto('/companies')
    await noBrokenLogos(page)
    const imgs = page.locator('[data-logo="image"] img')
    expect(await imgs.count()).toBeGreaterThan(0)
    await expect(imgs.first()).toHaveAttribute('srcset', /@2x\.png/)
    await expect(imgs.first()).toHaveAttribute('alt', '')
  })

  test('filings table uses logos looked up in one batch', async ({ page }) => {
    const batches: string[] = []
    page.on('request', (r) => { if (r.url().includes('/v1/logos?')) batches.push(r.url()) })
    await page.goto('/filings')
    await noBrokenLogos(page)
    expect(batches.length).toBeGreaterThan(0)
    expect(batches.length).toBeLessThanOrEqual(3) // batched, not one request per row
    expect(await page.locator('[data-logo]').count()).toBeGreaterThan(0)
  })

  test('company header and peers; monogram fallback when the image fails', async ({ page }) => {
    await page.goto('/companies/siemens-aktiengesellschaft')
    await noBrokenLogos(page)
    await expect(page.locator('header [data-logo]').first()).toBeVisible()
    await page.route(/\/logos\/[^?]+\.png/, (r) => r.abort())
    await page.goto('/companies/siemens-aktiengesellschaft/peers')
    await page.waitForLoadState('networkidle')
    // logos load lazily: on a phone the lower peers only request their image once scrolled into view
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
    await page.waitForLoadState('networkidle')
    // :visible: the compact identity in the desktop section bar is display:none on phones, so its lazy image never loads
    await expect(page.locator('[data-logo="image"]:visible')).toHaveCount(0)
    expect(await page.locator('[data-logo="monogram"]').count()).toBeGreaterThan(0)
  })

  test('home autocomplete passes logos; axe clean', async ({ page }) => {
    await page.goto('/')
    await page.waitForLoadState('networkidle') // hydrated before typing
    await page.getByRole('combobox', { name: 'Search companies' }).first().pressSequentially('Siemens', { delay: 30 })
    await expect(page.getByRole('option').first()).toBeVisible({ timeout: 15_000 })
    await noBrokenLogos(page)
    expect(await page.getByRole('listbox').locator('[data-logo]').count()).toBeGreaterThan(0)
    const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze()
    expect(r.violations.map((v) => v.id)).toEqual([])
  })
})
