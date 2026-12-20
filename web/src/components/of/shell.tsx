import { type Lang, LANGS, type T, useLang, useT } from '#/lib/i18n'
import { Link, useRouterState } from '@tanstack/react-router'
import { ChevronDown, Menu, Monitor, Moon, Search, Sun } from 'lucide-react'
import type * as React from 'react'

import { cn } from '#/lib/utils'
import { Button } from '#/components/ui/button'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger,
} from '#/components/ui/dropdown-menu'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle, SheetTrigger } from '#/components/ui/sheet'
import { type Theme, useTheme } from '#/lib/theme'
import { CommandPaletteProvider, useCommandPalette, useShortcutLabel } from './command-palette'
import { NAV_GROUPS, type NavGroup, sectionLabel, useAvailableNav } from './nav-config'

const THEME_LABEL = (t: T): Record<Theme, string> => ({ system: t('system', 'System'), light: t('light', 'hell'), dark: t('dark', 'dunkel') })

export function ThemeToggle() {
  const t = useT()
  const { theme, setTheme } = useTheme()
  const label = THEME_LABEL(t)
  const next: Record<Theme, Theme> = { system: 'light', light: 'dark', dark: 'system' }
  const Icon = theme === 'dark' ? Moon : theme === 'light' ? Sun : Monitor
  return (
    <Button
      variant="ghost"
      size="icon"
      onClick={() => setTheme(next[theme])}
      aria-label={t(`Colour theme: ${label[theme]}. Switch to ${label[next[theme]]}`, `Farbschema: ${label[theme]}. Wechseln zu ${label[next[theme]]}`)}
      title={t(`Theme: ${label[theme]}`, `Farbschema: ${label[theme]}`)}
    >
      <Icon aria-hidden="true" />
    </Button>
  )
}

/** The site language: EN / DE, kept for every page and the reports (lib/i18n). */
export function LangToggle() {
  const [lang, setLang] = useLang()
  return (
    <fieldset className="flex items-center rounded-md border p-0.5">
      <legend className="sr-only">{lang === 'de' ? 'Sprache' : 'Language'}</legend>
      {LANGS.map((l) => (
        <button key={l} type="button" lang={l} aria-pressed={lang === l} onClick={() => setLang(l)}
          className={cn('h-7 min-w-8 rounded-sm px-1.5 font-mono text-xs uppercase transition-colors focus-visible:outline-2 focus-visible:outline-ring',
            lang === l ? 'bg-muted font-semibold text-foreground' : 'text-muted-foreground hover:text-foreground')}>
          {l}<span className="sr-only"> {l === 'de' ? 'Deutsch' : 'English'}</span>
        </button>
      ))}
    </fieldset>
  )
}

/** Wordmark: a page whose lines lead to a source dot ("every number has a source"). Own mark, drawn here;
 * the same geometry lives in design/brand/mark.svg and web/public/favicon.svg. */
function Wordmark() {
  const t = useT()
  return (
    <Link to="/" className="group inline-flex items-center gap-2 rounded-sm" aria-label={t('Open Company Facts home', 'Open Company Facts – Startseite')}>
      <svg viewBox="0 0 32 32" className="h-7 w-7 text-brand" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="20" height="24" rx="3.5" stroke="currentColor" strokeWidth="2.2" />
        <path d="M9 12h10M9 16.5h10M9 21h6" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" />
        <circle cx="24.5" cy="8" r="4.2" fill="currentColor" />
      </svg>
      <span className="font-display text-base leading-none font-semibold whitespace-nowrap sm:text-lg sm:leading-none" translate="no">Open Company Facts</span>
    </Link>
  )
}

function usePath() {
  return useRouterState({ select: (s) => s.location.pathname })
}

const isActive = (path: string, to: string) => path === to || path.startsWith(`${to}/`)

