// Saved searches for coursework. Needs ADMIN_TOKEN in the repo .env (read here, never printed) to issue a test key
// (*@gap-e2e.example.org, revoked afterwards). The key is put into this tab's sessionStorage like the account page does.
import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const API = process.env.VITE_API_URL ?? 'http://localhost:8765'

function adminToken(): string | null {
  try {
    const m = readFileSync(resolve(process.cwd(), '../.env'), 'utf8').match(/^ADMIN_TOKEN=(.+)$/m)
    return m ? m[1].trim().replace(/^["']|["']$/g, '') : null
  } catch {
    return null
  }
}
const TOKEN = adminToken()

test.describe('saved searches', () => {
  test.skip(!TOKEN, 'ADMIN_TOKEN not configured')
  let key = ''
  let keyId = ''

  test.beforeAll(async ({ request }) => {
    const r = await request.post(`${API}/v1/admin/keys`, {
      headers: { Authorization: `Bearer ${TOKEN}` }, data: { name: 'e2e saved searches', owner_email: 'student@gap-e2e.example.org' },
    })
    expect(r.status()).toBe(201)
    const body = await r.json()
    key = body.key
    keyId = body.id
  })
  test.afterAll(async ({ request }) => {
    if (keyId) await request.post(`${API}/v1/admin/keys/${keyId}/revoke`, { headers: { Authorization: `Bearer ${TOKEN}` } })
  })

  test('without a key: hint, empty state', async ({ page }) => {
    await page.goto('/account/searches')
    await expect(page.getByText('No API key in this tab')).toBeVisible()
    await page.goto('/search?q=dividend+policy')
    await expect(page.getByRole('link', { name: 'Add an API key to save searches' })).toBeVisible()
  })

  test('save a search, list it, re-run it, delete it', async ({ page }) => {
    const name = `Seminar: dividend policy (${test.info().project.name})`
    await page.addInitScript((k) => sessionStorage.setItem('opencompanyfacts.apiKey', k), key)
    await page.goto('/search?q=dividend+policy&type=AR')
    await page.getByRole('button', { name: 'Save search' }).click()
    await page.getByLabel('Name').fill(name)
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Saved' })).toBeVisible()

    await page.goto('/account/searches')
    const item = page.getByRole('list', { name: 'Saved searches' }).getByRole('listitem').filter({ hasText: name })
    await expect(item).toBeVisible()
    await expect(item.getByText(/\/v1\/search\?q=dividend\+policy/)).toBeVisible()
    const axe = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze()
    expect(axe.violations.map((v) => v.id)).toEqual([])
    await page.screenshot({ path: `test-results/screens/S-saved-searches-${test.info().project.name}.png`, fullPage: true })

    await item.getByRole('link', { name }).click()
    await expect(page).toHaveURL(/\/search\?q=dividend(\+|%20)policy/)
    await page.goto('/account/searches')
    await page.getByRole('button', { name: `Delete ${name}` }).click()
    await expect(page.getByRole('listitem').filter({ hasText: name })).toHaveCount(0)
  })
})
