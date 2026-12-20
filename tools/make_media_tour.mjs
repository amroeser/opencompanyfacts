// Hero video for the README: docs/media/demo-tour.{mp4,gif} and demo-tour-poster.png.
//
//   node tools/make_media.mjs --only tour
//
// Storyboard (38-45 s, light theme, output 1280 px wide):
//   1. Title card: logo, "Open Company Facts", "Every number has a source."
//   2. Home: type "SAP" into the company search, pick SAP SE, land on the statements' ratios.
//   3. Click the FY2025 operating margin; "Explain this number" opens with formula, inputs and the XBRL facts (zoom).
//   4. Click the revenue input's filing: the viewer opens; switch to "Side by side" (sandboxed original + text).
//   5. Full-text search "SAP cloud backlog", open the first passage, zoom into the highlighted words.
//   6. Valuation: drag "Revenue growth, first year"; the DCF value per share recalculates (zoom).
//   7. API & MCP page, then a real MCP tool call (search_filings) made against the local server for this video.
//   8. End card: "Open source · self-hosted · no paywall" and the repository.
//
// Everything on screen is the running local instance with real data. Cursor, cards and fades are an overlay injected
// into the page for the recording; captions are added in post-production (so zooms never crop them), each 3 s.
// The site footer is hidden. Waits for data are recorded and cut to a fraction of a second.
// Capture: a 1440x900 screencast for motion; during every zoom, device-resolution (2x) screenshots, so zoomed frames
// are cropped from 2880x1800 sources and stay sharp.
// No provider prices appear (tools/media_prices.mjs explains why); the valuation compares the model with a fictitious
// price of 100.00 entered through the app's own price input.
import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { MANUAL_PRICE, withoutProviderPrices } from './media_prices.mjs'

const VIEW = { width: 1440, height: 900 }
const REPO = 'github.com/amroeser/opencompanyfacts'

