import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

// Filing sections in the viewer, management & board, red flags (card and screener preset).
// Run against the dev server: npx playwright test -c playwright.dev.config.ts tests/governance.spec.ts
const axe = async (page: import('@playwright/test').Page, include?: string) => {
  let b = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
  if (include) b = b.include(include)
  const r = await b.analyze()
  const msg = r.violations.map((v) => `${v.id}: ${v.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n')
  expect(r.violations, msg).toEqual([])
}

const API = process.env.API_URL ?? 'http://localhost:8765'
const SHOTS = process.env.SHOTS ?? 'test-results/screens'

async function latestAnnualReport(request: import('@playwright/test').APIRequestContext, slug: string) {
  const r = await request.get(`${API}/v1/companies/${slug}/filings?type=AR&limit=5`)
  const items = (await r.json()) as { id: string; has_text?: boolean }[]
  return (items.find((f) => f.has_text) ?? items[0]).id
}

test('viewer lists the sections of a 10-K and jumps to one', async ({ page, request }, info) => {
  const id = await latestAnnualReport(request, 'apple-inc')
  await page.goto(`/filings/${id}`)
  const nav = page.getByRole('navigation', { name: 'Sections of this filing' })
  await expect(nav).toBeVisible({ timeout: 30_000 })
  await expect(nav.getByRole('button', { name: 'Risk factors', exact: true })).toBeVisible()
  await nav.getByRole('button', { name: /Item 1A\. Risk Factors/ }).click()
  await expect(page.getByRole('article', { name: 'Filing text' })).toContainText('Risk Factors', { timeout: 20_000 })
  await expect(nav.getByRole('button', { name: /Item 1A\. Risk Factors/ })).toHaveAttribute('aria-current', 'location')
  await axe(page, 'nav[aria-label="Sections of this filing"]')
  await page.screenshot({ path: `${SHOTS}/sections-${info.project.name}.png` })
})

test('ownership tab shows management and board with sources', async ({ page }, info) => {
  await page.goto('/companies/apple-inc/ownership')
  const section = page.locator('section[aria-labelledby="h-people"]')
  await expect(section.getByRole('heading', { name: 'Management & board' })).toBeVisible({ timeout: 30_000 })
  await expect(section.getByRole('heading', { name: /Board of directors/ })).toBeVisible()
  await expect(section.getByText(/SEC Form 3\/4\/5|Wikidata/).first()).toBeVisible()
  await section.getByLabel('Include former members').check()
  await expect(section.getByText('former').first()).toBeVisible()
  await axe(page, 'section[aria-labelledby="h-people"]')
  await page.screenshot({ path: `${SHOTS}/people-${info.project.name}.png`, fullPage: false })
})

test('overview shows the red-flags card with rule and source', async ({ page }) => {
  await page.goto('/companies/boeing-co')
  const card = page.locator('section[aria-labelledby="h-red-flags"]')
  await expect(card.getByRole('heading', { name: /Red flags/ })).toBeVisible({ timeout: 30_000 })
  await expect(card.getByText('Signals for further reading, not accusations.', { exact: false })).toBeVisible()
  const first = card.locator('summary').first()
  if (await first.count()) {
    await first.click()
    await expect(card.getByText('Rule:').first()).toBeVisible()
  }
  await axe(page, 'section[aria-labelledby="h-red-flags"]')
})

test('red-flag screener filters by flag, severity and index', async ({ page }, info) => {
  await page.goto('/screener/red-flags')
  await expect(page.getByRole('heading', { name: 'Red flags', level: 1 })).toBeVisible({ timeout: 30_000 })
  await expect(page.getByRole('table', { name: /Companies with red flags/ })).toBeVisible()
  await page.getByLabel('Minimum severity').selectOption('high')
  await expect(page).toHaveURL(/severity=high/)
  await expect(page.getByRole('table').locator('tbody tr').first()).toContainText('High')
  await page.getByLabel('Flag').selectOption('non_reliance_8k')
  await expect(page).toHaveURL(/flag=non_reliance_8k/)
  await axe(page)
  await page.screenshot({ path: `${SHOTS}/red-flags-${info.project.name}.png` })
  await page.getByLabel('Index').selectOption('DAX')
  await expect(page.getByText(/No company matches|companies/).first()).toBeVisible()
})

test('screener links to the red-flag preset', async ({ page }) => {
  await page.goto('/screener')
  await page.getByRole('group', { name: 'Presets' }).getByRole('link', { name: 'Red flags' }).click()
  await expect(page).toHaveURL(/\/screener\/red-flags/)
})
