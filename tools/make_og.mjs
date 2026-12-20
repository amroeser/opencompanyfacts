// Social preview image (web/public/og.png, 1200x630) with the wordmark and tagline.
// Rendered on the running web app so the self-hosted IBM Plex fonts and brand tokens apply.
//   node tools/make_og.mjs            (web app on :3000, or set OPENCOMPANYFACTS_WEB)
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..')
const { chromium } = createRequire(join(ROOT, 'web', 'package.json'))('@playwright/test')
const WEB = process.env.OPENCOMPANYFACTS_WEB || 'http://localhost:3000'
const mark = readFileSync(join(ROOT, 'design/brand/mark.svg'), 'utf8')

const browser = await chromium.launch({ channel: 'chrome' })
const page = await browser.newPage({ viewport: { width: 1200, height: 630 }, deviceScaleFactor: 1, colorScheme: 'light' })
await page.goto(WEB, { waitUntil: 'networkidle' })
await page.evaluate((markSvg) => {
  document.documentElement.classList.remove('dark')
  document.body.innerHTML = `
  <div style="position:fixed;inset:0;background:#fff;font-family:'IBM Plex Sans',system-ui,sans-serif;color:#12161a">
    <div style="height:14px;background:#6b2d84"></div>
    <div style="padding:180px 96px 0">
      <div style="display:flex;align-items:center;gap:30px">
        <div style="width:92px;height:92px;color:#6b2d84">${markSvg.replace('<svg', '<svg width="92" height="92"')}</div>
        <div style="font-size:76px;font-weight:600;letter-spacing:-1.5px;line-height:1">Open Company Facts</div>
      </div>
      <div style="margin-top:56px;font-size:38px;font-weight:600">Read what companies file. Cite the exact line.</div>
      <div style="margin-top:22px;font-size:26px;color:#5a606b">Open source · self-hosted ·
        <span style="background:#ffe98a;color:#3d4249;padding:2px 8px">every number has a source</span></div>
    </div>
  </div>`
}, mark)
await page.evaluate(() => document.fonts.ready)
await page.screenshot({ path: join(ROOT, 'web/public/og.png') })
await browser.close()
console.log('wrote web/public/og.png')
