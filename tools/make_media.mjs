// Screenshots and GIFs for the README (docs/media/). Reproducible against a running local stack.
//
//   make api & make web            # API on :8765, web app on :3000, with data loaded
//   node tools/make_media.mjs      # all media
//   node tools/make_media.mjs gifs # only the GIFs
//   node tools/make_media.mjs --only tour   # only the hero video (tools/make_media_tour.mjs)
//
// Needs the web app's dev dependencies (Playwright, Google Chrome) and ffmpeg on PATH.
// Company: SAP SE, a DAX member with ESEF reports.
// No provider prices: every context runs through tools/media_prices.mjs, which explains why (provider terms forbid
// redistribution) and how (the instance answers as one without a price provider; a manual price is a fictitious 100.00).
import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync, readdirSync, rmSync, statSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { tour } from './make_media_tour.mjs'
import { withoutProviderPrices } from './media_prices.mjs'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const require = createRequire(join(ROOT, 'web', 'package.json'))
const { chromium } = require('@playwright/test')

const WEB = process.env.OPENCOMPANYFACTS_WEB || 'http://localhost:3000'
const API = process.env.OPENCOMPANYFACTS_API || 'http://localhost:8765'
const OUT = join(ROOT, 'docs', 'media')
const TMP = join(ROOT, 'docs', 'media', '.video')
const COMPANY = 'sap-se'
const DESKTOP = { width: 1440, height: 900 }
const MOBILE = { width: 390, height: 844 }
const argOnly = process.argv.indexOf('--only')
const only = argOnly > -1 ? process.argv[argOnly + 1] : process.argv[2]

mkdirSync(OUT, { recursive: true })

async function filingWithText(slug) {
  const r = await fetch(`${API}/v1/companies/${slug}/filings?limit=50`)
  const d = await r.json()
  const items = Array.isArray(d) ? d : d.items
  const ar = items.find((f) => (f.type_code === 'AR' || f.filing_type === 'AR') && f.has_text === true)
  if (!ar) throw new Error(`no annual report with text for ${slug}`)
  return ar.id
}

async function settle(page) {
  await page.waitForLoadState('networkidle', { timeout: 60_000 }).catch(() => {})
  await page.waitForTimeout(600)
  // the dev server's devtools launcher (fixed, bottom right) is not part of the product
  await page.evaluate(() => {
    for (const el of document.querySelectorAll('body *')) {
      const st = getComputedStyle(el)
      if (st.position === 'fixed' && el.getBoundingClientRect().top > innerHeight / 2) el.style.display = 'none'
    }
  })
}

async function page(browser, { scheme = 'light', viewport = DESKTOP, video = false } = {}) {
  const ctx = await browser.newContext({
    viewport, colorScheme: scheme, deviceScaleFactor: 1, reducedMotion: 'reduce', locale: 'en-US',
    ...(video ? { recordVideo: { dir: TMP, size: viewport } } : {}),
  })
  // the dev server's devtools launcher (goober-styled, fixed bottom right) is not part of the product
  await ctx.addInitScript(() => {
    const css = '#tanstack_devtools,[class^="go"][class*=" go"]{display:none!important}'
    const add = () => { const s = document.createElement('style'); s.textContent = css; document.documentElement.appendChild(s) }
    if (document.documentElement) add(); else document.addEventListener('DOMContentLoaded', add)
  })
  await withoutProviderPrices(ctx, API)
  return { ctx, p: await ctx.newPage() }
}

async function shot(browser, name, url, opts = {}) {
  const { ctx, p } = await page(browser, opts)
  await p.goto(`${WEB}${url}`, { waitUntil: 'domcontentloaded', timeout: 60_000 })
  await settle(p)
  if (opts.before) await opts.before(p)
  await p.screenshot({ path: join(OUT, `${name}.png`), fullPage: false, clip: opts.clip })
  await ctx.close()
  console.log(`  ${name}.png`)
}

const explainRoe = async (p) => {
  const btn = p.locator('[data-testid^="explain-roe-"]').last()
  await btn.scrollIntoViewIfNeeded()
  await p.evaluate(() => window.scrollBy(0, -260))
  await btn.click()
  await p.getByRole('dialog').waitFor()
  await p.waitForTimeout(400)
}

// scroll a section heading near the top (skips the index-level chart, which shows provider prices)
const scrollTo = (heading) => async (p) => {
  const h = p.getByRole('heading', { name: heading }).first()
  await h.scrollIntoViewIfNeeded()
  await p.evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 90), await h.elementHandle())
  await p.waitForTimeout(500)
}

