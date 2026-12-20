/** The site language (English or German): one setting for every page, the glossary and the PDF reports.
 *
 *  Chosen in the header; kept in the cookie `lang` so the server renders the page in it already (no English flash).
 *  Without a choice: the browser's Accept-Language (German for de-*), else English.
 *
 *  In a component:  const t = useT();  t('Annual reports', 'Geschäftsberichte')
 *  English first, German second, side by side in the code, like L(de, en) in the Python reports. Numbers, codes and
 *  names from the data are not translated. */
import { createIsomorphicFn } from '@tanstack/react-start'
import { getCookie, getRequestHeader, setCookie } from '@tanstack/react-start/server'
import { useQueryClient } from '@tanstack/react-query'
import { Fragment, createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'

export type Lang = 'en' | 'de'
export const LANGS: Lang[] = ['en', 'de']

const COOKIE = 'lang'
const EVENT = 'of-lang'
const OLD_KEY = 'of-glossary-lang'     // the glossary's own choice before the site had a language

const valid = (v: unknown): v is Lang => v === 'en' || v === 'de'
const fromHeader = (h: string | null | undefined): Lang => ((h ?? '').trim().toLowerCase().startsWith('de') ? 'de' : 'en')

function clientCookie(): string | undefined {
  return document.cookie.split('; ').find((c) => c.startsWith(`${COOKIE}=`))?.slice(COOKIE.length + 1)
}

function clientLang(): Lang {
  const c = clientCookie()
  if (valid(c)) return c
  let saved: string | null = null
  try { saved = window.localStorage.getItem(OLD_KEY) } catch { /* storage blocked */ }
  return valid(saved) ? saved : fromHeader(navigator.language)
}

/** The language of this request (server) or this tab (client). On the server without a cookie, it is set from the
 *  Accept-Language header, so the client reads the same language when it hydrates. */
export const detectLang = createIsomorphicFn()
  .server((): Lang => {
    const c = getCookie(COOKIE)
    if (valid(c)) return c
    const l = fromHeader(getRequestHeader('accept-language'))
    setCookie(COOKIE, l, { path: '/', maxAge: 60 * 60 * 24 * 365, sameSite: 'lax' })
    return l
  })
  .client((): Lang => clientLang())

function store(l: Lang) {
  document.cookie = `${COOKIE}=${l}; path=/; max-age=${60 * 60 * 24 * 365}; samesite=lax`
  try { window.localStorage.setItem(OLD_KEY, l) } catch { /* storage blocked */ }
  document.documentElement.lang = l
  window.dispatchEvent(new CustomEvent(EVENT, { detail: l }))
}

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void }>({ lang: 'en', setLang: () => {} })

export function LangProvider({ initial, children }: { initial: Lang; children: React.ReactNode }) {
  const [lang, set] = useState<Lang>(initial)
  useEffect(() => {
    const on = (e: Event) => { const l = (e as CustomEvent).detail; if (valid(l)) set(l) }
    const other = () => set(clientLang())        // a choice made in another tab
    window.addEventListener(EVENT, on)
    window.addEventListener('storage', other)
    return () => { window.removeEventListener(EVENT, on); window.removeEventListener('storage', other) }
  }, [])
  const qc = useQueryClient()
  const first = useRef(true)
  useEffect(() => {
    if (first.current) { first.current = false; return }
    void qc.invalidateQueries()          // the server's texts in the new language
  }, [lang, qc])
  const setLang = useCallback((l: Lang) => store(l), [])
  const value = useMemo(() => ({ lang, setLang }), [lang, setLang])
  // keyed by the language: a switch writes every number and date again, also in components that read no text
  return <Ctx.Provider value={value}><Fragment key={lang}>{children}</Fragment></Ctx.Provider>
}

/** [language, set language] */
export function useLang(): [Lang, (l: Lang) => void] {
  const { lang, setLang } = useContext(Ctx)
  return [lang, setLang]
}

/** The text in the site language: t(english, german). */
export type T = (en: string, de: string) => string
export function useT(): T {
  const { lang } = useContext(Ctx)
  return useCallback((en: string, de: string) => (lang === 'de' ? de : en), [lang])
}

/** For code outside React (a fetch error, a chart label, a head() title): the language of this request on the server
 *  (cookie, else Accept-Language), of this tab in the browser, so server and client render the same text. */
export const currentLang = createIsomorphicFn()
  .server((): Lang => {
    const c = getCookie(COOKIE)
    return valid(c) ? c : fromHeader(getRequestHeader('accept-language'))
  })
  .client((): Lang => clientLang())
/** The locale numbers and dates are written in: German "1.234,5" in the German site, else English "1,234.5". */
export function numLocale(): string {
  return currentLang() === 'de' ? 'de-DE' : 'en'
}

/** Amount scale words: "bn" / "Mrd.", "m" / "Mio.", "tn" / "Bio.", "k" / "Tsd.". */
export function scale(unit: 'tn' | 'bn' | 'm' | 'k'): string {
  if (currentLang() !== 'de') return unit
  return { tn: 'Bio.', bn: 'Mrd.', m: 'Mio.', k: 'Tsd.' }[unit]
}

/** fetch for the API: sends the site language (Accept-Language), so the server writes its labels, notes and reasons in
 *  it (app/i18n.py). On the server it is the request's language, in the browser the tab's. */
export function apiFetch(url: string, init?: RequestInit): Promise<Response> {
  const headers = new Headers(init?.headers)
  if (!headers.has('Accept-Language')) headers.set('Accept-Language', currentLang())
  return fetch(url, { ...init, headers })
}

export function tr(en: string, de: string): string {
  return currentLang() === 'de' ? de : en
}

/** A country by its ISO code in the site language ("DE" -> "Deutschland"); the server knows English names only. */
export function regionName(code: string | null | undefined, fallback: string | null | undefined, lang: Lang): string | null {
  if (!code || code.length !== 2) return fallback ?? code ?? null
  try { return new Intl.DisplayNames([lang], { type: 'region' }).of(code.toUpperCase()) ?? fallback ?? code } catch { return fallback ?? code }
}