// ───────────────────────── overlay injected into every top-level document ─────────────────────────
export function overlayInit() {
  if (window.top !== window) return // the sandboxed original is another origin and gets nothing
  const css = `
  #tanstack_devtools,[class^="go"][class*=" go"]{display:none!important}
  footer.mt-24.border-t{display:none!important} /* the site footer is not part of the tour */
  #mx-root{position:fixed;inset:0;pointer-events:none;z-index:2147483647;font-family:var(--of-font-sans,"IBM Plex Sans",system-ui,sans-serif)}
  #mx-cover{position:absolute;inset:0;background:var(--of-bg,#fff);opacity:0;transition:opacity .26s ease;display:flex;align-items:center;justify-content:center}
  #mx-cover.on{opacity:1}
  #mx-card{text-align:center;color:var(--of-text,#14161a);opacity:0;transform:translateY(14px);transition:opacity .6s ease,transform .7s cubic-bezier(.2,.7,.2,1)}
  #mx-card.on{opacity:1;transform:none}
  #mx-card .logo{display:flex;align-items:center;justify-content:center;gap:22px;margin-bottom:26px}
  #mx-card .logo svg{width:84px;height:84px}
  #mx-card .name{font-size:68px;font-weight:600;letter-spacing:-.02em}
  #mx-card .line{font-size:34px;color:var(--of-text-muted,#5b6270);letter-spacing:-.01em}
  #mx-card .line b{color:var(--of-accent,#6b2d84);font-weight:600}
  #mx-card .small{margin-top:30px;font-family:var(--of-font-mono,"IBM Plex Mono",monospace);font-size:20px;color:var(--of-text-muted,#5b6270)}
  #mx-card .chips{margin-top:34px;display:flex;gap:12px;justify-content:center;flex-wrap:wrap}
  #mx-card .chip{border:1px solid var(--of-border,#dcdfe5);border-radius:999px;padding:8px 18px;font-size:19px;color:var(--of-text,#14161a);background:var(--of-surface,#fff)}
  #mx-cap{position:absolute;left:50%;bottom:46px;transform:translate(-50%,18px);opacity:0;transition:opacity .45s ease,transform .55s cubic-bezier(.2,.7,.2,1);
    background:rgba(20,18,28,.9);color:#fff;border-radius:16px;padding:16px 26px 16px 24px;box-shadow:0 18px 50px rgba(20,18,28,.28);
    display:flex;gap:16px;align-items:center;max-width:980px;backdrop-filter:blur(6px)}
  #mx-cap.on{opacity:1;transform:translate(-50%,0)}
  #mx-cap .bar{width:5px;align-self:stretch;border-radius:3px;background:#ffd84d}
  #mx-cap .t{font-size:27px;font-weight:600;letter-spacing:-.01em;line-height:1.2}
  #mx-cap .s{font-size:19px;color:rgba(255,255,255,.78);margin-top:4px;line-height:1.3}
  #mx-cursor{position:absolute;left:0;top:0;width:26px;height:26px;transition:opacity .25s ease;will-change:transform}
  #mx-cursor svg{filter:drop-shadow(0 2px 3px rgba(0,0,0,.35));transform-origin:3px 3px;transition:transform .12s ease}
  #mx-cursor.down svg{transform:scale(.86)}
  #mx-cursor.hide{opacity:0}
  .mx-ripple{position:absolute;width:16px;height:16px;margin:-8px 0 0 -8px;border-radius:50%;border:3px solid var(--of-accent,#6b2d84);
    animation:mx-r .65s cubic-bezier(.2,.7,.2,1) forwards}
  @keyframes mx-r{from{transform:scale(.4);opacity:.9}to{transform:scale(3.6);opacity:0}}
  #mx-panel{position:absolute;left:50%;top:50%;width:1040px;transform:translate(-50%,-46%);opacity:0;transition:opacity .5s ease,transform .6s cubic-bezier(.2,.7,.2,1);
    background:#16141d;color:#e8e6ef;border-radius:18px;box-shadow:0 30px 90px rgba(20,18,28,.45);overflow:hidden;font-family:var(--of-font-mono,"IBM Plex Mono",monospace)}
  #mx-panel.on{opacity:1;transform:translate(-50%,-50%)}
  #mx-panel .hd{display:flex;align-items:center;gap:10px;padding:16px 22px;background:#1f1c29;font-size:17px;color:#b9b4c8}
  #mx-panel .dot{width:12px;height:12px;border-radius:50%;background:#3a3647}
  #mx-panel .hd span{margin-left:10px}
  #mx-panel pre{margin:0;padding:22px 26px;font-size:17.5px;line-height:1.55;white-space:pre-wrap;word-break:break-word}
  #mx-panel .req{color:#ffd84d}
  #mx-panel .k{color:#c9a0e0}
  #mx-panel .str{color:#e8e6ef}
  #mx-panel .hl{background:rgba(255,216,77,.22);color:#fff;border-radius:3px}
  #mx-panel .url{color:#8fd3ff}
  #mx-panel .res{opacity:0;transition:opacity .6s ease}
  #mx-panel .res.on{opacity:1}
  #mx-dim{position:absolute;inset:0;background:rgba(20,18,28,.28);opacity:0;transition:opacity .5s ease}
  #mx-dim.on{opacity:1}
  `
  const CURSOR = '<svg width="26" height="26" viewBox="0 0 26 26"><path d="M3 2.5v19.2l5.1-4.9 3.4 7.6 3.6-1.6-3.4-7.4 7.1-.3z" fill="#16141d" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>'
  let pos = [720, 450]
  try { pos = JSON.parse(sessionStorage.getItem('mx-pos') || '[720,450]') } catch { /* default */ }
  function mount() {
    if (!document.documentElement || document.getElementById('mx-root')) return
    const st = document.createElement('style')
    st.id = 'mx-style'
    st.textContent = css
    document.documentElement.appendChild(st)
    const root = document.createElement('div')
    root.id = 'mx-root'
    root.innerHTML = '<div id="mx-dim"></div><div id="mx-panel"></div><div id="mx-cap"><div class="bar"></div><div><div class="t"></div><div class="s"></div></div></div>'
      + '<div id="mx-cover"><div id="mx-card"></div></div><div id="mx-cursor">' + CURSOR + '</div>'
    document.documentElement.appendChild(root)
    const cur = document.getElementById('mx-cursor')
    cur.style.transform = `translate(${pos[0]}px,${pos[1]}px)`
    if (sessionStorage.getItem('mx-cover') === '1') {
      const c = document.getElementById('mx-cover')
      c.style.transition = 'none'
      c.classList.add('on')
      cur.classList.add('hide')
      requestAnimationFrame(() => requestAnimationFrame(() => { c.style.transition = '' }))
    }
  }
  // mount as soon as the document element exists (before first paint), and keep it attached through hydration
  if (document.documentElement) mount()
  else {
    const mo = new MutationObserver(() => { if (document.documentElement) { mount(); mo.disconnect() } })
    mo.observe(document, { childList: true })
  }
  setInterval(mount, 100)
  addEventListener('mousemove', (e) => {
    pos = [e.clientX, e.clientY]
    sessionStorage.setItem('mx-pos', JSON.stringify(pos))
    const cur = document.getElementById('mx-cursor')
    if (cur) cur.style.transform = `translate(${e.clientX}px,${e.clientY}px)`
  }, true)
  addEventListener('mousedown', (e) => {
    const root = document.getElementById('mx-root')
    if (!root) return
    const r = document.createElement('div')
    r.className = 'mx-ripple'
    r.style.left = `${e.clientX}px`
    r.style.top = `${e.clientY}px`
    root.appendChild(r)
    setTimeout(() => r.remove(), 700)
    document.getElementById('mx-cursor')?.classList.add('down')
  }, true)
  addEventListener('mouseup', () => document.getElementById('mx-cursor')?.classList.remove('down'), true)

  const $ = (id) => document.getElementById(id)
  const wait = (ms) => new Promise((r) => setTimeout(r, ms))
  const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2)
  window.__mx = {
    mount,
    async cover(on, card) {
      mount()
      const c = $('mx-cover')
      if (card !== undefined) $('mx-card').innerHTML = card
      c.classList.toggle('on', on)
      sessionStorage.setItem('mx-cover', on ? '1' : '0')
      $('mx-cursor').classList.toggle('hide', on)
      await wait(290)
    },
    async card(on) { $('mx-card').classList.toggle('on', on); await wait(700) },
    async caption(t, s) {
      const cap = $('mx-cap')
      if (!t) { cap.classList.remove('on'); await wait(450); return }
      if (cap.classList.contains('on')) { cap.classList.remove('on'); await wait(380) }
      cap.querySelector('.t').textContent = t
      cap.querySelector('.s').textContent = s || ''
      cap.classList.add('on')
      await wait(550)
    },
    captionNow(t, s) {
      mount()
      const cap = $('mx-cap')
      cap.style.transition = 'none'
      cap.querySelector('.t').textContent = t
      cap.querySelector('.s').textContent = s || ''
      cap.classList.add('on')
      requestAnimationFrame(() => requestAnimationFrame(() => { cap.style.transition = '' }))
    },
    zoom(scale, x, y) {
      const b = document.body
      b.style.transition = 'transform .95s cubic-bezier(.2,.7,.2,1)'
      b.style.transformOrigin = `${x + scrollX}px ${y + scrollY}px`
      b.style.transform = scale === 1 ? '' : `scale(${scale})`
      return wait(1000)
    },
    async scrollTo(y, ms) {
      const y0 = scrollY
      const t0 = performance.now()
      await new Promise((done) => {
        const step = (now) => {
          const t = Math.min(1, (now - t0) / ms)
          window.scrollTo(0, y0 + (y - y0) * ease(t))
          if (t < 1) requestAnimationFrame(step); else done()
        }
        requestAnimationFrame(step)
      })
    },
    async panel(html) {
      const p = $('mx-panel')
      if (!html) { p.classList.remove('on'); $('mx-dim').classList.remove('on'); await wait(500); return }
      p.innerHTML = html
      $('mx-dim').classList.add('on')
      p.classList.add('on')
      await wait(600)
    },
    async type(sel, text, base) {
      const el = document.querySelector(sel)
      for (const ch of text) { el.textContent += ch; await wait(base + ((ch.charCodeAt(0) * 37) % 40)) }
    },
    show(sel) { document.querySelector(sel)?.classList.add('on') },
  }
}

