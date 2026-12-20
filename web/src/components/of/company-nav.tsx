/* Company page navigation: 6 sections, each with a secondary pill navigation.
 * Desktop: primary section links + pills for the pages of the active section.
 * Mobile (< md): one disclosure button that opens the grouped list of page links (scales to any number of pages, no
 * sideways scrolling; links, not a <select> that navigates on change).
 * Selected styles, one per level: sections = underline tabs, pages of a section = soft pills, options inside a page
 * = grey segmented control.
 * All entries are real links (deep-linkable, back button, no JS needed for the desktop version). URLs are unchanged.
 * Rationale: */
import { Link, useRouterState } from '@tanstack/react-router'
import { ChevronDown } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { numLocale, useLang, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { CompanyLogo } from './company-logo'

type PageTo =
  | '/companies/$slug'
  | '/companies/$slug/financials'
  | '/companies/$slug/kpis/$code'
  | '/companies/$slug/dividends'
  | '/companies/$slug/debt'
  | '/companies/$slug/analysis'
  | '/companies/$slug/valuation'
  | '/companies/$slug/peers'
  | '/companies/$slug/research'
  | '/companies/$slug/decision'
  | '/companies/$slug/market'
  | '/companies/$slug/ownership'
  | '/companies/$slug/regulation'
  | '/companies/$slug/procurement'
  | '/companies/$slug/filings'
  | '/companies/$slug/news'

export interface SectionPage {
  to: PageTo
  /** path segment after /companies/<slug> that marks this page as active ('' = overview) */
  match: string
  label: string
  label_de?: string
  /** fixed extra params (KPIs open on revenue; the KPI page has its own metric switch) */
  code?: string
}
export interface Section { key: string; label: string; label_de?: string; pages: SectionPage[] }

export const COMPANY_SECTIONS: Section[] = [
  { key: 'overview', label: 'Overview', label_de: 'Überblick', pages: [{ to: '/companies/$slug', match: '', label: 'Overview', label_de: 'Überblick' }] },
  {
    key: 'financials', label: 'Financials', label_de: 'Finanzen', pages: [
      { to: '/companies/$slug/financials', match: 'financials', label: 'Statements', label_de: 'Abschlüsse' },
      { to: '/companies/$slug/kpis/$code', match: 'kpis', label: 'KPIs', label_de: 'Kennzahlen', code: 'revenue' },
      { to: '/companies/$slug/dividends', match: 'dividends', label: 'Dividends', label_de: 'Dividenden' },
      { to: '/companies/$slug/debt', match: 'debt', label: 'Debt & securities', label_de: 'Schulden & Wertpapiere' },
    ],
  },
  {
    key: 'valuation', label: 'Valuation', label_de: 'Bewertung', pages: [
      { to: '/companies/$slug/analysis', match: 'analysis', label: 'DCF & fair value', label_de: 'DCF & fairer Wert' },
      { to: '/companies/$slug/valuation', match: 'valuation', label: 'Workbench', label_de: 'Werkbank' },
      { to: '/companies/$slug/peers', match: 'peers', label: 'Peers', label_de: 'Vergleichsunternehmen' },
    ],
  },
  {
    key: 'research', label: 'Research', label_de: 'Research', pages: [
      { to: '/companies/$slug/research', match: 'research', label: 'AI report', label_de: 'KI-Bericht' },
      { to: '/companies/$slug/decision', match: 'decision', label: 'Decision support', label_de: 'Entscheidungshilfe' },
      { to: '/companies/$slug/market', match: 'market', label: 'Market view', label_de: 'Marktsicht' },
    ],
  },
  {
    key: 'ownership', label: 'Ownership & governance', label_de: 'Eigentümer & Governance', pages: [
      { to: '/companies/$slug/ownership', match: 'ownership', label: 'Ownership', label_de: 'Eigentümer' },
      { to: '/companies/$slug/regulation', match: 'regulation', label: 'Regulation', label_de: 'Regulierung' },
      { to: '/companies/$slug/procurement', match: 'procurement', label: 'Public contracts', label_de: 'Öffentliche Aufträge' },
    ],
  },
  {
    key: 'documents', label: 'Documents', label_de: 'Dokumente', pages: [
      { to: '/companies/$slug/filings', match: 'filings', label: 'Filings', label_de: 'Berichte' },
      { to: '/companies/$slug/news', match: 'news', label: 'News', label_de: 'Nachrichten' },
    ],
  },
]

/** First path segment after /companies/<slug>, '' on the overview. */
export function useCompanySegment(slug: string): string {
  const pathname = useRouterState({ select: (s) => s.location.pathname })
  const rest = pathname.split(`/companies/${slug}`)[1] ?? ''
  return rest.replace(/^\//, '').split('/')[0] ?? ''
}

export function activeOf(segment: string): { section?: Section; page?: SectionPage } {
  for (const s of COMPANY_SECTIONS) {
    const page = s.pages.find((p) => p.match === segment)
    if (page) return { section: s, page }
  }
  return {}
}

function pageParams(slug: string, p: SectionPage) {
  return (p.code ? { slug, code: p.code } : { slug }) as { slug: string; code: string }
}

export function CompanySectionNav({ slug, name, logoUrl, filingsCount, priceLabel }: {
  slug: string; name: string; logoUrl?: string | null; filingsCount: number; priceLabel?: string | null
}) {
  const segment = useCompanySegment(slug)
  const { section, page } = activeOf(segment)
  const t = useT()
  const [lang] = useLang()
  const L = (x: { label: string; label_de?: string }) => (lang === 'de' ? x.label_de ?? x.label : x.label)

  // mobile menu: close after a page was chosen
  const menu = useRef<HTMLDetailsElement>(null)
  // biome-ignore lint/correctness/useExhaustiveDependencies: close whenever the page changes
  useEffect(() => { menu.current?.removeAttribute('open') }, [segment])

  // compact identity appears in the bar once the page header has scrolled away
  const sentinel = useRef<HTMLDivElement>(null)
  const [stuck, setStuck] = useState(false)
  useEffect(() => {
    const el = sentinel.current
    if (!el || typeof IntersectionObserver === 'undefined') return
    const io = new IntersectionObserver(([e]) => setStuck(!e.isIntersecting), { rootMargin: '-64px 0px 0px 0px' })
    io.observe(el)
    return () => io.disconnect()
  }, [])

  return (
    <>
      <div ref={sentinel} aria-hidden="true" className="h-px" />
      {/* flush with the content column: the rule ends where the content ends, the first tab label starts on its edge */}
      <div data-sticky-subnav="" className="sticky top-15 z-20 mt-6 border-b bg-background/95 backdrop-blur-md">
        {/* desktop: primary sections */}
        <nav aria-label={t('Company sections', 'Unternehmensbereiche')} className="hidden md:block">
          <div className="relative flex items-center">
            <div
              // at the right end of the bar, out of the tabs' flow: it fades and lifts in (opacity and transform only), so
              // the tabs never slide or sit under it. Visibility goes with the fade: hidden text is skipped by screen
              // readers and contrast checks, never half-faded. Wide screens only, where the tabs leave the room.
              className={cn('absolute inset-y-0 right-0 hidden max-w-64 min-w-0 items-center gap-2 transition-[opacity,transform,visibility] duration-200 ease-(--ease-brand) motion-reduce:transition-none lg:flex',
                stuck ? 'visible translate-y-0 opacity-100' : 'invisible pointer-events-none translate-y-1 opacity-0')}
              aria-hidden={!stuck}
            >
              <CompanyLogo name={name} logoUrl={logoUrl} size="sm" />
              <span className="truncate text-sm font-semibold">{name}</span>
              {/* foreground, not muted: the bar is translucent, and muted text over scrolled content can fall below 4.5:1 */}
              {priceLabel && <span className="shrink-0 font-mono text-xs text-foreground">{priceLabel}</span>}
            </div>
            <ul className="-mb-px flex min-w-0 gap-5 lg:gap-6">
              {COMPANY_SECTIONS.map((s) => {
                const first = s.pages[0]
                const isActive = s === section
                return (
                  <li key={s.key}>
                    <Link
                      to={first.to}
                      params={pageParams(slug, first)}
                      preload="intent"
                      aria-current={isActive ? (s.pages.length === 1 ? 'page' : 'true') : undefined}
                      className={cn(
                        'inline-flex h-11 items-center gap-2 whitespace-nowrap border-b-2 text-sm font-medium transition-colors duration-150',
                        isActive ? 'border-brand text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground',
                      )}
                    >
                      {L(s)}
                      {s.key === 'documents' && (
                        <span className="rounded-sm bg-muted px-1.5 font-mono text-xs text-muted-foreground">
                          {filingsCount.toLocaleString(numLocale())}
                        </span>
                      )}
                    </Link>
                  </li>
                )
              })}
            </ul>
          </div>
        </nav>

        {/* mobile: a button that opens the grouped page links */}
        <details
          ref={menu}
          className="group relative py-2 md:hidden"
          onKeyDown={(e) => {
            if (e.key === 'Escape' && menu.current?.open) {
              menu.current.removeAttribute('open')
              menu.current.querySelector('summary')?.focus()
            }
          }}
        >
          <summary className="flex h-11 cursor-pointer list-none items-center gap-2 rounded-md border border-input bg-background px-3 text-sm [&::-webkit-details-marker]:hidden">
            <span className="sr-only">{t('Company section: ', 'Unternehmensbereich: ')}</span>
            <span className="min-w-0 flex-1 truncate">
              {section ? (
                <>
                  <span className={cn(section.pages.length > 1 && 'text-muted-foreground')}>{L(section)}</span>
                  {section.pages.length > 1 && page && <span> / {L(page)}</span>}
                </>
              ) : t('Choose a section', 'Bereich wählen')}
            </span>
            <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform duration-150 group-open:rotate-180" aria-hidden="true" />
          </summary>
          <nav aria-label={t('Company sections', 'Unternehmensbereiche')} className="absolute inset-x-0 top-full z-30 max-h-[70vh] overflow-y-auto overscroll-contain rounded-md border bg-popover p-1.5 shadow-pop">
            <ul>
              {COMPANY_SECTIONS.map((s) => (
                <li key={s.key}>
                  {s.pages.length > 1 && <p className="px-2.5 pt-2.5 pb-1 text-xs font-medium text-muted-foreground">{L(s)}</p>}
                  <ul>
                    {s.pages.map((p) => (
                      <li key={p.match}>
                        <Link
                          to={p.to}
                          params={pageParams(slug, p)}
                          aria-current={p === page ? 'page' : undefined}
                          onClick={() => menu.current?.removeAttribute('open')}
                          className={cn('flex min-h-11 items-center justify-between gap-2 rounded-sm px-2.5 text-sm hover:bg-muted',
                            p === page && 'bg-brand-soft font-medium')}
                        >
                          {s.pages.length > 1 ? L(p) : L(s)}
                          {p.match === 'filings' && <span className="font-mono text-xs text-muted-foreground">{filingsCount.toLocaleString(numLocale())}</span>}
                        </Link>
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          </nav>
        </details>
      </div>

      {/* desktop: pages of the active section */}
      {section && section.pages.length > 1 && (
        <nav aria-label={t(`${L(section)} pages`, `Seiten: ${L(section)}`)} className="mt-4 hidden md:block">
          <ul className="flex flex-wrap gap-1">
            {section.pages.map((p) => {
              const isActive = p === page
              return (
                <li key={p.match}>
                  <Link
                    to={p.to}
                    params={pageParams(slug, p)}
                    preload="intent"
                    aria-current={isActive ? 'page' : undefined}
                    className={cn(
                      'inline-flex h-9 items-center rounded-full px-4 text-sm transition-colors duration-150',
                      isActive ? 'bg-brand-soft font-medium text-foreground' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
                    )}
                  >
                    {L(p)}
                  </Link>
                </li>
              )
            })}
          </ul>
        </nav>
      )}
    </>
  )
}
