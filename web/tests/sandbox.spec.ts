import { expect, test } from '@playwright/test'

/** Original filings render only in a sandboxed frame served by app/sandbox.py on its own origin. */
const API = 'http://localhost:8765'
const SANDBOX = 'http://localhost:8766'

async function htmlFiling(request: import('@playwright/test').APIRequestContext) {
  // the latest annual report may now be an SEC 20-F without a text version: pick the newest annual report with text
  const list = (await (await request.get(`${API}/v1/companies/asml-holding-n-v/filings?limit=200`)).json()) as { id: string; type_code: string | null; has_text: boolean }[]
  return list.find((f) => f.type_code === 'AR' && f.has_text)!.id
}

test.describe('S05 sandboxed original', () => {
  test.beforeEach(async ({ request }) => {
    const up = await request.get(`${SANDBOX}/healthz`).catch(() => null)
    test.skip(!up || !up.ok(), 'sandbox origin (uvicorn app.sandbox:app --port 8766) not running')
  })

  test('sandbox origin sends a strict CSP and refuses traversal and scripts', async ({ request }) => {
    const id = await htmlFiling(request)
    const info = await (await request.get(`${API}/v1/filings/${id}/original`)).json()
    expect(info.renderable).toBe(true)
    expect(info.sandbox_url.startsWith(SANDBOX)).toBe(true)
    const res = await request.get(info.sandbox_url, { headers: { Range: 'bytes=0-1000' } })
    expect(res.status()).toBeLessThan(300)
    const csp = res.headers()['content-security-policy']
    expect(csp).toContain('sandbox')
    expect(csp).toContain("default-src 'none'")
    expect(csp).not.toContain('script-src')
    expect(csp).toMatch(/frame-ancestors [^;]*http:\/\/localhost/)
    expect((await request.get(`${SANDBOX}/f/${id}/..%2F..%2Fetc%2Fpasswd`)).status()).toBe(404)
    expect((await request.get(`${SANDBOX}/f/${id}/evil.js`)).status()).toBe(404)
  })

  test('viewer shows the original in a sandboxed frame, and side by side with the text', async ({ page, request, isMobile }) => {
    const id = await htmlFiling(request)
    await page.goto(`/filings/${id}?view=original`)
    const frame = page.locator('iframe[title="Original filing document"]')
    await expect(frame).toBeVisible()
    await expect(frame).toHaveAttribute('sandbox', '')
    await expect(frame).toHaveAttribute('src', new RegExp(`^${SANDBOX}/f/${id}/`))
    // the document loads inside the frame (opaque origin, so we can only read it through the frame handle)
    const body = page.frameLocator('iframe[title="Original filing document"]').locator('body')
    await expect(body).not.toBeEmpty({ timeout: 30_000 })

    test.skip(isMobile, 'side by side is a desktop layout')
    await page.getByRole('radio', { name: 'Side by side' }).click()
    await expect(page).toHaveURL(/view=split/)
    await expect(page.getByRole('region', { name: 'Original document' }).locator('iframe')).toBeVisible()
    await expect(page.getByRole('region', { name: 'Converted text' }).getByRole('article', { name: 'Filing text' })).toBeVisible()
    await page.screenshot({ path: 'test-results/screens/S05-split.png' })
  })
})
