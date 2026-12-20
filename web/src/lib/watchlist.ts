/**
 * Local-first watchlist and portfolio: stored only in this browser (localStorage), no account, nothing sent
 * to the server except the positions for a single analytics request. Every access is wrapped in try/catch
 * because storage can be blocked (private mode, disabled site data).
 */
import { useCallback, useEffect, useState } from 'react'

export interface WatchItem { slug: string; name: string; added: string }
export interface Position { slug: string; name: string; shares: number; buy_price?: number | null; price?: number | null }

const WATCH_KEY = 'of.watchlist.v1'
const PORT_KEY = 'of.portfolio.v1'
const EVENT = 'of-local-change'

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

function write<T>(key: string, value: T): boolean {
  try {
    localStorage.setItem(key, JSON.stringify(value))
    window.dispatchEvent(new CustomEvent(EVENT, { detail: key }))
    return true
  } catch {
    return false
  }
}

function useLocal<T>(key: string, fallback: T) {
  const [value, setValue] = useState<T>(fallback)
  const [available, setAvailable] = useState(true)
  useEffect(() => {
    setValue(read(key, fallback))
    try {
      localStorage.getItem(key)
    } catch {
      setAvailable(false)
    }
    const onChange = (e: Event) => {
      if ((e as CustomEvent).detail === key) setValue(read(key, fallback))
    }
    const onStorage = (e: StorageEvent) => {
      if (e.key === key) setValue(read(key, fallback))
    }
    window.addEventListener(EVENT, onChange)
    window.addEventListener('storage', onStorage)
    return () => {
      window.removeEventListener(EVENT, onChange)
      window.removeEventListener('storage', onStorage)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  const save = useCallback((next: T) => {
    setValue(next)
    if (!write(key, next)) setAvailable(false)
  }, [key])
  return { value, save, available }
}

export function useWatchlist() {
  const { value, save, available } = useLocal<WatchItem[]>(WATCH_KEY, [])
  const has = (slug: string) => value.some((w) => w.slug === slug)
  const toggle = (slug: string, name: string) =>
    save(has(slug) ? value.filter((w) => w.slug !== slug) : [...value, { slug, name, added: new Date().toISOString().slice(0, 10) }])
  const remove = (slug: string) => save(value.filter((w) => w.slug !== slug))
  return { items: value, has, toggle, remove, replace: save, available }
}

export function usePortfolio() {
  const { value, save, available } = useLocal<Position[]>(PORT_KEY, [])
  const upsert = (p: Position) => save([...value.filter((x) => x.slug !== p.slug), p])
  const remove = (slug: string) => save(value.filter((x) => x.slug !== slug))
  return { positions: value, upsert, remove, replace: save, available }
}

/** Download a JSON file built in the browser (export of watchlist/portfolio). */
export function downloadJson(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