const forecastModel = async (p) => {
  const tab = p.getByRole('radio', { name: 'Forecast model' }).or(p.getByRole('tab', { name: 'Forecast model' })).or(p.getByRole('button', { name: 'Forecast model' })).first()
  await tab.click()
  await p.waitForLoadState('networkidle', { timeout: 60_000 }).catch(() => {})
  await p.evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 128), await tab.elementHandle())
  await p.waitForTimeout(800)
}

const sideBySide = async (p) => {
  await p.getByRole('radio', { name: 'Side by side' }).click()
  await p.getByRole('region', { name: 'Original document' }).locator('iframe').waitFor()
  await p.waitForTimeout(6000) // large ESEF originals take a few seconds to paint
}

async function stills(browser, filing) {
  await shot(browser, 'home-light', '/')
  await shot(browser, 'search', '/search?q=climate+targets')
  // header and key figures only: the price chart below shows provider data
  const top = { x: 0, y: 0, width: DESKTOP.width, height: 480 }
  await shot(browser, 'overview-light', `/companies/${COMPANY}`, { clip: top })
  await shot(browser, 'overview-dark', `/companies/${COMPANY}`, { scheme: 'dark', clip: top })
  await shot(browser, 'financials-explain', `/companies/${COMPANY}/financials`, { before: explainRoe })
  await shot(browser, 'financials-dark', `/companies/${COMPANY}/financials`, { scheme: 'dark' })
  // workbench: the forecast model only (the other tabs use peer prices, betas and market multiples)
  await shot(browser, 'valuation', `/companies/${COMPANY}/valuation`, { before: forecastModel, clip: { x: 452, y: 112, width: 856, height: 788 } })
  await shot(browser, 'viewer-split', `/filings/${filing}`, { before: sideBySide })
  await shot(browser, 'index-dax', '/indices/DAX', { before: scrollTo('Medians of members') })
  await shot(browser, 'settings-ai', '/settings/ai', { before: scrollTo('Your own provider') })
  await shot(browser, 'developers', '/developers')
  await shot(browser, 'mobile-overview', `/companies/${COMPANY}`, { viewport: MOBILE })
  await shot(browser, 'mobile-financials', `/companies/${COMPANY}/financials`, { viewport: MOBILE })
  await shot(browser, 'mobile-search', '/search?q=climate+targets', { viewport: MOBILE })
}

function toGif(webm, name, width) {
  const gif = join(OUT, `${name}.gif`)
  const vf = `fps=8,scale=${width}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle`
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', webm, '-vf', vf, gif])
  console.log(`  ${name}.gif ${(statSync(gif).size / 1e6).toFixed(1)} MB`)
}

async function record(browser, name, width, script, viewport = DESKTOP) {
  rmSync(TMP, { recursive: true, force: true })
  const { ctx, p } = await page(browser, { video: true, viewport })
  await script(p)
  await ctx.close() // flushes the video
  const webm = readdirSync(TMP).find((f) => f.endsWith('.webm'))
  toGif(join(TMP, webm), name, width)
  rmSync(TMP, { recursive: true, force: true })
}

async function gifs(browser, filing) {
  // quick start: open a filing and compare the original with the converted text
  await record(browser, 'demo-viewer', 640, async (p) => {
    await p.goto(`${WEB}/filings/${filing}`, { waitUntil: 'domcontentloaded' })
    await settle(p)
    await p.waitForTimeout(1200)
    await sideBySide(p)
    await p.mouse.move(1000, 500)
    await p.mouse.wheel(0, 900)
    await p.waitForTimeout(1500)
    await p.mouse.move(400, 500)
    await p.mouse.wheel(0, 900)
    await p.waitForTimeout(1500)
  })
}

const browser = await chromium.launch({ channel: 'chrome' })
try {
  const heroTour = () => tour(browser, {
    root: ROOT, web: WEB, api: API, out: OUT, company: COMPANY,
    logoSvg: readFileSync(join(ROOT, 'web', 'public', 'favicon.svg'), 'utf8').replace(/<!--[\s\S]*?-->/g, ''),
  })
  if (only === 'tour') {
    await heroTour()
  } else {
    const filing = await filingWithText(COMPANY)
    if (only !== 'gifs') await stills(browser, filing)
    if (only !== 'stills') { await gifs(browser, filing); await heroTour() }
  }
} finally {
  await browser.close()
}
