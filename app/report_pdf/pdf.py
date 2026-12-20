"""Printing with Chromium's headless shell (Playwright). Used only by the report worker; the API never imports this.

One browser stays open while reports are being made and is closed when the worker is idle. Pages may read local files of the
report only; every network request is refused."""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

ARGS = ["--disable-dev-shm-usage", "--disable-gpu", "--no-first-run", "--disable-extensions", "--disable-background-networking", "--disable-component-update",
        "--disable-sync", "--metrics-recording-only", "--mute-audio", "--renderer-process-limit=1", "--js-flags=--max-old-space-size=256"]
OVERFLOW_JS = """() => [...document.querySelectorAll('.page')].map((p, i) => {const b = p.querySelector('.body');
  const over = Math.max(0, b.scrollHeight - b.clientHeight), wide = Math.max(0, b.scrollWidth - b.clientWidth);
  return [i + 1, over, wide, (b.innerText || '').trim().length, b.querySelectorAll('img,svg').length]})"""


# a text page that is mostly empty takes the next text page of the same chapter in, while both fit together at full size; then the
# footers and the list of contents are numbered again. Returns {old page number: new page number} of every page.
MERGE_JS = """() => {
  const pages = [...document.querySelectorAll('.page')];
  const into = new Map();
  const can = p => p && p.dataset.part && p.classList.contains('text') && !p.classList.contains('toc-page') && !p.classList.contains('bleed');
  let a = null;
  for (const b of pages) {
    if (!can(b)) { a = null; continue; }
    if (a && a.dataset.part === b.dataset.part) {
      const ab = a.querySelector('.body'), bb = b.querySelector('.body');
      const wrap = document.createElement('div');
      wrap.className = 'merged'; wrap.id = b.id;
      while (bb.firstChild) wrap.appendChild(bb.firstChild);
      const k = wrap.querySelector(':scope > .kicker'); if (k) k.style.display = 'none';
      ab.appendChild(wrap);
      if (ab.scrollHeight <= ab.clientHeight + 1) { b.remove(); into.set(b, a); continue; }
      while (wrap.firstChild) bb.appendChild(wrap.firstChild);
      if (k) k.style.display = ''; wrap.remove();
    }
    a = b;
  }
  const left = [...document.querySelectorAll('.page')];
  const now = new Map(left.map((p, i) => [p, i + 1]));
  left.forEach((p, i) => { const s = p.querySelector('footer span:last-child'); if (s) s.textContent = String(i + 1); });
  document.querySelectorAll('.toc a[href^="#p"]').forEach(x => { const t = document.getElementById(x.getAttribute('href').slice(1));
    const pg = t && t.closest('.page'); const s = x.parentElement.querySelector('span'); if (pg && s) s.textContent = String(now.get(pg)); });
  const map = {};
  pages.forEach((p, i) => { let q = p; while (into.has(q)) q = into.get(q); map[i + 1] = now.get(q); });
  return {pages: left.length, map};
}"""


# a page whose text runs over is set a little smaller (down to 78 %); what still does not fit is reported, never hidden silently
FIT_JS = """() => document.querySelectorAll('.page.text .body').forEach(b => {let z = 1;
  while (z > 0.78 && (b.scrollHeight > b.clientHeight + 1)) { z -= 0.02; for (const c of b.children) c.style.zoom = z; }})"""


class Printer:
    def __init__(self):
        self._pw = self._browser = None

    def _start(self):
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(args=ARGS)

    @property
    def warm(self) -> bool:
        return self._browser is not None and self._browser.is_connected()

    def close(self) -> None:
        for x, f in ((self._browser, "close"), (self._pw, "stop")):
            if x is not None:
                try:
                    getattr(x, f)()
                except Exception:  # noqa: BLE001 - closing a browser that died
                    pass
        self._pw = self._browser = None

    def print(self, html: str, out: Path) -> dict:
        t0 = time.monotonic()
        if not self.warm:
            self.close()
            self._start()
        t1 = time.monotonic()
        ctx = self._browser.new_context(java_script_enabled=True, offline=True)
        try:
            page = ctx.new_page()
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith("file:") else r.abort())
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "report.html"
                f.write_text(html, "utf-8")
                page.goto(f.as_uri(), wait_until="load", timeout=60_000)
                page.evaluate("document.fonts.ready")
                merged = page.evaluate(MERGE_JS)
                page.evaluate(FIT_JS)
                boxes = page.evaluate(OVERFLOW_JS)
                tmp_pdf = out.with_suffix(".part")
                page.pdf(path=str(tmp_pdf), prefer_css_page_size=True, print_background=True, outline=False, tagged=False)
                tmp_pdf.replace(out)
        finally:
            ctx.close()
        return {"start_s": round(t1 - t0, 2), "print_s": round(time.monotonic() - t1, 2), "bytes": out.stat().st_size,
                "pages": merged["pages"], "page_map": {int(k): v for k, v in merged["map"].items()},
                "overflow": [[n, o, w] for n, o, w, _, _ in boxes if o > 1 or w > 1], "empty": [n for n, _, _, chars, pics in boxes if chars < 40 and not pics]}
