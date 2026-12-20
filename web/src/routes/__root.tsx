import { HeadContent, Scripts, createRootRouteWithContext } from '@tanstack/react-router'
import { TanStackRouterDevtoolsPanel } from '@tanstack/react-router-devtools'
import { TanStackDevtools } from '@tanstack/react-devtools'
import type { QueryClient } from '@tanstack/react-query'

import TanStackQueryDevtools from '../integrations/tanstack-query/devtools'
import { TooltipProvider } from '#/components/ui/tooltip'
import { Toaster } from '#/components/ui/sonner'
import { BackgroundReports } from '#/lib/background-reports'
import { themeInitScript } from '#/lib/theme'
import { detectLang, LangProvider, type Lang } from '#/lib/i18n'
import { NotFound } from '#/components/of/not-found'
import appCss from '../styles.css?url'
// the Latin subset of the variable sans: preloaded so headlines do not reflow when the web font arrives
import plexSansLatin from '@fontsource-variable/ibm-plex-sans/files/ibm-plex-sans-latin-wdth-normal.woff2?url'
// and the Latin regular of the mono (figures, codes, breadcrumbs): the same file the @fontsource 400 face loads
import plexMonoLatin from '@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-400-normal.woff2?url'
import { useEffect } from 'react'

// --of-bg light / dark as hex (meta tags cannot read CSS tokens)
const THEME_COLOR = { light: '#ffffff', dark: '#0d1013' } as const

/** A theme picked in the app (.light / .dark on <html>) wins over the OS scheme for the browser chrome too:
 *  both theme-color metas then carry that theme's colour; without a class they follow their media query again. */
function useThemeColor() {
  useEffect(() => {
    const html = document.documentElement
    const sync = () => {
      const picked = html.classList.contains('dark') ? 'dark' : html.classList.contains('light') ? 'light' : null
      for (const m of document.querySelectorAll<HTMLMetaElement>('meta[name="theme-color"]')) {
        const own = m.media.includes('dark') ? 'dark' : 'light'
        m.content = THEME_COLOR[picked ?? own]
      }
    }
    sync()
    const mo = new MutationObserver(sync)
    mo.observe(html, { attributes: true, attributeFilter: ['class'] })
    return () => mo.disconnect()
  }, [])
}

interface RouterContext {
  queryClient: QueryClient
  lang?: Lang
}

export const Route = createRootRouteWithContext<RouterContext>()({
  beforeLoad: () => ({ lang: detectLang() }),
  // the language from this route's context (set in beforeLoad), so the server writes the description in it too
  head: ({ match }) => ({
    meta: [
      { charSet: 'utf-8' },
      { name: 'viewport', content: 'width=device-width, initial-scale=1' },
      { title: 'Open Company Facts' },
      {
        name: 'description',
        content: match.context.lang === 'de'
          ? 'Offene Unternehmensberichte und Finanzdaten für Lehre und Forschung.'
          : 'Open-source filings and financial data for teaching and research.',
      },
      { property: 'og:title', content: 'Open Company Facts' },
      { property: 'og:image', content: '/og.png' },
    ],
    links: [
      { rel: 'preload', href: plexSansLatin, as: 'font', type: 'font/woff2', crossOrigin: 'anonymous' },
      { rel: 'preload', href: plexMonoLatin, as: 'font', type: 'font/woff2', crossOrigin: 'anonymous' },
      { rel: 'stylesheet', href: appCss },
      { rel: 'icon', type: 'image/svg+xml', href: '/favicon.svg' },
      { rel: 'apple-touch-icon', href: '/icon-1024.png' },
      // agent discovery (routes/llms[.]txt.ts): what this instance offers, as Markdown for language models
      { rel: 'alternate', type: 'text/markdown', href: '/llms.txt', title: 'llms.txt' },
    ],
  }),
  shellComponent: RootDocument,
  notFoundComponent: NotFound,
})

function RootDocument({ children }: { children: React.ReactNode }) {
  useThemeColor()
  const lang = Route.useRouteContext({ select: (c) => c.lang }) ?? 'en'
  const de = lang === 'de'
  return (
    <html lang={lang} suppressHydrationWarning>
      <head>
        {/* biome-ignore lint/security/noDangerouslySetInnerHtml: static theme bootstrap, no user input */}
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
        <HeadContent />
        {/* browser chrome matches the page background. Written here, not in head(): HeadContent keeps one meta per
            name, which dropped the light one */}
        <meta name="theme-color" content={THEME_COLOR.light} media="(prefers-color-scheme: light)" />
        <meta name="theme-color" content={THEME_COLOR.dark} media="(prefers-color-scheme: dark)" />
      </head>
      <body>
        <a
          href="#content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-primary focus:px-4 focus:py-2 focus:text-primary-foreground"
        >
          {de ? 'Zum Inhalt springen' : 'Skip to content'}
        </a>
        <LangProvider initial={lang}>
          <TooltipProvider delayDuration={300}>{children}</TooltipProvider>
          <Toaster />
          <BackgroundReports />
        </LangProvider>
        {import.meta.env.DEV && (
          <TanStackDevtools
            config={{ position: 'bottom-right' }}
            plugins={[{ name: 'Router', render: <TanStackRouterDevtoolsPanel /> }, TanStackQueryDevtools]}
          />
        )}
        <Scripts />
      </body>
    </html>
  )
}