// ───────────────────────── timeline ─────────────────────────
// Waits are recorded and cut to HOLD seconds in the video (behind the cover for page loads, frozen in place otherwise).
const HOLD = 0.18
const holds = []
const ZOOM_RAMP = 0.7
const zooms = []
const captions = []
const CAPTION_SECONDS = 3
let clockOffset = null // screencast timestamp minus wall clock, in seconds
const now = () => Date.now() / 1000

// device-resolution screenshots during zooms (the screencast delivers 1440 px frames only)
const hi = { cdp: null, dir: null, shots: [], active: false }
async function hiLoop() {
  while (hi.active) {
    const t = now()
    try {
      const r = await hi.cdp.send('Page.captureScreenshot', { format: 'jpeg', quality: 92 })
      const file = join(hi.dir, `h${String(hi.shots.length).padStart(5, '0')}.jpg`)
      writeFileSync(file, Buffer.from(r.data, 'base64'))
      hi.shots.push({ file, t })
    } catch { break }
  }
}
function zoomOn(x, y, scale) {
  zooms.push({ from: now(), x, y, scale })
  if (!hi.active) { hi.active = true; hiLoop() }
}
function zoomOff() {
  const z = zooms[zooms.length - 1]
  if (z && !z.to) z.to = now()
  setTimeout(() => { hi.active = false }, ZOOM_RAMP * 1000 + 300)
}
function caption(t, s) { captions.push({ from: now(), t, s }) }

function jpegWidth(file) {
  const b = readFileSync(file)
  for (let i = 2; i < b.length - 9;) {
    if (b[i] !== 0xff) { i++; continue }
    const m = b[i + 1]
    if (m >= 0xc0 && m <= 0xc3) return b.readUInt16BE(i + 7)
    i += 2 + b.readUInt16BE(i + 2)
  }
  return 0
}