/** One header group: a button that opens a menu of pages with a one-line description each. */
function NavGroupMenu({ group, path }: { group: NavGroup; path: string }) {
  const active = group.items.some((i) => isActive(path, i.to))
  return (
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          className={cn(
            'relative h-10 gap-1 px-3 text-sm font-normal text-muted-foreground hover:text-foreground data-[state=open]:bg-muted data-[state=open]:text-foreground',
            active && 'font-medium text-foreground after:absolute after:inset-x-3 after:-bottom-[11px] after:h-0.5 after:bg-brand',
          )}
        >
          {group.label}
          <ChevronDown className="size-3.5 opacity-60" aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" sideOffset={10} className="w-80 p-1.5">
        {group.items.map((i) => (
          <DropdownMenuItem key={i.to} asChild className="cursor-pointer items-start rounded-md px-3 py-2.5">
            <Link to={i.to as '/'} preload="intent" aria-current={isActive(path, i.to) ? 'page' : undefined}>
              <span className="flex flex-col gap-0.5">
                <span className={cn('text-sm font-medium', isActive(path, i.to) && 'text-brand')}>{i.label}</span>
                <span className="text-xs leading-snug text-muted-foreground">{i.description}</span>
              </span>
            </Link>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function SearchTrigger() {
  const { open, preload } = useCommandPalette()
  const shortcut = useShortcutLabel()
  const t = useT()
  return (
    <>
      <button
        type="button"
        onClick={open}
        onPointerEnter={preload}
        onFocus={preload}
        className="hidden h-9 w-60 items-center gap-2 whitespace-nowrap rounded-md border bg-background px-3 text-sm text-muted-foreground transition-colors hover:border-border-strong hover:text-foreground lg:inline-flex"
        aria-keyshortcuts="Meta+K Control+K"
      >
        <Search className="size-4" aria-hidden="true" />
        <span className="min-w-0 flex-1 truncate text-left">{t('Search companies…', 'Unternehmen suchen …')}</span>
        <kbd className="shrink-0 rounded-sm border px-1.5 font-mono text-2xs">{shortcut}</kbd>
      </button>
      <Button variant="ghost" size="icon" className="lg:hidden" onClick={open} onPointerDown={preload} aria-label={t('Search companies and pages', 'Unternehmen und Seiten suchen')}>
        <Search aria-hidden="true" />
      </Button>
    </>
  )
}

export function Header() {
  const t = useT()
  const nav = useAvailableNav()
  const path = usePath()
  return (
    <header className="sticky top-0 z-30 border-b bg-background/95 backdrop-blur-md">
      <div className="mx-auto flex h-15 max-w-page items-center gap-4 px-4 lg:gap-6 lg:px-8">
        <Wordmark />
        <nav aria-label={t('Main', 'Hauptnavigation')} className="hidden md:block">
          <ul className="flex items-center gap-0.5">
            {nav.map((g) => <li key={g.id}><NavGroupMenu group={g} path={path} /></li>)}
          </ul>
        </nav>
        <div className="ml-auto flex items-center gap-1">
          <SearchTrigger />
          <LangToggle />
          <ThemeToggle />
          <Sheet>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" className="md:hidden" aria-label={t('Open menu', 'Menü öffnen')}>
                <Menu aria-hidden="true" />
              </Button>
            </SheetTrigger>
            <SheetContent side="right" className="w-80 overflow-y-auto overscroll-contain">
              <SheetHeader>
                <SheetTitle>{t('Menu', 'Menü')}</SheetTitle>
                <SheetDescription className="sr-only">{t('Main navigation', 'Hauptnavigation')}</SheetDescription>
              </SheetHeader>
              <nav aria-label={t('Main (mobile)', 'Hauptnavigation (mobil)')} className="space-y-5 px-4 pb-6">
                {nav.map((g) => (
                  <section key={g.id} aria-labelledby={`m-${g.id}`}>
                    <h2 id={`m-${g.id}`} className="mb-1 text-xs font-medium text-muted-foreground">{g.label}</h2>
                    <ul className="flex flex-col">
                      {g.items.map((i) => (
                        <li key={i.to}>
                          <Link
                            to={i.to as '/'}
                            className={cn('flex min-h-11 items-center rounded-md px-2 text-base hover:bg-muted', isActive(path, i.to) && 'font-medium text-brand')}
                            aria-current={isActive(path, i.to) ? 'page' : undefined}
                          >
                            {i.label}
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </section>
                ))}
              </nav>
            </SheetContent>
          </Sheet>
        </div>
      </div>
    </header>
  )
}

export function Footer() {
  const t = useT()
  const nav = useAvailableNav()
  return (
    <footer className="mt-24 border-t bg-muted/60">
      <div className="mx-auto grid max-w-page gap-10 px-4 py-12 text-sm sm:grid-cols-2 lg:grid-cols-[1.6fr_repeat(4,1fr)] lg:px-8">
        <div className="max-w-sm space-y-3">
          <Wordmark />
          <p className="text-muted-foreground">
            {t('Open-source filings and financial data for teaching and research. Read reports, search passages and cite the exact source.',
              'Offene Veröffentlichungen und Finanzdaten für Lehre und Forschung. Berichte lesen, Textstellen suchen und die genaue Quelle zitieren.')}
          </p>
        </div>
        {nav.map((g) => (
          <div key={g.id}>
            <h2 className="font-medium">{g.label}</h2>
            <ul className="mt-3 space-y-1 text-muted-foreground">
              {g.items.map((i) => <li key={i.to}><Link to={i.to as '/'} className="inline-flex min-h-6 items-center hover:text-foreground">{i.label}</Link></li>)}
            </ul>
          </div>
        ))}
      </div>
      <div className="border-t">
        <p className="mx-auto max-w-page px-4 py-4 text-xs text-muted-foreground lg:px-8">
          {t('Code under AGPL-3.0. Data from public registers (SEC EDGAR, filings.xbrl.org, GLEIF, issuer websites); every page names its source and licence.',
            'Code unter AGPL-3.0. Daten aus öffentlichen Registern (SEC EDGAR, filings.xbrl.org, GLEIF, Websites der Emittenten); jede Seite nennt Quelle und Lizenz.')}{' '}<a href="https://github.com/amroeser/opencompanyfacts" className="underline underline-offset-2 hover:text-foreground">{t('Source code', 'Quellcode')}</a>.{' '}
          {t('Scores, valuations and reports are educational material, not investment advice or a recommendation to buy, hold or sell any security.',
            'Bewertungen, Scores und Berichte sind Lehrmaterial, keine Anlageberatung und keine Empfehlung zum Kauf, Halten oder Verkauf eines Wertpapiers.')}{' '}
          {t('Open Company Facts is not affiliated with Open Food Facts or its sister projects, the SEC, XBRL International, GLEIF, any index provider or any issuer.',
            'Open Company Facts steht in keiner Verbindung zu Open Food Facts oder dessen Schwesterprojekten, der SEC, XBRL International, GLEIF, einem Indexanbieter oder einem Emittenten.')} <Link to="/design" className="underline underline-offset-2 hover:text-foreground">{t('Design system', 'Designsystem')}</Link>
        </p>
      </div>
    </footer>
  )
}

export interface Crumb { label: string; to?: string }

/** Automatic breadcrumbs from the path; pages with their own (company pages, investor pages) are skipped. */
function autoCrumbs(path: string, t: T, lang: Lang): Crumb[] | null {
  if (path === '/' || path === '/design' || /^\/companies\/[^/]+/.test(path) || /^\/managers\/[^/]+/.test(path) || /^\/funds\/[^/]+/.test(path)) return null
  const exact = NAV_GROUPS.flatMap((g) => g.items).find((i) => i.to === path.replace(/\/$/, ''))
  if (exact) return [{ label: t('Home', 'Start'), to: '/' }, { label: lang === 'de' ? exact.label_de ?? exact.label : exact.label }]
  const [, first, second] = path.split('/')
  if (!first) return null
  const label = sectionLabel(first, lang) ?? first.charAt(0).toUpperCase() + first.slice(1)
  const crumbs: Crumb[] = [{ label: t('Home', 'Start'), to: '/' }]
  if (second) {
    const raw = decodeURIComponent(second)
    const leaf = first === 'filings' ? t('Filing', 'Veröffentlichung')
      : first === 'macro' || first === 'indices' ? raw.toUpperCase()
      : raw.charAt(0).toUpperCase() + raw.slice(1)
    crumbs.push({ label, to: `/${first}` })
    crumbs.push({ label: leaf })
  } else {
    crumbs.push({ label })
  }
  return crumbs
}

export function Breadcrumbs({ items }: { items: Crumb[] }) {
  const t = useT()
  return (
    <nav aria-label={t('Breadcrumb', 'Brotkrümelnavigation')} className="mb-4">
      <ol className="flex flex-wrap items-center gap-1.5 text-sm text-muted-foreground">
        {items.map((c, i) => (
          <li key={`${c.label}-${i}`} className="flex min-w-0 items-center gap-1.5">
            {i > 0 && <span aria-hidden="true" className="text-subtle">/</span>}
            {c.to && i < items.length - 1
              ? <Link to={c.to as '/'} className="inline-flex min-h-6 items-center hover:text-foreground">{c.label}</Link>
              : <span aria-current={i === items.length - 1 ? 'page' : undefined} className={cn(i === items.length - 1 ? 'max-w-[40ch] truncate text-foreground' : 'inline-flex min-h-6 items-center')}>{c.label}</span>}
          </li>
        ))}
      </ol>
    </nav>
  )
}

/**
 * Page frame. `bleed` lets a page own its full width (e.g. the home hero);
 * everything else gets the standard container.
 */
export function Page({ children, bleed = false, crumbs }: { children: React.ReactNode; bleed?: boolean; crumbs?: Crumb[] | false }) {
  const t = useT()
  const [lang] = useLang()
  const path = usePath()
  const items = crumbs === false ? null : crumbs ?? autoCrumbs(path, t, lang)
  return (
    <CommandPaletteProvider>
      <Header />
      <main id="content" className={cn(!bleed && 'mx-auto max-w-page px-4 py-8 lg:px-8')}>
        {items && (bleed ? <div className="mx-auto max-w-page px-4 pt-6 lg:px-8"><Breadcrumbs items={items} /></div> : <Breadcrumbs items={items} />)}
        {children}
      </main>
      <Footer />
    </CommandPaletteProvider>
  )
}
