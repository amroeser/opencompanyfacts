import { expect, test } from '@playwright/test'

// Register identifiers (app.markets): a UK company linked to Companies House shows its company number with a link
// to the public record. The slug is a FTSE 100 member linked by "python -m app.markets uk link".
test('company profile shows the Companies House number', async ({ page }) => {
  await page.goto('/companies/barclays-plc')
  // identifiers sit in the collapsed "Profile & identifiers" group of the overview
  await page.getByText(/^Profile & identifiers/).first().click()
  const link = page.getByRole('link', { name: /^\d{8}$|^[A-Z]{2}\d{6}$/ }).first()
  await expect(link).toBeVisible({ timeout: 20_000 })
  await expect(link).toHaveAttribute('href', /find-and-update\.company-information\.service\.gov\.uk\/company\//)
  await expect(page.getByText('Companies House number')).toBeVisible()
})
