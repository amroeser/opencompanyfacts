import { useRouterState } from '@tanstack/react-router'
import { createContext, lazy, Suspense, useContext, useEffect, useMemo, useState } from 'react'
import type * as React from 'react'


/* ---------- recent items (this browser only) ---------- */
export interface Recent { to: string; label: string; kind: 'company' | 'page' | 'filing' }
const RECENT_KEY = 'of:recent'
export function readRecent(): Recent[] {
  try {
    const v = JSON.parse(localStorage.getItem(RECENT_KEY) ?? '[]')
    return Array.isArray(v) ? v.slice(0, 8) : []
  } catch {
    return []
  }
}
export function pushRecent(r: Recent) {
  try {
    const next = [r, ...readRecent().filter((x) => x.to !== r.to)].slice(0, 8)
    localStorage.setItem(RECENT_KEY, JSON.stringify(next))
  } catch {
    /* storage blocked: recent list stays empty */
  }
}

/* ---------- open/close state shared by header trigger and keyboard shortcut ---------- */
const loadPalette = () => import('./command-palette-body')
const Palette = lazy(() => loadPalette().then((m) => ({ default: m.Palette })))
const PaletteCtx = createContext<{ open: () => void; preload: () => void }>({ open: () => {}, preload: () => {} })
export const useCommandPalette = () => useContext(PaletteCtx)

/** Label of the palette shortcut for this platform: ⌘K on Apple devices, Ctrl K elsewhere (server render: Ctrl K). */
export function useShortcutLabel(): string {
  const [apple, setApple] = useState(false)
  useEffect(() => {
    const p = (navigator as Navigator & { userAgentData?: { platform?: string } }).userAgentData?.platform ?? navigator.platform ?? ''
    setApple(/mac|iphone|ipad|ipod/i.test(p))
  }, [])
  return apple ? '⌘K' : 'Ctrl\u00a0K'
}

function isTyping(el: EventTarget | null) {
  const t = el as HTMLElement | null
  return !!t && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))
}

export function CommandPaletteProvider({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  // opened by keyboard: no open/close animation (a shortcut used many times a day must feel instant)
  const [viaKeyboard, setViaKeyboard] = useState(false)
  const value = useMemo(() => ({ open: () => { setViaKeyboard(false); setOpen(true) }, preload: loadPalette }), [])
  const [used, setUsed] = useState(false)
  if (open && !used) setUsed(true)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setViaKeyboard(true)
        setOpen((o) => !o)
      } else if (e.key === '/' && !isTyping(e.target) && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault()
        setViaKeyboard(true)
        setOpen(true)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // remember visited company and filing pages for the "Recent" group
  const location = useRouterState({ select: (s) => s.location.pathname })
  useEffect(() => {
    const m = location.match(/^\/(companies|filings)\/([^/]+)/)
    if (!m || m[2] === '') return
    const t = setTimeout(() => {
      const label = document.title.split(' · ')[0] || m[2]
      if (/^(Company|Filing|Unternehmen|Bericht)$/.test(label)) return
      pushRecent({ to: `/${m[1]}/${m[2]}`, label, kind: m[1] === 'companies' ? 'company' : 'filing' })
    }, 1500)
    return () => clearTimeout(t)
  }, [location])

  return (
    <PaletteCtx.Provider value={value}>
      {children}
      {/* the palette (cmdk and its list) loads on first use, not with every page; hovering or focusing the
          header trigger starts the download early */}
      {used && (
        <Suspense fallback={null}>
          <Palette open={open} onOpenChange={setOpen} instant={viaKeyboard} />
        </Suspense>
      )}
    </PaletteCtx.Provider>
  )
}

