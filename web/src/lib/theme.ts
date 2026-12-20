import { useCallback, useEffect, useState } from 'react'

export type Theme = 'light' | 'dark' | 'system'
const KEY = 'theme'

/** Inline script for <head>: applies a stored theme before first paint (no flash). */
export const themeInitScript = `try{var t=localStorage.getItem('${KEY}');if(t==='light'||t==='dark'){document.documentElement.classList.add(t)}}catch(e){}`

function systemPrefersDark(): boolean {
  return typeof window !== 'undefined' && window.matchMedia('(prefers-color-scheme: dark)').matches
}

function apply(theme: Theme) {
  const el = document.documentElement
  el.classList.remove('light', 'dark')
  if (theme !== 'system') el.classList.add(theme)
}

/** Theme state: 'system' follows prefers-color-scheme; light/dark set a class on <html>. */
export function useTheme() {
  const [theme, setThemeState] = useState<Theme>('system')
  const [resolved, setResolved] = useState<'light' | 'dark'>('light')

  useEffect(() => {
    let stored: Theme = 'system'
    try {
      const t = localStorage.getItem(KEY)
      if (t === 'light' || t === 'dark') stored = t
    } catch {
      /* storage blocked: stay on system */
    }
    setThemeState(stored)
    setResolved(stored === 'system' ? (systemPrefersDark() ? 'dark' : 'light') : stored)
  }, [])

  const setTheme = useCallback((next: Theme) => {
    setThemeState(next)
    apply(next)
    setResolved(next === 'system' ? (systemPrefersDark() ? 'dark' : 'light') : next)
    try {
      if (next === 'system') localStorage.removeItem(KEY)
      else localStorage.setItem(KEY, next)
    } catch {
      /* ignore */
    }
  }, [])

  return { theme, resolved, setTheme }
}
