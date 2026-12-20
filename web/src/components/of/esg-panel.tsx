import type { EsgData, EsgItem } from '#/lib/api'
import { numLocale, useT } from '#/lib/i18n'
import { Tooltip, TooltipContent, TooltipTrigger } from '#/components/ui/tooltip'

/** Extra fields the /esg route returns (method, evidence, position); optional so older payloads still render. */
type EsgItemFull = EsgItem & {
  method?: 'xbrl' | 'text_table' | string
  page?: number | null
  char_offset?: number | null
  evidence?: string | null
  reported_value?: string | null
  reported_unit?: string | null
  confidence?: number
}

const fmt = (v: EsgItem['value']) =>
  typeof v === 'number' ? v.toLocaleString(numLocale(), { maximumFractionDigits: 2 }) : (v ?? '—')

function sourceHref(it: EsgItemFull) {
  if (!it.source_filing_id) return null
  const at = it.char_offset != null ? `?offset=${it.char_offset}` : ''
  return `/filings/${it.source_filing_id}${at}`
}

/** ESG panel for the Financials tab: value, unit, and where each figure comes from. */
export function EsgPanel({ data }: { data: EsgData }) {
  const t = useT()
  const items = data.items as EsgItemFull[]
  const fromText = items.some((i) => i.method === 'text_table')
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">
        {t('Sustainability figures for', 'Nachhaltigkeitskennzahlen für')} FY{data.fiscal_year}.{' '}
        {fromText
          ? t('Most issuers do not yet tag their CSRD sustainability statement in XBRL, so these values are read from the ESRS tables in the report text. Each value links to its source row; check it before use.', 'Die meisten Emittenten taggen ihre CSRD-Nachhaltigkeitserklärung noch nicht in XBRL; diese Werte stammen daher aus den ESRS-Tabellen im Berichtstext. Jeder Wert verweist auf seine Quellzeile – bitte vor Verwendung prüfen.')
          : t('From the issuer’s ESRS-tagged sustainability statement (XBRL).', 'Aus der ESRS-getaggten Nachhaltigkeitserklärung des Emittenten (XBRL).')}
      </p>
      <div className="relative overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label={t("Sustainability figures, scrolls sideways", "Nachhaltigkeitskennzahlen, seitlich scrollbar")}>
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">{t(`Sustainability figures FY${data.fiscal_year} with sources`, `Nachhaltigkeitskennzahlen FY${data.fiscal_year} mit Quellen`)}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Indicator', 'Kennzahl')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Value', 'Wert')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Unit', 'Einheit')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Source', 'Quelle')}</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {items.map((it) => {
              const href = sourceHref(it)
              const how = it.method === 'xbrl' ? t('XBRL tag', 'XBRL-Tag') : it.method === 'text_table' ? t('Report table', 'Berichtstabelle') : (it.method ?? t('Source', 'Quelle'))
              const low = (it.confidence ?? 1) < 0.8
              return (
                <tr key={it.code}>
                  <th scope="row" className="px-4 py-2.5 text-left font-medium" title={it.concept ?? undefined}>{it.label}</th>
                  <td className="px-4 py-2.5 text-right font-mono whitespace-nowrap">{fmt(it.value)}</td>
                  <td className="px-4 py-2.5 text-muted-foreground">{it.unit ?? ''}</td>
                  <td className="px-4 py-2.5">
                    <span className="inline-flex flex-wrap items-center gap-2">
                      {href ? (
                        <a href={href} className="text-link underline-offset-2 hover:underline">
                          {how}{it.page ? t(`, p. ${it.page}`, `, S. ${it.page}`) : ''}
                        </a>
                      ) : (
                        <span>{how}</span>
                      )}
                      {it.reported_value && (
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <button type="button" className="rounded-sm border px-1.5 py-0.5 font-mono text-xs text-muted-foreground hover:text-foreground">
                              {t('as printed:', 'wie gedruckt:')} {it.reported_value}{it.reported_unit ? ` ${it.reported_unit}` : ''}
                            </button>
                          </TooltipTrigger>
                          {it.evidence && <TooltipContent className="max-w-md font-mono text-xs break-words">{it.evidence}</TooltipContent>}
                        </Tooltip>
                      )}
                      {low && <span className="rounded-sm bg-warning-soft px-1.5 text-xs text-warning">{t('check source', 'Quelle prüfen')}</span>}
                    </span>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
