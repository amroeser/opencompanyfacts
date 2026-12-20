/* S04 result list: a real table from md up, stacked cards below md. */
import { Link } from '@tanstack/react-router'
import { Download, Eye } from 'lucide-react'

import { Button } from '#/components/ui/button'
import { Tooltip, TooltipContent, TooltipTrigger } from '#/components/ui/tooltip'
import { documentUrl, type FilingListItem } from '#/lib/api'
import { type Lang, useLang, useT } from '#/lib/i18n'
import { CompanyLogoById } from '#/components/of/company-logo'
import { FileBadge } from '#/components/of/data'

const displayNames = (lang: Lang, type: 'region' | 'language') =>
  typeof Intl !== 'undefined' && 'DisplayNames' in Intl ? new Intl.DisplayNames([lang], { type }) : null
const regionNames = { en: displayNames('en', 'region'), de: displayNames('de', 'region') }
const languageNames = { en: displayNames('en', 'language'), de: displayNames('de', 'language') }

/** The country's name in the site language (English when no language is given). */
export const countryName = (code: string | null | undefined, lang: Lang = 'en') => {
  if (!code) return lang === 'de' ? 'Unbekannt' : 'Unknown'
  try {
    return regionNames[lang]?.of(code) ?? code
  } catch {
    return code
  }
}
const languageName = (code: string | null | undefined, lang: Lang) => {
  if (!code) return '—'
  try {
    return languageNames[lang]?.of(code) ?? code
  } catch {
    return code
  }
}

/** "2026-02-25 11:11" from an ISO string, in UTC (the API sends UTC). */
export const utcDateTime = (iso: string) => iso.replace('T', ' ').replace('Z', '').slice(0, 16)

function Actions({ f }: { f: FilingListItem }) {
  const t = useT()
  return (
    <div className="flex items-center justify-end gap-0.5">
      <Tooltip>
        <TooltipTrigger asChild>
          <Button variant="ghost" size="icon" asChild aria-label={t(`Read ${f.title}`, `${f.title} lesen`)}>
            <Link to="/filings/$id" params={{ id: f.id }} preload="intent">
              <Eye aria-hidden="true" />
            </Link>
          </Button>
        </TooltipTrigger>
        <TooltipContent>{t('Read', 'Lesen')}</TooltipContent>
      </Tooltip>
      <Tooltip>
        <TooltipTrigger asChild>
          <Button variant="ghost" size="icon" asChild aria-label={t(`Download original of ${f.title}`, `Original von ${f.title} herunterladen`)}>
            <a href={f.has_text ? documentUrl(f.id) : f.source_url} {...(f.has_text ? {} : { target: '_blank', rel: 'noreferrer noopener' })}>
              <Download aria-hidden="true" />
            </a>
          </Button>
        </TooltipTrigger>
        <TooltipContent>{f.has_text ? t('Download original', 'Original herunterladen') : t('Original at source', 'Original bei der Quelle')}</TooltipContent>
      </Tooltip>
    </div>
  )
}

export function FilingTable({ items }: { items: FilingListItem[] }) {
  const t = useT()
  const [lang] = useLang()
  // the language column only appears once the API delivers languages
  const showLanguage = items.some((f) => f.language_code)
  return (
    <>
      {/* md and up: table */}
      {/* Fixed layout so the filing title, the column people read, gets the remaining width instead of the short codes. */}
      <table className="hidden w-full table-fixed text-sm md:table">
        <caption className="sr-only">{t('Filings, newest first', 'Veröffentlichungen, neueste zuerst')}</caption>
        <thead>
          <tr className="border-b bg-muted/60 text-left">
            <th scope="col" className="caps w-[24%] min-w-[220px] px-4 py-2.5 font-medium">{t('Company', 'Unternehmen')}</th>
            <th scope="col" className="caps w-36 px-4 py-2.5 font-medium">{t('Released (UTC)', 'Veröffentlicht (UTC)')}</th>
            <th scope="col" className="caps w-[45%] px-4 py-2.5 font-medium">{t('Filing', 'Veröffentlichung')}</th>
            {showLanguage && <th scope="col" className="caps hidden w-28 px-4 py-2.5 font-medium xl:table-cell">{t('Language', 'Sprache')}</th>}
            <th scope="col" className="caps w-24 px-4 py-2.5 text-right font-medium"><span className="sr-only">{t('Actions', 'Aktionen')}</span></th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {items.map((f) => (
            <tr key={f.id} className="align-top transition-colors hover:bg-muted/50">
              <td className="px-4 py-3">
                <div className="flex min-w-0 items-center gap-3">
                  <CompanyLogoById id={f.company_id} name={f.company_name} size="sm" />
                  <span className="min-w-0">
                    <Link to="/companies/$slug" params={{ slug: f.company_slug }} preload="intent" className="block break-words font-medium hover:text-link">
                      {f.company_name}
                    </Link>
                    <span className="block truncate text-xs text-muted-foreground">{f.country_code ? countryName(f.country_code, lang) : null}</span>
                  </span>
                </div>
              </td>
              <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-muted-foreground">{utcDateTime(f.released_at)}</td>
              <td className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-2"><span className="font-medium">{f.type_name ?? t('Unclassified', 'Nicht zugeordnet')}</span><FileBadge format={f.file_format} size={f.file_size} /></div>
                <Link to="/filings/$id" params={{ id: f.id }} preload="intent" className="break-words text-muted-foreground hover:text-link">
                  {f.title}
                </Link>
              </td>
              {showLanguage && <td className="hidden px-4 py-3 text-muted-foreground xl:table-cell">{languageName(f.language_code, lang)}</td>}
              <td className="px-2 py-2"><Actions f={f} /></td>
            </tr>
          ))}
        </tbody>
      </table>

      {/* below md: stacked cards */}
      <ul className="divide-y md:hidden" aria-label={t('Filings, newest first', 'Veröffentlichungen, neueste zuerst')}>
        {items.map((f) => (
          <li key={f.id} className="flex gap-3 px-4 py-3.5 [content-visibility:auto] [contain-intrinsic-size:auto_96px]">
            <CompanyLogoById id={f.company_id} name={f.company_name} size="sm" />
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline justify-between gap-2">
                <Link to="/companies/$slug" params={{ slug: f.company_slug }} className="min-w-0 break-words font-medium hover:text-link">
                  {f.company_name}
                </Link>
                <span className="shrink-0 font-mono text-xs text-muted-foreground" title={countryName(f.country_code, lang)}>{f.country_code ?? '—'}</span>
              </div>
              <Link to="/filings/$id" params={{ id: f.id }} className="mt-0.5 block break-words text-sm text-muted-foreground hover:text-link">
                {f.type_name ? `${f.type_name} · ` : ''}{f.title}
              </Link>
              <div className="mt-1.5 flex items-center justify-between">
                <span className="flex flex-wrap items-center gap-2 font-mono text-xs text-subtle">{utcDateTime(f.released_at)} UTC <FileBadge format={f.file_format} size={f.file_size} /></span>
                <Actions f={f} />
              </div>
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}