async function startCapture(page, dir) {
  const cdp = await page.context().newCDPSession(page)
  hi.cdp = cdp
  hi.dir = dir
  const frames = []
  cdp.on('Page.screencastFrame', async (f) => {
    if (clockOffset === null) clockOffset = f.metadata.timestamp - now()
    const file = join(dir, `f${String(frames.length).padStart(5, '0')}.jpg`)
    writeFileSync(file, Buffer.from(f.data, 'base64'))
    frames.push({ file, t: f.metadata.timestamp })
    try { await cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }) } catch { /* closing */ }
  })
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 90, everyNthFrame: 1 })
  return {
    async stop() {
      hi.active = false
      await cdp.send('Page.stopScreencast')
      // a screenshot can leak a device-resolution frame into the screencast; keep the stream at one size
      const base = frames.filter((f) => jpegWidth(f.file) === VIEW.width)
      const cuts = holds.filter((h) => h.to).map((h) => ({ from: h.from + clockOffset + HOLD, to: h.to + clockOffset }))
        .filter((c) => c.to > c.from)
      const vt = (t) => t - cuts.reduce((sum, c) => sum + Math.max(0, Math.min(t, c.to) - c.from), 0)
      const end = base.length ? vt(base[base.length - 1].t) + 1.0 : 0 // hold the end card
      const t0 = base.length ? vt(base[0].t) : 0
      const entries = []
      base.forEach((fr, i) => {
        const next = i + 1 < base.length ? vt(base[i + 1].t) : end
        const d = next - vt(fr.t)
        if (d <= 0.0005) return // inside a cut
        entries.push({ file: fr.file, at: vt(fr.t) - t0, dur: d })
      })
      const V = (wall) => vt(wall + clockOffset) - t0
      const segs = zooms.filter((z) => z.to).map((z) => ({ a: V(z.from), b: V(z.to), x: z.x, y: z.y, s: z.scale }))
      const shots = hi.shots.map((h) => ({ file: h.file, at: V(h.t) }))
      const caps = captions.map((c) => ({ ...c, a: V(c.from) }))
      caps.forEach((c, i) => { c.b = Math.min(c.a + CAPTION_SECONDS, i + 1 < caps.length ? caps[i + 1].a - 0.15 : end - t0) })
      if (process.env.TOUR_KEEP) writeFileSync(join(dir, 'timeline.json'), JSON.stringify({ clockOffset, holds, zooms, cuts, segs, caps }))
      return { entries, seconds: end - t0, count: base.length, segs, shots, caps }
    },
  }
}

// ───────────────────────── human-paced input ─────────────────────────
let mouse = { x: 720, y: 450 }
async function glide(p, x, y, ms = 600) {
  const steps = Math.max(8, Math.round(ms / 16))
  const { x: x0, y: y0 } = mouse
  for (let i = 1; i <= steps; i++) {
    const t = i / steps
    const e = t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2
    await p.mouse.move(x0 + (x - x0) * e, y0 + (y - y0) * e)
    await p.waitForTimeout(ms / steps / 2)
  }
  mouse = { x, y }
}
async function center(loc) {
  await loc.waitFor({ state: 'visible', timeout: 60_000 })
  const b = await loc.boundingBox()
  return { x: b.x + b.width / 2, y: b.y + b.height / 2, box: b }
}
async function press(p, loc, { ms = 600, pause = 140 } = {}) {
  const c = await center(loc)
  await glide(p, c.x, c.y, ms)
  await p.waitForTimeout(pause)
  await p.mouse.down()
  await p.waitForTimeout(80)
  await p.mouse.up()
}
async function typeHuman(p, text) {
  for (const [i, ch] of [...text].entries()) {
    await p.keyboard.type(ch)
    await p.waitForTimeout(55 + ((i * 53) % 40))
  }
}

// data loaded and no loading placeholders visible
async function ready(p, extra = 200) {
  await p.waitForLoadState('networkidle', { timeout: 60_000 }).catch(() => {})
  await p.waitForFunction(() => {
    const vis = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight }
    return ![...document.querySelectorAll('[role="status"][aria-label^="Loading"], .animate-pulse, [aria-busy="true"]')].some(vis)
  }, null, { timeout: 60_000 }).catch(() => {})
  await p.waitForTimeout(extra)
}
const mx = (p, fn, ...args) => p.evaluate(([f, a]) => window.__mx[f](...a), [fn, args])

// a wait recorded in place and cut from the video (the frame before it is held for HOLD seconds)
async function cutWait(fn) {
  const hold = { from: now() }
  holds.push(hold)
  try { await fn() } finally { hold.to = now() }
}

// a cut through the page background while data loads: no skeletons on screen
async function cut(p, action, after, cap) {
  await mx(p, 'cover', true)
  const hold = { from: now() }
  holds.push(hold)
  await action()
  await ready(p)
  if (after) await after()
  await p.waitForTimeout(120)
  hold.to = now()
  if (cap) caption(...cap)
  await mx(p, 'cover', false)
}

// full page load behind the cover (the cover survives the navigation via sessionStorage)
async function goTo(p, web, path, after, cap) {
  await cut(p, async () => { await p.goto(`${web}${path}`, { waitUntil: 'domcontentloaded', timeout: 60_000 }) }, after, cap)
}

// click that starts a navigation: the cover fades in together with the click
async function pressAndCut(p, loc, waitFor, opts = {}) {
  const c = await center(loc)
  await glide(p, c.x, c.y, opts.ms ?? 600)
  await p.waitForTimeout(opts.pause ?? 140)
  await p.mouse.down()
  await p.evaluate(() => { document.getElementById('mx-cover')?.classList.add('on'); document.getElementById('mx-cursor')?.classList.add('hide') })
  await p.waitForTimeout(60)
  await p.mouse.up()
  await cut(p, waitFor, opts.after, opts.caption)
}

