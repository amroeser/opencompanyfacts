import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { Download, Table2 } from 'lucide-react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { ScrollRegion } from '#/components/of/financial-table'
import { useT } from '#/lib/i18n'
import { type DocTable, qt, tableCsv } from '#/lib/tables-api'

function downloadCsv(t: DocTable) {
  const blob = new Blob([tableCsv(t)], { type: 'text/csv;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `table-${t.page ?? 'x'}-${t.ordinal + 1}.csv`
  a.click()
  URL.revokeObjectURL(a.href)
}

/** "Tables" view of the filing viewer: every table found in the document, with page link and CSV download. */
export function FilingTables({ filingId }: { filingId: string }) {
  const t = useT()
  const tables = useQuery(qt.filingTables(filingId))
  if (tables.isPending) return <div role="status" aria-label={t('Loading tables…', 'Tabellen werden geladen …')} className="space-y-3"><Skeleton className="h-32 w-full" /><Skeleton className="h-32 w-full" /></div>
  if (tables.isError || !tables.data || tables.data.length === 0) {
    return (
      <Card className="p-0">
        <EmptyState icon={<Table2 className="size-5" aria-hidden="true" />} title={t('No tables extracted yet', 'Noch keine Tabellen ausgelesen')} body={t('Tables are read from the original in the background. Use the text view until they are ready.', 'Tabellen werden im Hintergrund aus dem Original gelesen. Bis dahin steht die Textansicht zur Verfügung.')} />
      </Card>
    )
  }
  return (
    <div className="space-y-6">
      <p className="text-sm text-muted-foreground">
        {t(`${tables.data.length} tables found in this document. Numbers are shown as printed; units come from the table caption or header.`, `${tables.data.length} Tabellen in diesem Dokument. Zahlen wie gedruckt; Einheiten aus Tabellentitel oder -kopf.`)}
      </p>
      {tables.data.map((tb) => (
        // an annual report can hold hundreds of tables: let the browser skip laying out the ones off-screen
        <Card key={tb.id} className="gap-0 overflow-hidden p-0 [contain-intrinsic-size:auto_360px] [content-visibility:auto]">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b px-4 py-3">
            <div className="min-w-0">
              <h3 className="text-sm font-semibold break-words">{tb.caption || t(`Table ${tb.ordinal + 1}`, `Tabelle ${tb.ordinal + 1}`)}</h3>
              <p className="mt-0.5 font-mono text-xs text-muted-foreground">
                {tb.page ? t(`page ${tb.page}`, `Seite ${tb.page}`) : t('page unknown', 'Seite unbekannt')}
                {tb.unit_text ? ` · ${tb.unit_text}` : ''}
                {tb.kpis.length > 0 ? ` · KPIs: ${tb.kpis.length}` : ''}
              </p>
            </div>
            <div className="flex gap-2">
              {tb.char_offset != null && (
                <Button variant="ghost" size="sm" asChild>
                  <Link to="/filings/$id" params={{ id: filingId }} search={{ at: tb.char_offset }}>{t('Show in text', 'Im Text zeigen')}</Link>
                </Button>
              )}
              <Button variant="outline" size="sm" onClick={() => downloadCsv(tb)} aria-label={t(`Download table ${tb.ordinal + 1} as CSV`, `Tabelle ${tb.ordinal + 1} als CSV herunterladen`)}>
                <Download aria-hidden="true" />CSV
              </Button>
            </div>
          </div>
          <ScrollRegion label={t(`Table ${tb.ordinal + 1}, scrolls sideways`, `Tabelle ${tb.ordinal + 1}, seitlich scrollbar`)}>
            <table className="w-full text-sm">
              <caption className="sr-only">{tb.caption || t(`Table ${tb.ordinal + 1}`, `Tabelle ${tb.ordinal + 1}`)}{tb.page ? t(`, page ${tb.page}`, `, Seite ${tb.page}`) : ''}</caption>
              {tb.header.length > 0 && (
                <thead className="bg-muted">
                  {tb.header.map((h, i) => (
                    // biome-ignore lint/suspicious/noArrayIndexKey: static table rows
                    <tr key={i}>{h.map((c, j) => <th key={j} scope="col" className="px-3 py-2 text-left text-xs font-medium whitespace-nowrap text-muted-foreground">{c}</th>)}</tr>
                  ))}
                </thead>
              )}
              <tbody className="divide-y">
                {(tb.rows ?? []).map((r, i) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: static table rows
                  <tr key={i}>
                    {r.map((c, j) => j === 0
                      // biome-ignore lint/suspicious/noArrayIndexKey: static table cells
                      ? <th key={j} scope="row" className="min-w-[12rem] px-3 py-1.5 text-left font-normal">{c}</th>
                      // biome-ignore lint/suspicious/noArrayIndexKey: static table cells
                      : <td key={j} className="px-3 py-1.5 text-right font-mono whitespace-nowrap tabular-nums">{c}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        </Card>
      ))}
    </div>
  )
}
