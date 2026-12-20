/**
 * Information architecture: one source for the header menu, the mobile menu, the command palette,
 * the footer sitemap and the automatic breadcrumbs. Items whose route does not exist (yet) are
 * hidden at runtime (see `useAvailableNav`).
 */
import { useRouter } from '@tanstack/react-router'

import { type Lang, useLang } from '#/lib/i18n'

export interface NavItem {
  to: string
  label: string
  description: string
  /** German label and description (the site language picks one; `label` stays the English one in NAV_GROUPS) */
  label_de?: string
  description_de?: string
  /** extra words the command palette should match */
  keywords?: string
}

export interface NavGroup {
  id: string
  label: string
  label_de?: string
  items: NavItem[]
}

export const NAV_GROUPS: NavGroup[] = [
  {
    id: 'explore',
    label: 'Explore',
    label_de: 'Entdecken',
    items: [
      { to: '/companies', label: 'Companies', description: 'Every issuer, with filters by country, industry and data', label_de: 'Unternehmen', description_de: 'Alle Emittenten, filterbar nach Land, Branche und Daten', keywords: 'issuers directory' },
      { to: '/indices', label: 'Indices', description: 'DAX, MDAX, SDAX, S&P 500 and other index members', label_de: 'Indizes', description_de: 'Mitglieder von DAX, MDAX, SDAX, S&P 500 und weiteren Indizes', keywords: 'dax mdax sdax constituents' },
      { to: '/funds', label: 'Funds and ETFs', description: 'Look through fund portfolios from N-PORT filings', label_de: 'Fonds und ETFs', description_de: 'Fondsportfolios aus N-PORT-Meldungen durchleuchten', keywords: 'etf mutual fund n-port look-through overlap holdings' },
      { to: '/managers', label: 'Investors', description: 'Institutional portfolios from 13F filings', label_de: 'Investoren', description_de: 'Institutionelle Portfolios aus 13F-Meldungen', keywords: '13f holdings managers superinvestors' },
      { to: '/oics', label: 'Industries', description: 'Open industry classification tree with companies', label_de: 'Branchen', description_de: 'Offene Branchenklassifikation mit Unternehmen', keywords: 'oics sector classification' },
      { to: '/filings', label: 'Filings', description: 'Latest reports with type, format and date filters', label_de: 'Berichte', description_de: 'Neueste Berichte, filterbar nach Art, Format und Datum', keywords: 'reports documents annual' },
      { to: '/search', label: 'Search passages', description: 'Full-text and semantic search with page citations', label_de: 'Textsuche', description_de: 'Volltext- und semantische Suche mit Seitenangaben', keywords: 'full text find quote' },
    ],
  },
  {
    id: 'analyse',
    label: 'Analyse',
    label_de: 'Analysieren',
    items: [
      { to: '/screener', label: 'Screener', description: 'Filter companies by ratios, scores and fundamentals', label_de: 'Screener', description_de: 'Unternehmen nach Kennzahlen, Scores und Fundamentaldaten filtern', keywords: 'filter ratios scores piotroski' },
      { to: '/macro', label: 'Macro', description: 'Rates, inflation, growth and markets by country', label_de: 'Makro', description_de: 'Zinsen, Inflation, Wachstum und Märkte nach Ländern', keywords: 'economy gdp inflation rates' },
      { to: '/rates', label: 'Rates & FX', description: 'ECB reference rates, cross rates and government yield curves', label_de: 'Zinsen & Devisen', description_de: 'EZB-Referenzkurse, Kreuzkurse und Zinsstrukturkurven von Staatsanleihen', keywords: 'fx currency exchange yield curve bund treasury' },
      { to: '/calendar', label: 'Calendar', description: 'Expected report dates and deadlines', label_de: 'Kalender', description_de: 'Erwartete Berichtstermine und Fristen', keywords: 'earnings dates' },
      { to: '/trends', label: 'Trend radar', description: 'Themes more companies name in their annual reports, by industry, with the passages', label_de: 'Trendradar', description_de: 'Themen, die mehr Unternehmen in ihren Geschäftsberichten nennen, nach Branche, mit den Textstellen', keywords: 'trends themes topics radar hype emerging signals industry' },
      { to: '/regulation', label: 'Regulation', description: 'Reporting and supervisory updates from official sources', label_de: 'Regulierung', description_de: 'Neuerungen zu Berichterstattung und Aufsicht aus amtlichen Quellen', keywords: 'ifrs esma sec bafin rules' },
      { to: '/banks', label: 'Banks', description: 'Capital ratios, leverage and bad loans from EBA and FDIC data', label_de: 'Banken', description_de: 'Kapitalquoten, Verschuldung und notleidende Kredite aus EBA- und FDIC-Daten', keywords: 'cet1 capital leverage npl eba fdic banks' },
      { to: '/accuracy', label: 'Track record', description: 'How often consensus, guidance and our own signals were right', label_de: 'Treffsicherheit', description_de: 'Wie oft Konsens, Prognosen und unsere eigenen Signale richtig lagen', keywords: 'accuracy track record hit rate consensus surprise guidance backtest wilson' },
      { to: '/crypto', label: 'Crypto', description: 'Companies holding crypto, by value and share of market cap, and the largest crypto assets', label_de: 'Krypto', description_de: 'Unternehmen mit Krypto-Beständen nach Wert und Anteil am Börsenwert, und die größten Kryptowerte', keywords: 'bitcoin ether crypto treasury mnav holdings digital assets' },
      { to: '/monitor', label: 'Monitor', description: 'Sector and index valuation: multiples, growth, leverage', label_de: 'Monitor', description_de: 'Bewertung von Sektoren und Indizes: Multiplikatoren, Wachstum, Verschuldung', keywords: 'sector index multiples valuation monitor' },
    ],
  },
  {
    id: 'data',
    label: 'Data',
    label_de: 'Daten',
    items: [
      { to: '/data', label: 'Exports', description: 'Parquet and DuckDB snapshots, line items, quality checks', label_de: 'Exporte', description_de: 'Parquet- und DuckDB-Snapshots, Einzelposten, Qualitätsprüfungen', keywords: 'download bulk parquet duckdb' },
      { to: '/developers', label: 'API & MCP', description: 'REST API, MCP server for AI assistants, examples', label_de: 'API & MCP', description_de: 'REST-API, MCP-Server für KI-Assistenten, Beispiele', keywords: 'api mcp developers sdk' },
      { to: '/methods', label: 'Methods', description: 'Definition, formula, sources and known limits of every metric', label_de: 'Methodik', description_de: 'Definition, Formel, Quellen und bekannte Grenzen jeder Kennzahl', keywords: 'methodology formula definition limitations kpi' },
      { to: '/known-limitations', label: 'Known limitations', description: 'What the data and methods cannot do, and how to notice it', label_de: 'Bekannte Grenzen', description_de: 'Was Daten und Methoden nicht leisten und woran man es erkennt', keywords: 'limitations caveats bias point in time' },
      { to: '/corrections', label: 'Correction log', description: 'Restated, corrected and withdrawn figures, method changes', label_de: 'Korrekturlog', description_de: 'Angepasste, korrigierte und zurückgezogene Zahlen, Methodenänderungen', keywords: 'corrections restatements errata revisions changelog' },
      { to: '/account', label: 'API keys', description: 'Create and revoke keys, see usage', label_de: 'API-Schlüssel', description_de: 'Schlüssel anlegen und widerrufen, Nutzung einsehen', keywords: 'account keys usage' },
    ],
  },
  {
    id: 'mine',
    label: 'My lists',
    label_de: 'Meine Listen',
    items: [
      { to: '/watchlist', label: 'Watchlist', description: 'Companies you follow, stored in this browser', label_de: 'Beobachtungsliste', description_de: 'Unternehmen, denen Sie folgen, in diesem Browser gespeichert', keywords: 'follow favourites' },
      { to: '/settings/digest', label: 'Digest', description: 'What is new for your companies by e-mail, Slack, Discord or Telegram', label_de: 'Digest', description_de: 'Neues zu Ihren Unternehmen per E-Mail, Slack, Discord oder Telegram', keywords: 'digest newsletter alerts email slack discord telegram notifications' },
      { to: '/portfolio', label: 'Portfolio', description: 'Positions, weights and risk, stored in this browser', label_de: 'Portfolio', description_de: 'Positionen, Gewichte und Risiko, in diesem Browser gespeichert', keywords: 'positions risk' },
      { to: '/profile', label: 'Investor profile', description: 'Your goals and risk preferences for decision support', label_de: 'Anlegerprofil', description_de: 'Ihre Ziele und Risikopräferenzen für die Entscheidungshilfe', keywords: 'profile risk goals preferences' },
      { to: '/settings/ai', label: 'AI settings', description: 'Choose the model and keys used for AI features', label_de: 'KI-Einstellungen', description_de: 'Modell und Schlüssel für die KI-Funktionen wählen', keywords: 'settings ai model llm' },
      { to: '/settings/data-sources', label: 'Data sources & API keys', description: 'Keys and contacts for external data sources (administrators)', label_de: 'Datenquellen & API-Schlüssel', description_de: 'Schlüssel und Kontakte für externe Datenquellen (Administratoren)', keywords: 'settings api keys data sources credentials' },
    ],
  },
]