// instant scroll (used behind the cover) and smooth scroll (on screen)
async function jumpTo(p, loc, offset) {
  await loc.evaluate((el, off) => window.scrollTo(0, Math.max(0, el.getBoundingClientRect().top + scrollY - off)), offset)
  await p.waitForTimeout(150)
}

// ───────────────────────── scenes ─────────────────────────
function mcpCall(root, filingQuery) {
  // a real call against the local MCP server, made for this video
  const py = `
import asyncio, json
from fastmcp import Client
async def main():
    async with Client("${process.env.OPENCOMPANYFACTS_API || 'http://localhost:8765'}/mcp") as c:
        r = await c.call_tool("search_filings", ${JSON.stringify(filingQuery)})
        print(json.dumps(r.structured_content or json.loads(r.content[0].text)))
asyncio.run(main())
`
  const out = execFileSync(join(root, '.venv', 'bin', 'python'), ['-c', py], { cwd: root, encoding: 'utf8', timeout: 180_000 })
  return JSON.parse(out.trim().split('\n').pop())
}

function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;') }

function panelHtml(args, res) {
  const hit = res.hits[0]
  const snippet = esc(hit.snippet.length > 230 ? `${hit.snippet.slice(0, 230)}…` : hit.snippet).replace(/\*\*(.+?)\*\*/g, '<span class="hl">$1</span>')
  const c = hit.citation
  const kv = (k, v, cls = 'str') => `    <span class="k">"${k}"</span>: <span class="${cls}">${v}</span>`
  return `<div class="hd"><i class="dot"></i><i class="dot"></i><i class="dot"></i><span>MCP · tools/call · search_filings</span></div>`
    + `<pre><span class="req">→ ${esc(JSON.stringify(args))}</span>\n\n<span class="res" id="mx-res">{\n  <span class="k">"hits"</span>: [{\n`
    + `${kv('snippet', `"${snippet}"`)},\n  <span class="k">  "citation"</span>: {\n`
    + `${kv('company', `"${esc(c.company)}"`)},\n${kv('filing_title', `"${esc(c.filing_title)}"`)},\n`
    + `${kv('char_offset', c.char_offset)},\n${kv('viewer_url', `"${esc(c.viewer_url)}"`, 'url')}\n    }\n  }, …],\n  <span class="k">"count"</span>: ${res.count}\n}</span></pre>`
}

const TITLE = (logo) => `<div class="logo">${logo}<div class="name">Open Company Facts</div></div><div class="line">Every number has <b>a source</b>.</div>`
const END = (logo) => `<div class="logo">${logo}<div class="name">Open Company Facts</div></div>`
  + `<div class="line">Open source · self-hosted · no paywall</div><div class="small">${REPO}</div>`
  + '<div class="chips"><span class="chip">ESEF</span><span class="chip">SEC EDGAR</span><span class="chip">German annual reports</span><span class="chip">REST API</span><span class="chip">MCP</span></div>'

