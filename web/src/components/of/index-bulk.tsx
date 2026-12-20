/* Bulk download of an index's annual reports for one fiscal year (fix:data-access). Backend: app/routers/bulk.py.
 * Only content that may be passed on: no prices; issuer-website text only in local research mode, labelled. */
import { useQuery } from '@tanstack/react-query'
import { Download, FileSpreadsheet } from 'lucide-react'
import { useId, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Checkbox } from '#/components/ui/checkbox'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { useT } from '#/lib/i18n'
import { bulkUrl, qt } from '#/lib/trust-api'

export function IndexBulkDownload({ code }: { code: string }) {
  const t = useT()
  const q = useQuery(qt.bulkSummary(code))
  const [year, setYear] = useState<number | null>(null)
  const [issuer, setIssuer] = useState(false)
  const yid = useId()
  const cid = useId()
  return (
    <section className="mt-8" aria-labelledby="bulk-h" data-testid="index-bulk">
      <h2 id="bulk-h" className="text-lg font-semibold">{t('Download annual reports', 'Geschäftsberichte herunterladen')}</h2>
      <p className="mt-1 max-w-[70ch] text-sm text-muted-foreground">
        {t('All annual reports of the members for one fiscal year: a manifest with source and licence per report, the standardised figures as CSV, and the converted text where the source licence allows passing it on.',
          'Alle Geschäftsberichte der Mitglieder für ein Geschäftsjahr: ein Verzeichnis mit Quelle und Lizenz je Bericht, die standardisierten Kennzahlen als CSV und der umgewandelte Text, soweit die Lizenz der Quelle die Weitergabe erlaubt.')}
      </p>
      <Card className="mt-3 p-4 shadow-none">
        {q.isPending ? <Skeleton className="h-24 w-full" role="status" aria-label={t('Loading report counts', 'Anzahl der Berichte wird geladen')} />
          : q.isError || !q.data ? <output className="block text-sm text-muted-foreground">{t('Report counts could not be loaded.', 'Die Anzahl der Berichte konnte nicht geladen werden.')}</output>
          : q.data.years.length === 0 ? <output className="block text-sm text-muted-foreground" data-testid="bulk-empty">{t('No annual reports of the members are collected yet.', 'Von den Mitgliedern sind noch keine Geschäftsberichte erfasst.')}</output>
          : (() => {
            const d = q.data
            const y = year ?? d.years[0].fiscal_year
            const row = d.years.find((r) => r.fiscal_year === y) ?? d.years[0]
            const tooBig = d.members > d.max_zip_members
            return (
              <div className="space-y-4">
                <div className="flex flex-wrap items-end gap-4">
                  <div className="space-y-1">
                    <Label htmlFor={yid}>{t('Fiscal year', 'Geschäftsjahr')}</Label>
                    <select id={yid} name="fiscal_year" value={y} onChange={(e) => setYear(Number(e.target.value))}
                      className="h-9 rounded-md border border-input bg-background px-3 text-base md:text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring">
                      {d.years.map((r) => <option key={r.fiscal_year} value={r.fiscal_year}>{r.fiscal_year}</option>)}
                    </select>
                  </div>
                  <p className="sr-only" role="status">{t(`${y}: ${row.companies} of ${d.members} companies`, `${y}: ${row.companies} von ${d.members} Unternehmen`)}</p>
                  <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-sm sm:grid-cols-4">
                    <div><dt className="text-muted-foreground">{t('Companies', 'Unternehmen')}</dt><dd className="font-mono tabular-nums">{row.companies} {t('of', 'von')} {d.members}</dd></div>
                    <div><dt className="text-muted-foreground">{t('With text', 'Mit Text')}</dt><dd className="font-mono tabular-nums">{row.with_text}</dd></div>
                    <div><dt className="text-muted-foreground">{t('With figures', 'Mit Kennzahlen')}</dt><dd className="font-mono tabular-nums">{row.with_financials}</dd></div>
                    <div><dt className="text-muted-foreground">{t('Shareable text', 'Weitergebbarer Text')}</dt><dd className="font-mono tabular-nums">{row.redistributable}</dd></div>
                  </dl>
                </div>
                {d.local_research && (
                  <div className="flex items-start gap-2">
                    <Checkbox id={cid} checked={issuer} onCheckedChange={(v) => setIssuer(v === true)} />
                    <Label htmlFor={cid} className="block min-h-6 text-sm font-normal leading-snug">
                      {t('Include text of reports from issuer websites', 'Text der Berichte von Emittenten-Websites einschließen')}
                      <span className="block text-xs text-warning">{t('Local research use only on this instance; the ZIP is labelled and must not be passed on.', 'Nur für die lokale Forschung auf dieser Instanz; das ZIP ist gekennzeichnet und darf nicht weitergegeben werden.')}</span>
                    </Label>
                  </div>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button asChild size="sm" variant="outline">
                    <a href={bulkUrl(d.index, y, { format: 'csv' })} download data-testid="bulk-manifest"><FileSpreadsheet aria-hidden="true" /> {t('Manifest (CSV)', 'Verzeichnis (CSV)')}</a>
                  </Button>
                  <Button asChild size="sm" variant="outline">
                    <a href={bulkUrl(d.index, y, { content: 'financials' })} download><Download aria-hidden="true" /> {t('Figures (ZIP)', 'Kennzahlen (ZIP)')}</a>
                  </Button>
                  {!tooBig && (
                    <Button asChild size="sm">
                      <a href={bulkUrl(d.index, y, { content: 'all', issuerText: issuer })} download data-testid="bulk-zip"><Download aria-hidden="true" /> {t('Figures and text (ZIP)', 'Kennzahlen und Text (ZIP)')}</a>
                    </Button>
                  )}
                </div>
                {tooBig && <p className="text-xs text-muted-foreground">{t(`With ${d.members} members the text ZIP is too large for the browser. On a self-hosted instance run`, `Bei ${d.members} Mitgliedern ist das Text-ZIP zu groß für den Browser. Auf einer selbst betriebenen Instanz ausführen:`)} <code className="font-mono">python -m app.bulk_reports --index {d.index} --year {y}</code>.</p>}
                <p className="text-xs text-muted-foreground">{t('Never included:', 'Nie enthalten:')} {d.excluded.join('; ')}. {t('Originals: links in the manifest, or', 'Originale: Links im Verzeichnis oder')} <code className="font-mono">--originals</code> {t('with the command line tool.', 'mit dem Kommandozeilenwerkzeug.')}</p>
              </div>
            )
          })()}
      </Card>
    </section>
  )
}
