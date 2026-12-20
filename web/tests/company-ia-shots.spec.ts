import { test } from '@playwright/test'
// Screenshot helper for (run with SHOT=before|after). Not part of the regular suite.
const shot = process.env.SHOT
test.skip(!shot, 'set SHOT=before|after')
for (const [name, vp] of [['desktop', { width: 1440, height: 900 }], ['mobile', { width: 390, height: 844 }]] as const) {
  test(`company page ${name}`, async ({ page }) => {
    await page.setViewportSize(vp)
    await page.goto('/companies/asml-holding-n-v')
    await page.waitForLoadState('networkidle')
    await page.waitForTimeout(1500)
    await page.screenshot({ path: `test-results/screens/company-ia-${shot}-${name}.png`, fullPage: true })
  })
}
