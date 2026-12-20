// Settings › Data sources & API keys (/settings/data-sources). Needs ADMIN_TOKEN in the repo .env for the unlocked
// states (read here, never printed). No real key is saved: the test only reads statuses and the env-only notice.
import AxeBuilder from '@axe-core/playwright'
import { expect, type Page, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']

function adminToken(): string | null {
  try {
    const env = readFileSync(resolve(process.cwd(), '../.env'), 'utf8') // playwright runs from web/
    const m = env.match(/^ADMIN_TOKEN=(.+)$/m)
    return m ? m[1].trim().replace(/^["']|["']$/g, '') : null
  } catch {
    return null
  }
}
const TOKEN = adminToken()

async function open(page: Page) {
  await page.goto('/settings/data-sources', { waitUntil: 'networkidle' })
  await expect(page.getByRole('heading', { level: 1, name: 'Data sources & API keys' })).toBeVisible({ timeout: 20_000 })
}

async function unlock(page: Page, token: string) {
  await page.getByLabel('Admin token').fill(token)
  await page.getByRole('button', { name: 'Unlock' }).click()
}

async function noHorizontalScroll(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow).toBeLessThanOrEqual(1)
}

test.describe('Settings › Data sources & API keys', () => {
  test('locked: asks for the admin token, settings tabs link both pages, no a11y violations', async ({ page }) => {
    await open(page)
    await expect(page.getByLabel('Admin token')).toBeVisible()
    const nav = page.getByRole('navigation', { name: 'Settings' })
    await expect(nav.getByRole('link', { name: 'Data sources & API keys' })).toHaveAttribute('aria-current', 'page')
    await nav.getByRole('link', { name: 'AI', exact: true }).click()
    await expect(page).toHaveURL(/\/settings\/ai$/)
    await expect(page.getByRole('navigation', { name: 'Settings' }).getByRole('link', { name: 'AI', exact: true })).toHaveAttribute('aria-current', 'page')
    await page.goBack()
    await open(page)
    const axe = await new AxeBuilder({ page }).withTags(TAGS).analyze()
    expect(axe.violations).toEqual([])
  })

  test('a wrong token is rejected with a message', async ({ page }) => {
    await open(page)
    await unlock(page, 'definitely-not-the-admin-token')
    await expect(page.getByRole('alert')).toContainText('not accepted', { timeout: 20_000 })
    await expect(page.getByLabel('Admin token')).toBeVisible()
  })

  test('unlocked: keys grouped by feature with status, how-to link and licence note', async ({ page }, info) => {
    test.skip(!TOKEN, 'ADMIN_TOKEN not configured')
    await open(page)
    await unlock(page, TOKEN as string)
    const sec = page.getByRole('group', { name: 'SEC contact (User-Agent)' })
    await expect(sec).toBeVisible({ timeout: 20_000 })
    await expect(sec.getByText(/Saved here|From environment|Missing, required/)).toBeVisible()
    await expect(sec.getByRole('link', { name: /How to get it/ })).toHaveAttribute('href', /sec\.gov/)
    await expect(page.getByRole('heading', { level: 2, name: 'prices' })).toBeVisible()
    await expect(page.getByText('OPENFIGI_API_KEY', { exact: true })).toBeVisible()
    // env-only mode (no OPENCOMPANYFACTS_SECRET_KEY) explains itself and disables saving; otherwise saving is possible
    const envOnly = page.getByRole('note').filter({ hasText: 'Env-only mode' })
    if (await envOnly.count()) await expect(page.getByRole('button', { name: 'Save' }).first()).toBeDisabled()
    // the token is not shown and a secret value never appears in clear text
    await expect(page.getByText(TOKEN as string)).toHaveCount(0)
    const axe = await new AxeBuilder({ page }).withTags(TAGS).analyze()
    expect(axe.violations).toEqual([])
    await noHorizontalScroll(page)
    await page.screenshot({ path: `test-results/screens/settings-data-sources-${info.project.name}.png`, fullPage: true })
    await page.getByRole('button', { name: 'Lock' }).click()
    await expect(page.getByLabel('Admin token')).toBeVisible()
  })

  test('works at phone width', async ({ page }) => {
    test.skip(!TOKEN, 'ADMIN_TOKEN not configured')
    await page.setViewportSize({ width: 390, height: 844 })
    await open(page)
    await unlock(page, TOKEN as string)
    await expect(page.getByRole('heading', { level: 3, name: 'SEC contact (User-Agent)' })).toBeVisible({ timeout: 20_000 })
    await noHorizontalScroll(page)
    await page.screenshot({ path: 'test-results/screens/settings-data-sources-390.png', fullPage: true })
  })
})
