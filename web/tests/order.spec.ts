import { expect, test } from '@playwright/test'

// User requirement: time runs left to right; the oldest period is the first column, the latest the last.
const headerYears = () =>
  [...document.querySelectorAll('table')]
    .map((t) => [...t.querySelectorAll('thead th')].map((th) => (th.textContent ?? '').match(/(\d{4})/)?.[1]).filter(Boolean).map(Number))
    .filter((ys) => ys.length >= 2)

for (const slug of ['asml-holding-n-v', 'siemens-aktiengesellschaft']) {
  test(`period columns are chronological (${slug})`, async ({ page }) => {
    await page.goto(`/companies/${slug}/financials`)
    // tables arrive one by one (chart data, KPIs, then the statements): wait until a table with several periods exists,
    // and read all header rows in one pass in the page, because tables re-render while queries settle
    await expect.poll(async () => (await page.evaluate(headerYears)).length, { timeout: 20_000 }).toBeGreaterThan(0)
    for (const ys of await page.evaluate(headerYears)) expect(ys).toEqual([...ys].sort((a, b) => a - b))
  })
}
