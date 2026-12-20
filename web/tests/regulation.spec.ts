import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

const axe = async (page: import('@playwright/test').Page) => {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze()
  return r.violations.map((v) => `${v.id}: ${v.nodes.length}× ${v.help}`)
}

test.describe('regulation radar', () => {
  test('lists primary-source publications, filters by jurisdiction via the URL, axe AA', async ({ page }) => {
    await page.goto('/regulation')
    await expect(page.getByRole('heading', { name: 'Regulation radar', level: 1 })).toBeVisible()
    const list = page.getByRole('heading', { name: 'Publications' })
    await expect(list).toBeVisible()
    await expect(page.getByText(/[\d,]+ of [\d,]+ · newest first/).or(page.getByText('No publications match'))).toBeVisible({ timeout: 15_000 })
    // every entry links out to its source in a new tab
    const first = page.locator('ol li a[target="_blank"]').first()
    if (await first.count()) await expect(first).toHaveAttribute('rel', /noopener/)
    await page.getByRole('button', { name: /European Union/ }).click()
    await expect(page).toHaveURL(/jurisdiction=EU/)
    expect(await axe(page)).toEqual([])
  })

  test('company tab explains applicable topics, axe AA', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v/regulation')
    await expect(page.getByRole('heading', { name: 'What applies, and why' })).toBeVisible({ timeout: 15_000 })
    await expect(page.getByRole('complementary').getByText('IFRS accounting standards', { exact: true }).first()).toBeVisible()
    await expect(page.getByText(/not legal advice/)).toBeVisible()
    expect(await axe(page)).toEqual([])
  })

  test('nav and company tabs link to regulation', async ({ page }) => {
    await page.goto('/companies/asml-holding-n-v')
    await expect(page.getByRole('link', { name: 'Regulation', exact: true }).first()).toBeVisible()
  })
})
