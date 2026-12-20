// Screenshots for the paper's provenance and teaching figures (paper/figures/shots/). Real UI of a local instance.
//
//   node paper/tools/make_figure_shots.mjs        # web on :3000, API on :8765, data loaded
//
// Company: Siemens AG, whose 2025 figures come from its PDF annual report (page 43). Scale factor 2 for print.
// No provider prices: the contexts run through tools/media_prices.mjs, which explains why (provider terms forbid
// redistribution) and makes the instance answer as one without a price provider.
import { mkdirSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', '..')
const require = createRequire(join(ROOT, 'web', 'package.json'))
const { chromium } = require('@playwright/test')
const { withoutProviderPrices } = await import(join(ROOT, 'tools', 'media_prices.mjs'))
const WEB = process.env.OPENCOMPANYFACTS_WEB || 'http://localhost:3000'
const API = process.env.OPENCOMPANYFACTS_API || 'http://localhost:8765'
const OUT = join(ROOT, 'paper', 'figures', 'shots')
const SLUG = 'siemens-aktiengesellschaft'
mkdirSync(OUT, { recursive: true })

const browser = await chromium.launch({ channel: 'chrome' })

async function open(url) {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2, colorScheme: 'light',
    reducedMotion: 'reduce', locale: 'en-US' })
  await withoutProviderPrices(ctx, API)
  await ctx.addInitScript(() => {
    const css = '#tanstack_devtools,[class^="go"][class*=" go"]{display:none!important}'
    const add = () => { const s = document.createElement('style'); s.textContent = css; document.documentElement.appendChild(s) }
    if (document.documentElement) add(); else document.addEventListener('DOMContentLoaded', add)
  })
  const p = await ctx.newPage()
  await p.goto(WEB + url, { waitUntil: 'domcontentloaded', timeout: 60_000 })
  await p.waitForLoadState('networkidle', { timeout: 60_000 }).catch(() => {})
  await p.waitForTimeout(800)
  return { ctx, p }
}

async function popoverShot(url, testid, name, pad = 3) {
  const { ctx, p } = await open(url)
  const btn = p.locator(`[data-testid="${testid}"]`).first()
  await btn.scrollIntoViewIfNeeded()
  await p.evaluate(() => window.scrollBy(0, -120))
  await btn.click()
  const dlg = p.getByRole('dialog').last()
  await dlg.waitFor()
  await p.waitForTimeout(400)
  const d = await dlg.boundingBox()
  const t = await btn.boundingBox()
  // tight crop: the popover and its trigger only, so no chart behind the popover is captured
  const x0 = d.x, y0 = Math.min(d.y, t.y) - pad
  const x1 = Math.max(d.x + d.width, t.x + t.width), y1 = d.y + d.height
  await p.screenshot({ path: join(OUT, `${name}.png`), clip: { x: x0, y: y0, width: x1 - x0, height: y1 - y0 } })
  await ctx.close()
  console.log(`  ${name}.png`)
}

// provenance: a ratio, its inputs with PDF page, then the cited page in the viewer
await popoverShot(`/companies/${SLUG}/financials`, 'explain-gross_margin-2025', 'prov-explain')
const ratios = await (await fetch(`${API}/v1/companies/${SLUG}/ratios`)).json()
const cell = ratios.sources['2025'].revenue
let text = '', off = 0
for (;;) { // the viewer opens at a character offset; find the cited page's marker
  const part = await (await fetch(`${API}/v1/filings/${cell.filing_id}/markdown?offset=${off}&limit=200000`)).text()
  if (!part) break
  text += part; off += part.length
  if (text.includes(`<!-- page ${cell.page + 1} -->`)) break
}
const at = text.indexOf(`<!-- page ${cell.page} -->`)
{
  const { ctx, p } = await open(`/filings/${cell.filing_id}?at=${at}&hl=Revenue`)
  const h = p.getByText('Consolidated Statements of Income').first()
  await h.waitFor({ timeout: 30_000 })
  await h.scrollIntoViewIfNeeded()
  await p.evaluate(() => window.scrollBy(0, -140))
  await p.waitForTimeout(500)
  const b = await h.boundingBox()
  await p.screenshot({ path: join(OUT, 'prov-page.png'), clip: { x: Math.max(0, b.x - 40), y: Math.max(0, b.y - 70), width: 640, height: 330 } })
  await ctx.close()
  console.log('  prov-page.png', cell.filing_id, 'page', cell.page, 'offset', at)
}

// teaching: "is the profit backed by cash?" - glossary entry and the explained figure
await popoverShot(`/companies/${SLUG}`, 'glossary-cash_conversion', 'teach-glossary')
await popoverShot(`/companies/${SLUG}`, 'explain-cash_conversion-2025', 'teach-explain')
await browser.close()
