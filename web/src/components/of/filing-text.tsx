/* S05 text mode: windowed Markdown with term highlighting. Raw HTML in filings is never rendered (skipHtml). */
import { lazy, Suspense, useEffect, useRef, useState } from 'react'

import { useT } from '#/lib/i18n'

// react-markdown + remark-gfm are loaded on first use, not with the filing page chunk
const loadMarkdown = () => import('./filing-markdown')
const Window = lazy(loadMarkdown)

export function FilingText({ pages, terms, scrollToHit }: { pages: string[]; terms: string[]; scrollToHit: number }) {
  const t = useT()
  const ref = useRef<HTMLElement>(null)
  // the renderer arrived (its chunk loads on first use): a pending jump can find its match now
  const [ready, setReady] = useState(false)
  useEffect(() => {
    let live = true
    void loadMarkdown().then(() => live && setReady(true))
    return () => {
      live = false
    }
  }, [])
  // after a jump, bring the first highlighted match into view (again when more windows were appended)
  // biome-ignore lint/correctness/useExhaustiveDependencies: pages.length re-runs the scroll when windows are appended
  useEffect(() => {
    if (!scrollToHit || !ready) return
    const hit = ref.current?.querySelector('mark[data-hit]')
    hit?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  }, [scrollToHit, pages.length, ready])

  return (
    <article
      ref={ref}
      aria-label={t('Filing text', 'Text der Veröffentlichung')}
      className="prose max-w-[72ch] dark:prose-invert prose-headings:font-semibold prose-headings:tracking-tight prose-p:leading-relaxed prose-table:text-sm prose-td:align-top [&_mark]:rounded-sm [&_mark]:bg-cite-mark [&_mark]:px-0.5 [&_mark]:text-foreground [&_table]:block [&_table]:overflow-x-auto"
    >
      <Suspense fallback={<p className="text-sm text-muted-foreground" role="status">{t('Loading the text…', 'Text wird geladen …')}</p>}>
        {pages.map((p, i) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: windows are append-only and ordered
          <Window key={i} text={p} terms={terms} />
        ))}
      </Suspense>
    </article>
  )
}