/** labels for automatic breadcrumbs, keyed by first path segment */
export const SECTION_LABEL: Record<string, string> = Object.fromEntries(
  NAV_GROUPS.flatMap((g) => g.items.map((i) => [i.to.split('/')[1], i.label])),
)

/** German labels for automatic breadcrumbs, keyed by first path segment */
export const SECTION_LABEL_DE: Record<string, string> = Object.fromEntries(
  NAV_GROUPS.flatMap((g) => g.items.map((i) => [i.to.split('/')[1], i.label_de ?? i.label])),
)

/** The breadcrumb label of a first path segment in the site language. */
export function sectionLabel(segment: string, lang: Lang): string | undefined {
  return (lang === 'de' ? SECTION_LABEL_DE : SECTION_LABEL)[segment]
}

/** Nav groups with label and description in the site language; the English label stays searchable as a keyword. */
export function localizeNav(groups: NavGroup[], lang: Lang): NavGroup[] {
  if (lang === 'en') return groups
  return groups.map((g) => ({
    ...g,
    label: g.label_de ?? g.label,
    items: g.items.map((i) => ({
      ...i,
      label: i.label_de ?? i.label,
      description: i.description_de ?? i.description,
      keywords: `${i.keywords ?? ''} ${i.label}`.trim(),
    })),
  }))
}

/** Nav groups filtered to routes that exist in this build (new routes appear as they are built). */
export function useAvailableNav(): NavGroup[] {
  const router = useRouter()
  const [lang] = useLang()
  const paths = router.routesByPath as unknown as Record<string, unknown>
  return localizeNav(NAV_GROUPS, lang).map((g) => ({
    ...g,
    items: g.items.filter((i) => i.to in paths || `${i.to}/` in paths),
  })).filter((g) => g.items.length > 0)
}
