/* Company page information architecture: 6 sections, pill sub-navigation, mobile select, overview snapshot.
 * Data-robust: uses ASML (ESEF + SEC filings, logo, index memberships). */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

const SLUG = 'asml-holding-n-v'
const BASE = `/companies/${SLUG}`

async function axe(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([])
}

const sections = (page: Page) => page.getByRole('navigation', { name: 'Company sections' })

test.describe('desktop', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test('six sections replace the flat tab row; overview is current', async ({ page }) => {
    await page.goto(BASE)
    const nav = sections(page)
    for (const label of ['Overview', 'Financials', 'Valuation', 'Research', 'Ownership & governance', 'Documents']) {
      await expect(nav.getByRole('link', { name: new RegExp(`^${label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}`) })).toBeVisible()
    }
    await expect(nav.getByRole('link')).toHaveCount(6)
    await expect(nav.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page')
    // API is an action in the header, not a section
    await expect(nav.getByRole('link', { name: 'API' })).toHaveCount(0)
    await page.getByRole('link', { name: 'API', exact: true }).click()
    await expect(page).toHaveURL(new RegExp(`${BASE}/api$`))
  })

  test('Research holds AI report and decision support as pills', async ({ page }) => {
    await page.goto(BASE)
    await sections(page).getByRole('link', { name: 'Research' }).click()
    await expect(page).toHaveURL(new RegExp(`${BASE}/research$`))
    const pills = page.getByRole('navigation', { name: 'Research pages' })
    await expect(pills.getByRole('link', { name: 'AI report' })).toHaveAttribute('aria-current', 'page')
    await pills.getByRole('link', { name: 'Decision support' }).click()
    await expect(page).toHaveURL(new RegExp(`${BASE}/decision$`))
    await expect(sections(page).getByRole('link', { name: 'Research' })).toHaveAttribute('aria-current', 'true')
  })

  test('Valuation groups DCF, workbench and peers; keyboard reaches the pills', async ({ page }) => {
    await page.goto(`${BASE}/peers`)
    const pills = page.getByRole('navigation', { name: 'Valuation pages' })
    await expect(pills.getByRole('link', { name: 'Peers' })).toHaveAttribute('aria-current', 'page')
    await pills.getByRole('link', { name: 'DCF & fair value' }).focus()
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(new RegExp(`${BASE}/analysis$`))
  })

  test('overview is a snapshot with links to each section', async ({ page }) => {
    // reduced motion: the compact identity in the section bar fades over 200 ms, and axe must not sample it half-faded
    await page.emulateMedia({ reducedMotion: 'reduce' })
    await page.goto(BASE)
    await expect(page.getByRole('heading', { name: /^Fiscal \d{4}/ }).or(page.getByTestId('metrics-empty'))).toBeVisible()
    await expect(page.getByRole('heading', { name: /^Latest filings/ })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Data in this instance' })).toBeVisible()
    // identifiers are one click away, not on the first screen
    const profile = page.locator('details', { has: page.getByText('Profile & identifiers') })
    await expect(profile).not.toHaveAttribute('open', '')
    await profile.locator('summary').click()
    await expect(profile.getByText('Legal name')).toBeVisible()
    // back to the top: axe counts content scrolled under the sticky section bar as an obscured target
    await page.evaluate(() => window.scrollTo(0, 0))
    await axe(page)
  })

  test('dark mode overview has no accessibility violations', async ({ page }) => {
    await page.emulateMedia({ colorScheme: 'dark' })
    await page.goto(BASE)
    await expect(page.getByRole('heading', { name: 'Data in this instance' })).toBeVisible()
    await axe(page)
  })
})

test.describe('mobile 390px', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test('one grouped select navigates; no sideways scroll', async ({ page }) => {
    await page.goto(BASE)
    const select = page.getByRole('combobox', { name: 'Section', exact: true })
    await expect(select).toBeVisible()
    await expect(sections(page)).toBeHidden()
    await select.selectOption({ label: 'Decision support' })
    await expect(page).toHaveURL(new RegExp(`${BASE}/decision$`))
    await page.goto(BASE)
    await expect(page.getByRole('heading', { name: 'Data in this instance' })).toBeVisible()
    const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(over).toBeLessThanOrEqual(0)
    // the company name stays readable (no one-letter-per-line squeeze)
    const box = await page.getByRole('heading', { level: 1 }).boundingBox()
    expect(box!.width).toBeGreaterThan(150)
    await axe(page)
  })
})
