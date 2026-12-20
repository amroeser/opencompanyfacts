import { useEffect, useState } from 'react'

import { cn } from '#/lib/utils'
import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

/**
 * Company logo (freely licensed file from Wikimedia Commons, validated and re-encoded by our API) or a monogram.
 * Decorative: the company name is always shown next to it, so alt="" and aria-hidden.
 * The monogram is the fallback everywhere: no logo, a load error, or the API being unreachable.
 */
type Size = 'xs' | 'sm' | 'md' | 'lg'
const BOX: Record<Size, { cls: string; px: number }> = {
  xs: { cls: 'size-6 rounded-sm', px: 24 },
  sm: { cls: 'size-7 rounded-sm', px: 28 },
  md: { cls: 'size-9 rounded-md', px: 36 },
  lg: { cls: 'size-12 rounded-lg', px: 48 },
}

/** Initials of the first two words ("International General Insurance" -> "IG"); one word: its first two letters. */
export function monogram(name: string) {
  const words = name.replace(/[^\p{L}\p{N} ]/gu, '').trim().split(/\s+/).filter(Boolean)
  const m = words.length >= 2 ? `${[...words[0]][0]}${[...words[1]][0]}` : (words[0] ?? '').slice(0, 2)
  return m.toUpperCase() || '··'
}

function absolute(url: string) {
  return url.startsWith('http') ? url : `${API_URL}${url}`
}

/** "/logos/x.png?v=abc" -> "/logos/x@2x.png?v=abc" (the API falls back to 1x when no larger file exists). */
function twoX(url: string) {
  return url.replace(/\.png(\?|$)/, '@2x.png$1')
}

export function CompanyLogo({ name, logoUrl, size = 'md', className }: { name: string; logoUrl?: string | null; size?: Size; className?: string }) {
  const [failed, setFailed] = useState<string | null>(null)
  const { cls: box, px } = BOX[size]
  if (logoUrl && failed !== logoUrl) {
    const src = absolute(logoUrl)
    return (
      <span className={cn('grid shrink-0 place-items-center overflow-hidden border bg-white p-0.5 dark:border-transparent dark:bg-white/85 dark:ring-1 dark:ring-white/10', box, className)} aria-hidden="true" data-logo="image">
        <img
          src={src}
          srcSet={`${src} 1x, ${absolute(twoX(logoUrl))} 2x`}
          alt=""
          width={px}
          height={px}
          // the large logo sits in the company header, above the fold: load it at once
          loading={size === 'lg' ? 'eager' : 'lazy'}
          fetchPriority={size === 'lg' ? 'high' : 'auto'}
          decoding="async"
          draggable={false}
          className="h-auto max-h-full w-auto max-w-full object-contain"
          onError={() => setFailed(logoUrl)}
          // a wide wordmark is unreadable in a small square tile: the monogram reads better there
          onLoad={(e) => {
            const i = e.currentTarget
            if (size !== 'lg' && i.naturalHeight > 0 && i.naturalWidth / i.naturalHeight > 2.5) setFailed(logoUrl)
          }}
        />
      </span>
    )
  }
  return (
    <span
      className={cn('grid shrink-0 place-items-center bg-muted font-mono font-medium text-muted-foreground', box, size === 'lg' ? 'border text-sm' : 'text-2xs', className)}
      aria-hidden="true"
      data-logo="monogram"
    >
      {monogram(name)}
    </span>
  )
}

/* ---------- logos for list views whose API rows carry only a company id ---------- */

const known = new Map<string, string | null>() // id -> url (null = no logo)
const waiting = new Map<string, Set<() => void>>()
let queue = new Set<string>()
let timer: ReturnType<typeof setTimeout> | null = null

function flush() {
  timer = null
  const ids = [...queue]
  queue = new Set()
  for (let i = 0; i < ids.length; i += 200) {
    const chunk = ids.slice(i, i + 200)
    apiFetch(`${API_URL}/v1/logos?ids=${chunk.join(',')}`)
      .then((r) => (r.ok ? r.json() : { logos: {} }))
      .catch(() => ({ logos: {} }))
      .then((d: { logos: Record<string, { url: string }> }) => {
        for (const id of chunk) {
          known.set(id, d.logos[id]?.url ?? null)
          for (const fn of waiting.get(id) ?? []) fn()
          waiting.delete(id)
        }
      })
  }
}

function request(id: string, done: () => void) {
  const subs = waiting.get(id) ?? new Set()
  subs.add(done)
  waiting.set(id, subs)
  queue.add(id)
  if (!timer) timer = setTimeout(flush, 15) // gather all ids rendered in one pass into one request
  return () => { subs.delete(done) }
}

/** Looks up the logo by company id, batched (one /v1/logos request per rendered list), monogram meanwhile. */
export function CompanyLogoById({ id, name, size = 'sm', className }: { id: string; name: string; size?: Size; className?: string }) {
  const [url, setUrl] = useState<string | null | undefined>(() => known.get(id))
  useEffect(() => {
    if (known.has(id)) {
      setUrl(known.get(id))
      return
    }
    return request(id, () => setUrl(known.get(id)))
  }, [id])
  return <CompanyLogo name={name} logoUrl={url} size={size} className={className} />
}
