/* Company news: headline, outlet, time and a link out. We never show or store article bodies.
   Articles that report the same event are grouped into one story card (lead article + further sources). */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { ArrowRight, ExternalLink, Newspaper } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { SectionTitle } from '#/components/of/company-sections'
import { StaleBadge } from '#/components/of/stale-badge'
import { type NewsActivity, type NewsItem, type NewsSort, type NewsStorySource, qn } from '#/lib/api'
import { type T, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'

const LANG: Record<string, string> = { english: 'EN', german: 'DE', french: 'FR', spanish: 'ES', italian: 'IT', dutch: 'NL', swedish: 'SV', danish: 'DA', finnish: 'FI', en: 'EN', de: 'DE', fr: 'FR' }

function langLabel(l: string | null): string | null {
  if (!l) return null
  const k = l.toLowerCase()
  return LANG[k] ?? LANG[k.slice(0, 2)] ?? l.slice(0, 2).toUpperCase()
}

function when(iso: string): string {
  return `${iso.slice(0, 10)} ${iso.slice(11, 16)} UTC`
}

const isIssuer = (key: string) => key === 'issuer_rss' || key === 'issuer_press'

/** Source tier as a short label: the issuer's own channel, official or ad hoc, agency / business press, press. Tier 4 (aggregator, unknown) shows none. */
function tierLabel(t: T, sourceKey: string, tier: number | null | undefined): string | null {
  if (isIssuer(sourceKey)) return t('Issuer', 'Emittent')
  if (tier === 1) return t('Official / ad hoc', 'Amtlich / Ad-hoc')
  if (tier === 2) return t('Agency / business press', 'Agentur / Wirtschaftspresse')
  if (tier === 3) return t('Press', 'Presse')
  return null
}

const EVENT_LABELS = (t: T): Record<string, string> => ({
  insolvency: t('Insolvency', 'Insolvenz'),
  profit_warning: t('Profit warning', 'Gewinnwarnung'),
  takeover: t('Takeover / merger', 'Übernahme / Fusion'),
  ad_hoc: t('Ad hoc disclosure', 'Ad-hoc-Mitteilung'),
  capital_increase: t('Capital increase', 'Kapitalerhöhung'),
  restructuring: t('Restructuring / job cuts', 'Umbau / Stellenabbau'),
  management_change: t('Management change', 'Führungswechsel'),
  litigation: t('Legal / investigation', 'Rechtsstreit / Ermittlungen'),
  guidance: t('Outlook', 'Prognose'),
  clinical: t('Clinical data', 'Studiendaten'),
  regulatory: t('Regulatory', 'Behörden / Zulassung'),
  investor_event: t('Investor dates', 'Termine für Anleger'),
  earnings: t('Results', 'Geschäftszahlen'),
  rating: t('Rating / analysts', 'Rating / Analysten'),
  dividend: t('Dividend', 'Dividende'),
  buyback: t('Share buyback', 'Aktienrückkauf'),
  financing: t('Debt financing', 'Fremdfinanzierung'),
  order: t('Order / contract', 'Auftrag / Vertrag'),
  partnership: t('Partnership', 'Partnerschaft'),
  directors_dealings: t("Directors' dealings", "Directors' Dealings"),
  product: t('Product', 'Produkt'),
  voting_rights: t('Voting rights', 'Stimmrechte'),
  retrospective: t('Looking back', 'Rückblick'),
  lifestyle: t('Lifestyle', 'Lifestyle'),
})

function EventChip({ type }: { type: string | null | undefined }) {
  const t = useT()
  const label = type ? EVENT_LABELS(t)[type] : undefined
  if (!label) return null
  return (
    <span className="rounded-sm border px-1.5 text-[11px]" title={t('Event type (keyword rules)', 'Ereignisart (Stichwortregeln)')}>
      <span className="sr-only">{t('Event type: ', 'Ereignisart: ')}</span>{label}
    </span>
  )
}

function TierChip({ sourceKey, tier }: { sourceKey: string; tier: number | null | undefined }) {
  const t = useT()
  const label = tierLabel(t, sourceKey, tier)
  if (!label) return null
  return (
    <span className={cn('rounded-sm px-1.5 text-[11px]', tier === 1 || isIssuer(sourceKey) ? 'bg-brand-soft text-brand' : 'bg-muted')}
      title={t('Source tier', 'Quellenstufe')}>
      <span className="sr-only">{t('Source: ', 'Quelle: ')}</span>{label}
    </span>
  )
}

export function NewsRow({ item, compact = false }: { item: NewsItem; compact?: boolean }) {
  const t = useT()
  const lang = langLabel(item.language)
  return (
    <li className="px-4 py-3">
      <NewsHeadline item={item} compact={compact} />
      <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <time dateTime={item.published_at} className="font-mono">{when(item.published_at)}</time>
        <span aria-hidden="true">·</span>
        <span>{item.source_name}</span>
        <TierChip sourceKey={item.source_key} tier={item.tier} />
        {!compact && <EventChip type={item.event_type} />}
        {lang && (
          <span className="rounded-sm bg-muted px-1.5 font-mono text-[11px]" title={t(`Language: ${item.language}`, `Sprache: ${item.language}`)}>
            <span className="sr-only">{t('Language ', 'Sprache ')}</span>{lang}
          </span>
        )}
      </p>
    </li>
  )
}

function NewsHeadline({ item, compact }: { item: { url: string; title: string; description?: string | null }; compact?: boolean }) {
  const t = useT()
  return (
    <>
      <a href={item.url} target="_blank" rel="noopener noreferrer" className="group inline-flex items-start gap-1.5 font-medium hover:text-link">
        <span>{item.title}</span>
        <ExternalLink className="mt-1 size-3.5 shrink-0 text-subtle group-hover:text-link" aria-hidden="true" />
        <span className="sr-only">{t('(opens the original article in a new tab)', '(öffnet den Originalartikel in einem neuen Tab)')}</span>
      </a>
      {!compact && item.description && <p className="mt-1 text-sm text-muted-foreground">{item.description}</p>}
    </>
  )
}

function MoreSource({ s }: { s: NewsStorySource }) {
  return (
    <li className="py-1.5">
      <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-sm hover:text-link">{s.title}</a>
      <p className="flex flex-wrap items-center gap-x-2 text-xs text-muted-foreground">
        <time dateTime={s.published_at} className="font-mono">{when(s.published_at)}</time>
        <span aria-hidden="true">·</span>
        <span>{s.source_name}</span>
        <TierChip sourceKey={s.source_key} tier={s.tier} />
      </p>
    </li>
  )
}

/** A story: the lead article (best source), its scores, and the other outlets that report the same event. */
export function StoryCard({ item }: { item: NewsItem }) {
  const t = useT()
  const s = item.story
  if (!s || s.item_count < 2) return <NewsRow item={item} />
  const others = s.item_count - 1
  return (
    <li className="px-4 py-3">
      <NewsHeadline item={item} />
      <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <time dateTime={item.published_at} className="font-mono">{when(item.published_at)}</time>
        <span aria-hidden="true">·</span>
        <span>{item.source_name}</span>
        <TierChip sourceKey={item.source_key} tier={item.tier} />
        <EventChip type={s.event_type ?? item.event_type} />
        <span>{t(`${s.publisher_count} independent ${s.publisher_count === 1 ? 'publisher' : 'publishers'}`, `${s.publisher_count} unabhängige ${s.publisher_count === 1 ? 'Quelle' : 'Quellen'}`)}</span>
        {s.velocity_level !== 'normal' && (
          <span className="rounded-sm bg-brand-soft px-1.5 text-[11px] text-brand"
            title={t(`Up to ${s.peak} publishers within one hour`, `Bis zu ${s.peak} Quellen innerhalb einer Stunde`)}>
            {s.velocity_level === 'spike' ? t('Spreading fast', 'Verbreitet sich schnell') : t('Picking up', 'Nimmt Fahrt auf')}
          </span>
        )}
        {s.importance != null && s.credibility != null && (
          <span className="font-mono" title={t('Importance and credibility, 0-100: two separate scores', 'Wichtigkeit und Glaubwürdigkeit, 0-100: zwei getrennte Werte')}>
            {t(`Importance ${s.importance} · credibility ${s.credibility}`, `Wichtigkeit ${s.importance} · Glaubwürdigkeit ${s.credibility}`)}
          </span>
        )}
      </p>
      {s.more.length > 0 && (
        <details className="mt-2">
          <summary className="cursor-pointer text-sm text-link">
            {t(`${others} more ${others === 1 ? 'source' : 'sources'}`, `${others} weitere ${others === 1 ? 'Quelle' : 'Quellen'}`)}
            {s.company_count > 1 && <span className="text-muted-foreground">{t(` (also about ${s.company_count - 1} other ${s.company_count === 2 ? 'company' : 'companies'})`, ` (auch zu ${s.company_count - 1} ${s.company_count === 2 ? 'weiterem Unternehmen' : 'weiteren Unternehmen'})`)}</span>}
          </summary>
          <ul className="mt-1 divide-y border-l pl-3">{s.more.map((m) => <MoreSource key={m.id} s={m} />)}</ul>
          {others > s.more.length && <p className="mt-1 text-xs text-muted-foreground">{t(`and ${others - s.more.length} more`, `und ${others - s.more.length} weitere`)}</p>}
        </details>
      )}
    </li>
  )
}

/** Overview card: latest five headlines; hidden when there are none or the news API is unavailable. */
export function LatestNewsCard({ slug, companyId }: { slug: string; companyId: string }) {
  const t = useT()
  const news = useQuery(qn.companyNews(companyId, 5))
  if (!news.data || news.data.items.length === 0) return null
  return (
    <section aria-labelledby="h-news-latest" className="space-y-3">
      <SectionTitle
        id="h-news-latest"
        action={
          <Link to="/companies/$slug/news" params={{ slug }} className="inline-flex items-center gap-1 text-sm text-link hover:underline">
            {t('All news', 'Alle Nachrichten')} <ArrowRight className="size-3.5" aria-hidden="true" />
          </Link>
        }
      >
        {t('Latest news', 'Aktuelle Nachrichten')}
      </SectionTitle>
      <StaleBadge companyId={companyId} kind="news" />
      <Card className="gap-0 overflow-hidden p-0 shadow-none">
        <ul className="divide-y">
          {news.data.items.map((n) => <NewsRow key={n.id} item={n} compact />)}
        </ul>
      </Card>
    </section>
  )
}

function SortSwitch({ sort, onChange }: { sort: NewsSort; onChange: (s: NewsSort) => void }) {
  const t = useT()
  const options: [NewsSort, string][] = [['date', t('Newest', 'Neueste')], ['importance', t('Most important', 'Wichtigste')]]
  return (
    <fieldset className="flex items-center gap-1">
      <legend className="sr-only">{t('Sort news', 'Nachrichten sortieren')}</legend>
      {options.map(([k, label]) => (
        <button key={k} type="button" aria-pressed={sort === k} onClick={() => onChange(k)}
          className={cn('min-h-7 rounded-sm border px-2 text-xs focus-visible:outline-2 focus-visible:outline-ring',
            sort === k ? 'border-foreground text-foreground' : 'text-muted-foreground hover:text-foreground')}>
          {label}
        </button>
      ))}
    </fieldset>
  )
}

function ActivityNote({ a }: { a: NewsActivity | null | undefined }) {
  const t = useT()
  if (!a || a.level === 'normal') return null
  const ratio = a.ratio.toFixed(1)
  return (
    <p className="rounded-sm bg-brand-soft px-3 py-2 text-sm text-brand" role="status">
      {a.level === 'spike' ? t('Unusually many headlines: ', 'Ungewöhnlich viele Schlagzeilen: ') : t('More headlines than usual: ', 'Mehr Schlagzeilen als üblich: ')}
      {t(`${a.items_48h} in the last 48 hours from ${a.families_48h} publishers, ${ratio}x the rate of the 30 days before.`,
        `${a.items_48h} in den letzten 48 Stunden von ${a.families_48h} Quellen, das ${ratio}-Fache der 30 Tage davor.`)}
    </p>
  )
}

/** Company news tab: one card per story (articles about the same event grouped), newest or most important first. */
export function NewsListPanel({ companyId, limit }: { companyId: string; limit: number }) {
  const t = useT()
  const [sort, setSort] = useState<NewsSort>('date')
  const news = useQuery(qn.companyNews(companyId, limit, 0, { sort, group: 'story' }))
  if (news.isPending) {
    return (
      <div className="space-y-3" role="status" aria-label={t("Loading news", "Nachrichten werden geladen")}>
        <Skeleton className="h-14 w-full" /><Skeleton className="h-14 w-full" /><Skeleton className="h-14 w-full" />
      </div>
    )
  }
  if (news.isError) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState icon={<Newspaper className="size-5" aria-hidden="true" />} title={t("News could not be loaded", "Nachrichten konnten nicht geladen werden")} body={t("The news feed did not respond. Your figures are not affected; try again in a minute.", "Der Nachrichtenfeed hat nicht geantwortet. Die Kennzahlen sind davon nicht betroffen; bitte in einer Minute erneut versuchen.")} />
      </Card>
    )
  }
  const { items, attribution, total, activity } = news.data
  return (
    <div className="space-y-3">
      <StaleBadge companyId={companyId} kind="news" />
      <ActivityNote a={activity} />
      {items.length > 0 && <SortSwitch sort={sort} onChange={setSort} />}
      {items.length === 0 ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<Newspaper className="size-5" aria-hidden="true" />} title={t("No news yet", "Noch keine Nachrichten")} body={t("No headlines that clearly name this company have been collected yet. The news job looks back up to 90 days when it first reads a source.", "Bisher wurden keine Schlagzeilen gesammelt, die dieses Unternehmen eindeutig nennen. Der Nachrichtenjob sieht beim ersten Lesen einer Quelle bis zu 90 Tage zurück.")} />
        </Card>
      ) : (
        <Card className="gap-0 overflow-hidden p-0 shadow-none">
          <ul className="divide-y">{items.map((n) => <StoryCard key={n.id} item={n} />)}</ul>
        </Card>
      )}
      <p className="text-xs text-muted-foreground">
        {total > items.length ? t(`Showing ${items.length} of ${total} stories. `, `${items.length} von ${total} Meldungen angezeigt. `) : ''}
        {attribution} {t('Headlines link to the original publisher; Open Company Facts does not copy article text. Stories, source tiers and scores come from automatic rules over headlines.', 'Schlagzeilen verweisen auf den Originalverlag; Open Company Facts übernimmt keine Artikeltexte. Meldungsgruppen, Quellenstufen und Werte entstehen automatisch aus Regeln über die Schlagzeilen.')}{' '}
        <a href="https://www.gdeltproject.org/" target="_blank" rel="noopener noreferrer" className="text-link underline">GDELT Project</a>
      </p>
    </div>
  )
}
