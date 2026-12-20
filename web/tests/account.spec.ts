// Account pages: admin key management (/account/keys) and the key holder's usage view (/account).
// Needs ADMIN_TOKEN in the repo .env (read here, never printed). Test keys use *@ent-e2e.example.org and are revoked.
import AxeBuilder from '@axe-core/playwright'
import { expect as baseExpect, type Page, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const API = process.env.VITE_API_URL ?? 'http://localhost:8765'
const expect = baseExpect.configure({ timeout: 30_000 }) // API answers slowly while other jobs run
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

// The dev server reloads the page when other work edits files; wait until it has settled before typing.
async function open(page: Page, path: string) {
  await page.goto(path, { waitUntil: 'networkidle' })
  await page.waitForTimeout(3000)
  await page.waitForLoadState('networkidle')
}

test.describe('account', () => {
  test.skip(!TOKEN, 'ADMIN_TOKEN not configured')
  test.describe.configure({ timeout: 120_000 }) // the dev API is slow while other jobs run

  // Clean up only the keys this project created: the three projects run in parallel, and revoking every
  // ent-e2e key here used to revoke another project's key between its creation and its reload.
  test.afterAll(async ({ request }, info) => {
    test.setTimeout(120_000)
    const r = await request.get(`${API}/v1/admin/keys?status=active&q=ent-e2e`, { headers: { Authorization: `Bearer ${TOKEN}` } })
    const mine = (k: { name?: string }) => (k.name ?? '').startsWith(`E2E key ${info.project.name} `)
    for (const k of ((await r.json()).items ?? []).filter(mine)) {
      await request.post(`${API}/v1/admin/keys/${k.id}/revoke`, { headers: { Authorization: `Bearer ${TOKEN}` } })
    }
  })

  test('wrong admin token shows an error and passes axe', async ({ page }) => {
    await open(page, '/account/keys')
    await expect(page.getByRole('heading', { name: 'API keys', level: 1 })).toBeVisible()
    await page.getByLabel('Admin token', { exact: true }).fill('not-the-token')
    await page.getByRole('button', { name: 'Continue' }).click()
    await expect(page.getByRole('alert')).toContainText(/Admin/)
    const res = await new AxeBuilder({ page }).include('main').withTags(TAGS).analyze()
    expect(res.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])
  })

  test('admin creates a key once, the holder sees usage, admin revokes it', async ({ page, context }, info) => {
    await open(page, '/account/keys')
    await page.getByLabel('Admin token', { exact: true }).fill(TOKEN!)
    await page.getByRole('button', { name: 'Continue' }).click()
    await expect(page.getByRole('heading', { name: 'Create a key' })).toBeVisible()

    const name = `E2E key ${info.project.name} ${Date.now()}`
    await page.getByLabel('Name', { exact: true }).fill(name)
    await page.getByLabel('Owner e-mail').fill('student@ent-e2e.example.org')
    await page.getByLabel('Tier', { exact: true }).selectOption('research')
    await page.getByRole('button', { name: 'Create key' }).click()

    const secretBox = page.getByRole('region', { name: 'New API key' })
    await expect(secretBox).toBeVisible()
    const secret = (await page.getByTestId('new-key').textContent())!.trim()
    expect(secret).toMatch(/^of_(dev|live)_[A-Za-z0-9_-]{20,}$/)
    const row = page.getByRole('row', { name: new RegExp(name) })
    await expect(row).toContainText('research')
    await expect(row).toContainText('3,000')

    const axe = await new AxeBuilder({ page }).include('main').withTags(TAGS).analyze()
    expect(axe.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])

    // the secret is shown once: after a reload only the prefix is visible
    await page.getByRole('button', { name: 'Done' }).click()
    await page.reload()
    await expect(page.getByRole('row', { name: new RegExp(name) })).toBeVisible()
    await expect(page.getByText(secret)).toHaveCount(0)

    // key holder view in a fresh tab
    const holder = await context.newPage()
    await holder.request.get(`${API}/v1/filing-types`, { headers: { 'X-API-Key': secret } })
    await open(holder, '/account')
    await holder.getByLabel('API key', { exact: true }).fill(secret)
    await holder.getByRole('button', { name: 'Show usage' }).click()
    const summary = holder.getByRole('region', { name: 'Key summary' })
    await expect(summary).toContainText('research')
    await expect(summary).toContainText('3,000/min')
    await expect(holder.getByRole('table', { name: 'Requests by endpoint' })).toContainText('/v1/filing-types')
    const axe2 = await new AxeBuilder({ page: holder }).include('main').withTags(TAGS).analyze()
    expect(axe2.violations.map((v) => `${v.id}: ${v.nodes.length}`)).toEqual([])

    // revoke
    page.once('dialog', (d) => d.accept())
    await page.getByRole('button', { name: `Revoke key ${name}` }).click()
    await expect(page.getByRole('row', { name: new RegExp(name) })).toHaveCount(0)
    const after = await holder.request.get(`${API}/v1/me`, { headers: { 'X-API-Key': secret } })
    expect(after.status()).toBe(401)
  })

  test('unknown key on /account shows the API error', async ({ page }) => {
    await open(page, '/account')
    await page.getByLabel('API key', { exact: true }).fill('of_dev_doesnotexist')
    await page.getByRole('button', { name: 'Show usage' }).click()
    await expect(page.getByRole('alert')).toContainText(/Unknown, revoked or expired/)
  })
})