export async function tour(browser, { root, web, api, out, company = 'sap-se', logoSvg }) {
  const tmp = join(out, '.tour')
  rmSync(tmp, { recursive: true, force: true })
  mkdirSync(tmp, { recursive: true })
  const stats = await (await fetch(`${api}/v1/stats`)).json()
  const fmt = (n) => n.toLocaleString('en-US')
  const mcpArgs = { query: 'cloud backlog', company: 'SAP SE', k: 2 }
  const mcpRes = mcpCall(root, mcpArgs)
  if (!mcpRes.hits?.length) throw new Error('MCP search returned no hits')
  const logo = logoSvg.replace('<svg ', '<svg width="84" height="84" ')

  const ctx = await browser.newContext({ viewport: VIEW, deviceScaleFactor: 2, colorScheme: 'light', locale: 'en-US' })
  await ctx.addInitScript(overlayInit)
  await withoutProviderPrices(ctx, api)
  const p = await ctx.newPage()
  mouse = { x: 720, y: 450 }

  // warm up: first loads compile routes in the dev server and warm the database; the recording starts on a ready page
  await p.goto(`${web}/companies/${company}/financials`, { waitUntil: 'domcontentloaded' })
  await ready(p)
  await p.goto(`${web}/search?q=${encodeURIComponent('SAP cloud backlog')}`, { waitUntil: 'domcontentloaded' })
  await p.locator('a[href*="/filings/"][href*="hl="]').first().waitFor({ timeout: 240_000 })
  await p.goto(`${web}/companies/${company}/analysis?p=${MANUAL_PRICE}`, { waitUntil: 'domcontentloaded' })
  await ready(p)
  await p.goto(`${web}/`, { waitUntil: 'domcontentloaded' })
  await ready(p, 800)
  await p.waitForFunction(() => !!window.__mx && !!document.getElementById('mx-root'))
  await mx(p, 'cover', true, TITLE(logo))
  await p.mouse.move(mouse.x, mouse.y)

  const cap = await startCapture(p, tmp)
  let result
  try {
    // 1 title
    await p.waitForTimeout(150)
    await mx(p, 'card', true)
    await p.waitForTimeout(1500)
    await mx(p, 'card', false)
    caption('Find any company from public registers', `${fmt(stats.companies)} companies · ${fmt(stats.filings)} filings on this instance`)
    await mx(p, 'cover', false)

    // 2 company search, straight to the statements' ratios
    const box = p.getByPlaceholder('Company, ticker, ISIN or LEI')
    await press(p, box, { ms: 550 })
    await typeHuman(p, 'SAP')
    const opt = p.getByRole('option', { name: /SAP SE/ }).first()
    await cutWait(() => opt.waitFor({ timeout: 30_000 }))
    await p.waitForTimeout(600)
    const cell = p.locator('[data-testid="explain-operating_margin-2025"]').first()
    await pressAndCut(p, opt, async () => {
      // the suggestion list can re-render under the pointer; fall back to choosing it by keyboard
      await p.waitForURL(`**/companies/${company}**`, { timeout: 4_000 }).catch(async () => {
        await box.focus()
        await p.keyboard.press('ArrowDown')
        await p.keyboard.press('Enter')
        await p.waitForURL(`**/companies/${company}**`, { timeout: 60_000 })
      })
      await p.goto(`${web}/companies/${company}/financials`, { waitUntil: 'domcontentloaded', timeout: 60_000 })
    }, { ms: 450, caption: ['Every figure explains itself', 'Formula, inputs and the exact XBRL facts behind them'],
      after: async () => {
        await cell.waitFor({ state: 'visible', timeout: 60_000 })
        await jumpTo(p, p.getByRole('heading', { name: 'Ratios' }).first(), 130)
      } })

    // 3 explain this number
    await press(p, cell, { ms: 750, pause: 120 })
    const dlg = p.getByRole('dialog')
    await dlg.waitFor()
    await p.waitForTimeout(150)
    const db = await dlg.boundingBox()
    zoomOn(db.x + db.width * 0.5, db.y + db.height * 0.42, 1.4)
    await p.waitForTimeout(ZOOM_RAMP * 1000 + 1800) // the poster frame is taken from this moment of the video
    zoomOff()
    await p.waitForTimeout(ZOOM_RAMP * 1000)

    // 4 one click to the source, side by side
    const src = dlg.locator('a[href*="/filings/"]').last()
    await pressAndCut(p, src, async () => {
      await p.waitForURL('**/filings/**', { timeout: 60_000 })
      await p.waitForFunction(() => document.body.innerText.length > 4000, null, { timeout: 60_000 }).catch(() => {})
    }, { ms: 600, caption: ['One click to the source', 'The original filing and its converted text, side by side'] })
    const split = p.getByRole('radio', { name: 'Side by side' })
    await pressAndCut(p, split, async () => {
      // the sandboxed original runs no scripts; wait for its document to have text
      const el = await p.locator('iframe').first().elementHandle({ timeout: 30_000 })
      const fr = await el.contentFrame()
      const tStart = Date.now()
      let painted = false
      while (!painted && Date.now() - tStart < 90_000) {
        painted = await fr.evaluate(() => (document.body?.innerText || '').length > 500).catch(() => false)
        if (!painted) await p.waitForTimeout(500)
      }
      await p.waitForLoadState('networkidle', { timeout: 60_000 }).catch(() => {})
      await p.waitForTimeout(2500) // large originals paint in stages
    }, { ms: 550 })
    await glide(p, 760, 600, 650)
    await p.waitForTimeout(1600)

    // 5 full-text search, straight to the highlighted passage
    await goTo(p, web, '/search', null, ['Search inside every report', 'Exact words and meaning, straight to the highlighted passage'])
    const q = p.getByPlaceholder(/lithography/)
    await press(p, q, { ms: 500 })
    await typeHuman(p, 'SAP cloud backlog')
    await p.keyboard.press('Enter')
    const hit = p.locator('a[href*="/filings/"][href*="hl="]').first()
    await cutWait(async () => { await hit.waitFor({ timeout: 180_000 }); await ready(p, 100) })
    await glide(p, 700, 470, 450)
    await p.waitForTimeout(700)
    const mark = p.locator('mark', { hasText: /backlog/i }).first()
    await pressAndCut(p, hit, async () => {
      await p.waitForURL('**/filings/**hl=**', { timeout: 60_000 })
      await mark.waitFor({ timeout: 30_000 }).catch(() => {})
    }, { ms: 550, after: async () => { if (await mark.count()) await jumpTo(p, mark, 380) } })
    if (await mark.count()) {
      const m = await center(mark)
      await glide(p, m.x + 70, m.y + 26, 500)
      zoomOn(m.x + 140, m.y + 10, 1.4)
      await p.waitForTimeout(ZOOM_RAMP * 1000 + 1500)
      zoomOff()
      await p.waitForTimeout(ZOOM_RAMP * 1000)
    }

    // 6 live valuation (the price is the app's manual input, a fictitious 100.00)
    await goTo(p, web, `/companies/${company}/analysis?p=${MANUAL_PRICE}`, async () => { await jumpTo(p, p.locator('[aria-labelledby="dcf-h"]'), 92) },
      ['Valuation that recalculates live', 'A DCF on reported figures, with every step shown'])
    const slider = p.getByLabel('Revenue growth, first year')
    const sb = await slider.boundingBox()
    const [val, min, max] = await slider.evaluate((el) => [Number(el.value), Number(el.min), Number(el.max)])
    const xAt = (v) => sb.x + 8 + ((v - min) / (max - min)) * (sb.width - 16)
    await glide(p, xAt(val), sb.y + sb.height / 2, 550)
    zoomOn(560, 215, 1.35)
    await p.waitForTimeout(ZOOM_RAMP * 1000)
    await p.mouse.down()
    const target = Math.min(max, val + (max - min) * 0.28)
    for (let i = 1; i <= 30; i++) {
      const v = val + (target - val) * (i / 30)
      mouse = { x: xAt(v), y: sb.y + sb.height / 2 }
      await p.mouse.move(mouse.x, mouse.y)
      await p.waitForTimeout(24)
    }
    await p.mouse.up()
    await cutWait(async () => { await p.waitForTimeout(450); await ready(p, 100) }) // debounce and recalculation
    await p.waitForTimeout(1100)
    zoomOff()
    await p.waitForTimeout(ZOOM_RAMP * 1000)

    // 7 MCP with a real, cited answer
    await goTo(p, web, '/developers', null, ['Ask from your AI client', 'MCP tools answer with citations to the filing and offset'])
    await glide(p, 820, 380, 450)
    await mx(p, 'panel', panelHtml(mcpArgs, mcpRes))
    await p.waitForTimeout(350)
    await p.evaluate(() => document.getElementById('mx-res')?.classList.add('on'))
    await p.waitForTimeout(3000)

    // 8 end card
    await mx(p, 'cover', true, END(logo))
    await mx(p, 'card', true)
    await p.waitForTimeout(2000)
  } finally {
    result = await cap.stop()
    await ctx.close()
  }
  await encode(browser, result, tmp, out)
}

