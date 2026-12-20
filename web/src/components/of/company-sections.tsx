/* Shared pieces for the S03 tab routes. */
import { getRouteApi, Link } from '@tanstack/react-router'
import { useQuery } from '@tanstack/react-query'
import type * as React from 'react'

import { q } from '#/lib/api'
import { displayPath, methodLabel, qOics } from '#/lib/oics-api'
import { Card } from '#/components/ui/card'
import { KeyValueList } from './data'
import { fixed } from '#/lib/format'
import { numLocale, useT } from '#/lib/i18n'

const layoutApi = getRouteApi('/companies/$slug')

/** Company of the current /companies/$slug route (already cached by the layout). */
export function useCompany() {
  const { slug } = layoutApi.useParams()
  const company = useQuery(q.company(slug))
  return { slug, company: company.data }
}

export function SectionTitle({ id, children, action }: { id?: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4">
      <h2 id={id} className="text-base font-semibold tracking-tight">{children}</h2>
      {action}
    </div>
  )
}

export function CompanySidebar() {
  const { slug, company: c } = useCompany()
  const oics = useQuery(qOics.company(slug))
  const t = useT()
  if (!c) return null
  const years = Object.keys(c.filings_by_year).sort()
  return (
    <aside className="space-y-6" aria-label={t('Company facts', 'Unternehmensdaten')}>
      <Card className="gap-0 p-5 shadow-none">
        <h2 className="caps mb-2">{t('Identity', 'Identität')}</h2>
        <KeyValueList rows={[
          { label: t('Legal name', 'Firmenname'), value: <span className="break-words">{c.legal_name ?? c.name}</span> },
          {
            label: t('Industry', 'Branche'),
            value: c.industry ? (
              <span className="break-words">
                {c.industry.url ? <a href={c.industry.url} target="_blank" rel="noopener noreferrer" className="text-link hover:underline">{c.industry.label}</a> : c.industry.label}
                {c.industry.scheme === 'sic' && c.industry.code ? <span className="text-subtle"> · SIC {c.industry.code}</span> : null}
              </span>
            ) : '—',
          },
          {
            label: 'OICS',
            value: oics.data ? (
              <Link to="/oics" search={{ code: oics.data.code }} className="break-words text-link hover:underline" title={`${oics.data.basis ?? ''} · ${t('confidence', 'Konfidenz')} ${(oics.data.confidence == null ? '—' : fixed(oics.data.confidence, 2))} · ${oics.data.method ? methodLabel(oics.data.method, t) : ''}`}>
                {displayPath(oics.data.path).map((p) => p.name).slice(-2).join(' › ')}
              </Link>
            ) : '—',
          },
          { label: t('Country', 'Land'), value: c.country_name ?? c.country_code ?? '—' },
          { label: 'Ticker', value: c.ticker ? `${c.ticker}${c.mic ? ` · ${c.mic}` : ''}` : '—' },
          {
            label: 'ISIN',
            value: c.isins && c.isins.length > 0
              ? <span title={c.isins.join(', ')}>{c.isins[0]}{c.isins.length > 1 ? <span className="text-subtle"> +{c.isins.length - 1}</span> : null}</span>
              : '—',
          },
          { label: 'FIGI', value: <span className="break-all">{c.figi ?? c.composite_figi ?? '—'}</span> },
          { label: 'LEI', value: <span className="break-all">{c.lei ?? '—'}</span> },
          ...(c.cik ? [{ label: 'CIK', value: c.cik }] : []),
          ...(c.registry_ids ?? []).map((r) => ({
            label: r.label,
            value: r.url
              ? <a href={r.url} target="_blank" rel="noopener noreferrer" className="break-all text-link hover:underline">{r.value}</a>
              : <span className="break-all">{r.value}</span>,
          })),
          { label: t('Location', 'Sitz'), value: c.description?.replace('Headquarters: ', '') ?? '—' },
          {
            label: t('Website', 'Website'),
            value: c.homepage_url
              ? <a href={c.homepage_url} target="_blank" rel="noopener noreferrer" className="break-all text-link hover:underline">{c.homepage_url.replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, '')}</a>
              : '—',
          },
        ]} />
        {c.industry?.source && <p className="mt-3 text-xs text-muted-foreground">{t('Industry', 'Branche')}: {c.industry.source}.</p>}
        {c.logo && (
          <p className="mt-1 text-xs text-muted-foreground">
            Logo: {c.logo.licence ?? t('free licence', 'freie Lizenz')}
            {c.logo.attribution ? `, ${c.logo.attribution}` : ''}
            {c.logo.source_url && <> · <a href={c.logo.source_url} target="_blank" rel="noopener noreferrer" className="text-link hover:underline">Wikimedia Commons</a></>}
            {t('. Shown to identify the company only.', '. Nur zur Kennzeichnung des Unternehmens gezeigt.')}
          </p>
        )}
      </Card>
      <Card className="gap-0 p-5 shadow-none">
        <h2 className="caps mb-2">{t('Coverage', 'Abdeckung')}</h2>
        <KeyValueList rows={[
          { label: t('Filings here', 'Veröffentlichungen hier'), value: c.filings_count.toLocaleString(numLocale()) },
          { label: t('Years', 'Jahre'), value: years.length ? `${years[0]}–${years.at(-1)}` : '—' },
        ]} />
        <h3 className="caps mt-4 mb-2">{t('Sources', 'Quellen')}</h3>
        {c.sources && c.sources.length > 0 ? (
          <ul className="space-y-2 text-sm">
            {c.sources.map((s) => (
              <li key={`${s.key}-${s.role}`} className="flex items-baseline justify-between gap-3">
                <span className="min-w-0">
                  {s.url ? <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-link hover:underline">{s.name}</a> : s.name}
                  <span className="block text-xs text-muted-foreground">{s.role}{s.licence ? ` · ${s.licence}` : ''}</span>
                </span>
                {s.filings > 0 && <span className="shrink-0 font-mono text-xs text-muted-foreground">{s.filings.toLocaleString(numLocale())} {t('filings', 'Veröffentlichungen')}</span>}
              </li>
            ))}
          </ul>
        ) : <p className="text-sm text-muted-foreground">—</p>}
        <p className="mt-3 text-xs text-muted-foreground">
          {t('Missing something?', 'Fehlt etwas?')} <Link to="/companies/$slug/filings" params={{ slug }} className="text-link">{t('Check the filings list', 'Liste der Veröffentlichungen prüfen')}</Link>.
        </p>
      </Card>
    </aside>
  )
}
