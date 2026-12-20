/**
 * Navigation and layout tests: grouped header menu, command palette, breadcrumbs,
 * footer sitemap, and no horizontal scroll at 390 px and 1440 px on every route.
 * Need the API on http://localhost:8765 and run against the production build (playwright.config.ts).
 */
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'

const API = 'http://localhost:8765'

async function axe(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  const summary = r.violations.map((v) => `${v.id} (${v.impact}): ${v.nodes.length}× ${v.nodes.slice(0, 2).map((n) => n.target.join(' ')).join(' | ')}`)
  expect(summary, summary.join('\n')).toEqual([])
}

test.describe('header menu', () => {
  test.skip(({ isMobile }) => isMobile, 'desktop header')

  test('groups open with keyboard, expose aria-expanded and link to pages', async ({ page }) => {
    await page.goto('/filings')
    await page.waitForLoadState('networkidle')
    const main = page.getByRole('navigation', { name: 'Main' })
    const analyse = main.getByRole('button', { name: 'Analyse' })
    await expect(analyse).toHaveAttribute('aria-expanded', 'false')
    await analyse.focus()
    await page.keyboard.press('Enter')
    await expect(analyse).toHaveAttribute('aria-expanded', 'true')
    const menu = page.getByRole('menu')
    await expect(menu.getByRole('menuitem', { name: /Screener/ })).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(analyse).toHaveAttribute('aria-expanded', 'false')
    await expect(analyse).toBeFocused()

    // current section is marked in its group
    await main.getByRole('button', { name: 'Explore' }).click()
    await expect(page.getByRole('menuitem', { name: /Filings/ })).toHaveAttribute('aria-current', 'page')
    await page.getByRole('menuitem', { name: /Companies/ }).click()
    await expect(page).toHaveURL(/\/companies$/)
    await expect(page.getByRole('heading', { level: 1, name: 'Companies' })).toBeVisible()
  })

  test('menu open state has no axe violations', async ({ page }) => {
    await page.goto('/screener')
    await page.waitForLoadState('networkidle')
    await page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: 'Data' }).click()
    await expect(page.getByRole('menu')).toBeVisible()
    await page.waitForTimeout(400)
    await axe(page)
  })
})

test('mobile menu lists every group', async ({ page, isMobile }) => {
  test.skip(!isMobile, 'mobile sheet')
  await page.goto('/')
  await page.getByRole('button', { name: 'Open menu' }).click()
  const nav = page.getByRole('navigation', { name: 'Main (mobile)' })
  for (const g of ['Explore', 'Analyse', 'Data', 'My lists']) await expect(nav.getByRole('heading', { name: g })).toBeVisible()
  await nav.getByRole('link', { name: 'Screener' }).click()
  await expect(page).toHaveURL(/\/screener/)
})

test('command palette: ⌘K, company search, pages, recent items', async ({ page, isMobile }) => {
  await page.goto('/regulation')
  await page.waitForLoadState('networkidle')
  if (isMobile) await page.getByRole('button', { name: 'Search companies and pages' }).click()
  else await page.keyboard.press('ControlOrMeta+k')
  const dialog = page.getByRole('dialog', { name: 'Go to a company or page' })
  await expect(dialog).toBeVisible()
  await expect(dialog.getByRole('group', { name: 'Pages' })).toBeVisible()
  await page.waitForTimeout(400) // let the open animation finish before measuring contrast
  await axe(page)

  await dialog.getByRole('combobox').fill('sap')
  const option = dialog.getByRole('option', { name: /SAP SE/ })
  await expect(option).toBeVisible({ timeout: 10_000 })
  await option.click()
  await expect(page).toHaveURL(/\/companies\/sap-se/)
  await expect(dialog).toBeHidden()

  // the company now shows under Recent
  await page.waitForTimeout(1800)
  await page.goto('/macro')
  await page.waitForLoadState('networkidle')
  if (isMobile) await page.getByRole('button', { name: 'Search companies and pages' }).click()
  else await page.keyboard.press('/')
  await expect(dialog.getByRole('group', { name: 'Recent' }).getByRole('option', { name: /SAP/ })).toBeVisible()

  // page search goes through keyboard
  await dialog.getByRole('combobox').fill('screener')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/screener/)
})

test('breadcrumbs and footer sitemap', async ({ page }) => {
  await page.goto('/calendar')
  const crumbs = page.getByRole('navigation', { name: 'Breadcrumb' })
  await expect(crumbs.getByRole('link', { name: 'Home' })).toHaveAttribute('href', '/')
  await expect(crumbs.locator('[aria-current="page"]')).toHaveText('Calendar')
  const footer = page.getByRole('contentinfo')
  for (const g of ['Explore', 'Analyse', 'Data', 'My lists']) await expect(footer.getByRole('heading', { name: g })).toBeVisible()
  await expect(footer.getByRole('link', { name: 'API & MCP' })).toHaveAttribute('href', '/developers')
})

/* ---------- every route at 390 and 1440 px: no horizontal page scroll ---------- */
const STATIC = ['/', '/companies', '/filings', '/search?q=revenue', '/screener', '/oics', '/regulation', '/calendar', '/macro', '/data',
  '/developers', '/watchlist', '/portfolio', '/managers', '/design', '/indices', '/indices/dax', '/account', '/account/keys',
  '/macro/de', '/macro/us', '/monitor', '/profile', '/settings/ai']
const COMPANY_TABS = ['', '/financials', '/filings', '/analysis', '/kpis', '/peers', '/ownership', '/dividends', '/news', '/regulation', '/api']

test.describe('responsive', () => {
  test.setTimeout(600_000)

  for (const width of [390, 1440]) {
    test(`no horizontal scroll at ${width}px`, async ({ page, request }, info) => {
      test.skip(info.project.name !== 'desktop-light', 'viewport set per test')
      // sample a filing and an investor; skip them if the API is slow
      const json = async (path: string) => {
        try { return await (await request.get(`${API}${path}`, { timeout: 20_000 })).json() } catch { return null }
      }
      const filing = (await json('/v1/filings?limit=1'))?.items?.[0]?.id as string | undefined
      const managers = await json('/v1/managers')
      const manager = (Array.isArray(managers) ? managers[0]?.cik : undefined) as string | undefined
      const routes = [...STATIC, ...COMPANY_TABS.map((t) => `/companies/sap-se${t}`), filing && `/filings/${filing}`, manager && `/managers/${manager}`].filter(Boolean) as string[]
      await page.setViewportSize({ width, height: 900 })
      const bad: string[] = []
      for (const r of routes) {
        const res = await page.goto(r)
        if (!res || res.status() === 404) continue
        await page.waitForLoadState('networkidle').catch(() => {})
        const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
        if (over > 1) bad.push(`${r}: +${over}px`)
        if (r !== '/' && !r.startsWith('/companies/') && !r.startsWith('/managers/') && r !== '/design') {
          const crumbs = await page.getByRole('navigation', { name: 'Breadcrumb' }).count()
          if (crumbs === 0) bad.push(`${r}: no breadcrumb`)
        }
      }
      expect(bad, bad.join('\n')).toEqual([])
    })
  }
})