// ───────────────────────── post-production ─────────────────────────
async function captionPngs(browser, caps, dir) {
  const ctx = await browser.newContext({ viewport: { width: 1200, height: 200 }, deviceScaleFactor: 2 })
  const page = await ctx.newPage()
  const files = []
  for (const [i, c] of caps.entries()) {
    await page.setContent(`<html><body style="margin:0;background:transparent">
      <div id="c" style="display:inline-flex;gap:16px;align-items:center;background:rgba(20,18,28,.9);color:#fff;border-radius:16px;
        padding:16px 26px 16px 24px;box-shadow:0 18px 50px rgba(20,18,28,.28);font-family:'IBM Plex Sans',system-ui,sans-serif">
        <div style="width:5px;align-self:stretch;border-radius:3px;background:#ffd84d"></div>
        <div><div style="font-size:27px;font-weight:600;letter-spacing:-.01em;line-height:1.2">${esc(c.t)}</div>
        <div style="font-size:19px;color:rgba(255,255,255,.78);margin-top:4px;line-height:1.3">${esc(c.s)}</div></div></div></body></html>`)
    const file = join(dir, `cap${i}.png`)
    await page.locator('#c').screenshot({ path: file, omitBackground: true })
    files.push(file)
  }
  await ctx.close()
  return files
}

