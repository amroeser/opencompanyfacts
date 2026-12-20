// Valuation workbench, research report, valuation monitor and AI settings. Runs against the dev data (ASML).
import AxeBuilder from '@axe-core/playwright'
import { expect as baseExpect, type Page, test } from '@playwright/test'

const expect = baseExpect.configure({ timeout: 45_000 })
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']
const SLUG = 'asml-holding-n-v'

async function open(page: Page, path: string) {
  await page.goto(path, { waitUntil: 'networkidle' })
  await page.waitForLoadState('networkidle')
}
async function axe(page: Page) {
  const r = await new AxeBuilder({ page }).withTags(TAGS).analyze()
  expect(r.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`)).toEqual([])
}

test.describe('valuation', () => {
  test.describe.configure({ timeout: 180_000 })

  test('workbench shows football field, cost of capital and switches methods', async ({ page }) => {
    await open(page, `/companies/${SLUG}/valuation`)
    await expect(page.getByRole('heading', { name: 'Standards-based valuation' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Football field' })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Cost of capital' })).toBeVisible()
    await expect(page.getByRole('region', { name: 'Net debt bridge' })).toBeVisible()
    await axe(page)
    for (const [btn, heading] of [
      ['DCF / FTE', 'Entity DCF (WACC)'],
      ['IDW Ertragswert', 'IDW S 1 Ertragswert (capitalised earnings value)'],
      ['EVA', 'Economic profit (EVA)'],
      ['Multiples', 'Trading multiples'],
      ['Forecast model', 'Closed forecast model'],
    ] as const) {
      await page.getByRole('radio', { name: btn }).click()
      await expect(page.getByRole('heading', { name: heading })).toBeVisible()
    }
    await axe(page)
  })

  test('chosen range with rationale is marked', async ({ page }) => {
    await open(page, `/companies/${SLUG}/valuation`)
    await page.getByLabel('Low', { exact: true }).fill('300')
    await page.getByLabel('High', { exact: true }).fill('400')
    await page.getByLabel('Rationale').fill('DCF and EVA agree; multiples reflect a sector premium.')
    await page.getByRole('button', { name: 'Recalculate' }).click()
    await expect(page.getByText('Chosen range')).toBeVisible()
    await expect(page.getByRole('listitem').filter({ hasText: 'Chosen value or range marked, with a rationale' }).getByText('Done')).toBeVisible()
  })

  test('research report: prefill, checklist, recommendation stays with the student', async ({ page }) => {
    await open(page, `/companies/${SLUG}/research`)
    await expect(page.getByRole('heading', { name: 'DVFA checklist' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Create report' })).toBeVisible()
    await expect(page.getByLabel('Language of PDF and presentation')).toHaveValue('de')
    await expect(page.getByText('PDF report (German)')).toHaveCount(0)
    // the form to write the text yourself is folded away
    await page.getByText('Write or improve the text yourself').click()
    await expect(page.getByRole('heading', { name: 'Recommendation (DVFA 3.10)' })).toBeVisible()
    const before = await page.getByLabel(/Completeness \d+ percent/).getAttribute('aria-label')
    await page.getByLabel('Author and role').fill('Test Student, FOM')
    await page.getByLabel('Conflicts of interest').fill('none')
    await expect(page.getByLabel(/Completeness \d+ percent/)).not.toHaveAttribute('aria-label', before ?? '')
    // no AI configured in the dev instance: no AI buttons
    await expect(page.getByRole('button', { name: 'AI draft with sources' })).toHaveCount(0)
    await axe(page)
  })

  test('monitor lists index members with medians', async ({ page }) => {
    await open(page, '/monitor?u=index:DAX')
    await expect(page.getByRole('heading', { name: 'Valuation monitor' })).toBeVisible()
    await expect(page.getByRole('table', { name: /valuation monitor/ })).toBeVisible()
    await expect(page.getByRole('rowheader', { name: 'Median' })).toBeVisible()
    await axe(page)
  })

  test('AI settings: load models (mocked endpoint), personal key stays in the browser', async ({ page }) => {
    await page.route('**/v1/ai/models', (route) =>
      route.fulfill({ json: { provider: 'openai_compatible', models: [{ id: 'my-model-7b', label: 'My model 7B' }, { id: 'other', label: 'Other' }] } }),
    )
    await open(page, '/settings/ai')
    await expect(page.getByRole('heading', { name: 'AI', exact: true })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Claude Code (subscription)' })).toBeVisible()
    await page.getByLabel('Provider').first().selectOption('openai_compatible')
    await page.getByLabel('Base URL').first().fill('https://llm.example.org/v1')
    await page.getByRole('button', { name: 'Load models' }).first().click()
    await expect(page.getByText('2 models loaded.')).toBeVisible()
    await expect(page.locator('#b-model')).toHaveValue('my-model-7b')
    await page.getByLabel('API key').first().fill('sk-test-not-a-real-key-1234')
    await page.getByRole('button', { name: 'Save in browser' }).click()
    await expect(page.getByText('Saved in this browser.')).toBeVisible()
    const stored = await page.evaluate(() => JSON.parse(localStorage.getItem('opencompanyfacts.aiByok') ?? '{}'))
    expect(stored).toMatchObject({ key: 'sk-test-not-a-real-key-1234', provider: 'openai_compatible', model: 'my-model-7b' })
    await axe(page)
    await page.getByRole('button', { name: 'Remove' }).click()
    expect(await page.evaluate(() => localStorage.getItem('opencompanyfacts.aiByok'))).toBeNull()
  })

  test('one report with the fake AI: texts, checklist and draft recommendation go straight into PDF and presentation', async ({ page }) => {
    test.setTimeout(300_000)
    await page.addInitScript(() => {
      localStorage.setItem('opencompanyfacts.aiByok', JSON.stringify({ key: 'fake', provider: 'fake', model: '', base_url: '' }))
      localStorage.removeItem('opencompanyfacts.report.asml-holding-n-v')
    })
    await open(page, `/companies/${SLUG}/research`)
    await page.getByLabel('Language of PDF and presentation').selectOption('en')
    await page.getByLabel('with AI').check()
    await expect(page.getByText(/Nothing is charged until you click|No cost per token/)).toBeVisible()
    await page.getByRole('button', { name: 'Create report' }).click()
    await expect(page.getByRole('link', { name: 'Download PDF' })).toBeVisible({ timeout: 240_000 })
    await expect(page.getByRole('link', { name: 'Download presentation' })).toBeVisible()
    await expect(page.getByRole('list', { name: 'Progress' }).getByText('done: ')).toHaveCount(3)
    await expect(page.getByText('AI draft, not confirmed')).toBeVisible()
    await page.getByRole('button', { name: 'I have reviewed this recommendation and confirm it' }).click()
    await expect(page.getByText(/Confirmed and saved as version/)).toBeVisible()
    await page.evaluate(() => window.scrollTo(0, 0))
    await axe(page)
  })
})