async function encode(browser, result, tmp, out) {
  const R = ZOOM_RAMP
  const FPS = 30
  const OUT_W = 1280
  const smooth = (x) => { const c = Math.min(1, Math.max(0, x)); return c * c * (3 - 2 * c) }
  const zoomAt = (sg, t) => 1 + (sg.s - 1) * smooth(Math.min((t - sg.a) / R, (sg.b + R - t) / R))
  const latest = (list, t) => {
    let lo = 0
    let hi2 = list.length - 1
    if (!list.length || list[0].at > t) return null
    while (lo < hi2) { const mid = (lo + hi2 + 1) >> 1; if (list[mid].at <= t) lo = mid; else hi2 = mid - 1 }
    return list[lo]
  }
  // each zoom window becomes constant-rate frames, cropped from a 2x screenshot where one exists
  let entries = result.entries
  result.segs.forEach((sg, si) => {
    const from = sg.a
    const to = sg.b + R
    const zoomed = []
    for (let t = from, n = 0; t < to; t += 1 / FPS, n++) {
      const z = zoomAt(sg, t)
      const shot = latest(result.shots.filter((h) => h.at >= from - 0.5 && h.at <= to), t)
      const src = shot ? shot.file : latest(result.entries, t).file
      const sw = shot ? VIEW.width * 2 : VIEW.width
      const sh = shot ? VIEW.height * 2 : VIEW.height
      const k = sw / VIEW.width
      const cw = Math.round(sw / z / 2) * 2
      const ch = Math.round(sh / z / 2) * 2
      const fx = sg.x * k
      const fy = sg.y * k
      const x = Math.round(Math.min(sw - cw, Math.max(0, fx - fx / z)))
      const y = Math.round(Math.min(sh - ch, Math.max(0, fy - fy / z)))
      const file = join(tmp, `z${si}_${String(n).padStart(4, '0')}.jpg`)
      execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', src, '-vf', `scale=${sw}:${sh},crop=${cw}:${ch}:${x}:${y},scale=${VIEW.width}:${VIEW.height}:flags=lanczos`, '-q:v', '2', file])
      zoomed.push({ file, at: t, dur: Math.min(1 / FPS, to - t) })
    }
    const spanning = entries.find((e) => e.at < to && e.at + e.dur > to)
    entries = [...entries.filter((e) => e.at < from || e.at >= to).map((e) => (e.at < from && e.at + e.dur > from ? { ...e, dur: from - e.at } : e)), ...zoomed]
    if (spanning && !entries.some((e) => Math.abs(e.at - to) < 1e-6)) entries.push({ file: spanning.file, at: to, dur: spanning.at + spanning.dur - to })
    entries.sort((m, n) => m.at - n.at)
  })
  const lines = []
  entries.forEach((e) => lines.push(`file '${e.file}'`, `duration ${e.dur.toFixed(4)}`))
  lines.push(`file '${entries[entries.length - 1].file}'`)
  const list = join(tmp, 'frames.txt')
  writeFileSync(list, `${lines.join('\n')}\n`)

  // captions: rendered once at 2x, faded in and out over the video
  const pngs = await captionPngs(browser, result.caps, tmp)
  const total = result.seconds.toFixed(2)
  const inputs = ['-f', 'concat', '-safe', '0', '-i', list]
  pngs.forEach((f) => inputs.push('-loop', '1', '-t', total, '-i', f))
  const scaleCap = OUT_W / (VIEW.width * 2)
  let graph = `[0:v]fps=${FPS},scale=${OUT_W}:-2:flags=lanczos,format=yuv420p[v0]`
  result.caps.forEach((c, i) => {
    const a = c.a.toFixed(3)
    const b = c.b.toFixed(3)
    graph += `;[${i + 1}:v]format=rgba,scale=iw*${scaleCap}:-1:flags=lanczos,fade=t=in:st=${a}:d=0.3:alpha=1,fade=t=out:st=${(c.b - 0.3).toFixed(3)}:d=0.3:alpha=1[c${i}]`
    graph += `;[v${i}][c${i}]overlay=x=(W-w)/2:y=H-h-${Math.round(40 * OUT_W / VIEW.width)}:enable='between(t,${a},${b})'[v${i + 1}]`
  })
  // one lossless master; the MP4 and the GIF are both cut from it (a GIF made from the lossy MP4 would carry its noise)
  const master = join(tmp, 'master.mkv')
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', ...inputs, '-filter_complex', graph.replace(',format=yuv420p[v0]', '[v0]'), '-map', `[v${result.caps.length}]`,
    '-t', total, '-c:v', 'libx264rgb', '-qp', '0', '-preset', 'ultrafast', master], { maxBuffer: 1 << 26 })
  const mp4 = join(out, 'demo-tour.mp4')
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', master, '-c:v', 'libx264', '-preset', 'slow', '-crf', '22', '-pix_fmt', 'yuv420p',
    '-movflags', '+faststart', mp4], { maxBuffer: 1 << 26 })
  const gif = join(out, 'demo-tour.gif')
  // UI colours need few palette entries; without dithering, unchanged areas stay identical between frames
  const ladder = [[960, 12, 'none', 64], [960, 12, 'none', 56], [920, 12, 'none', 56], [880, 12, 'none', 48]]
  for (const [width, fps, dither, colors] of ladder) {
    execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-i', master, '-vf',
      `fps=${fps},scale=${width}:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=${colors}:stats_mode=diff:reserve_transparent=0[p];[b][p]paletteuse=dither=${dither}:diff_mode=rectangle`, gif], { maxBuffer: 1 << 26 })
    const size = statSync(gif).size
    if (!size) throw new Error('GIF encoding produced an empty file')
    if (size <= 8e6) break
  }
  const posterAt = result.segs.length ? result.segs[0].a + ZOOM_RAMP + 0.8 : 10
  execFileSync('ffmpeg', ['-y', '-loglevel', 'error', '-ss', posterAt.toFixed(2), '-i', mp4, '-frames:v', '1', join(out, 'demo-tour-poster.png')])
  if (!process.env.TOUR_KEEP) rmSync(tmp, { recursive: true, force: true })
  const mb = (f) => (statSync(f).size / 1e6).toFixed(1)
  console.log(`  demo-tour: ${result.seconds.toFixed(1)} s; mp4 ${mb(mp4)} MB, gif ${mb(gif)} MB, poster ${mb(join(out, 'demo-tour-poster.png'))} MB; ${result.shots.length} 2x shots`)
}
