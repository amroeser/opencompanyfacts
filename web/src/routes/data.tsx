import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Activity, Database, Download, ListTree, ShieldCheck } from 'lucide-react'
import { useMemo } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Skeleton } from '#/components/ui/skeleton'
import { DataStatusTable } from '#/components/of/data-status-listed'
import { EmptyState } from '#/components/of/data'
import { DataFreshness } from '#/components/of/data-freshness'
import { DataStatus } from '#/components/of/data-status'
import { formatAmount } from '#/components/of/financial-table'
import { statementLabels } from '#/components/of/financials-v3'
import { Page } from '#/components/of/shell'
import { fixed } from '#/lib/format'
import { numLocale, type T, tr, useT } from '#/lib/i18n'
import { type ExportFile, type ExportSnapshot, exportUrl, isNotReady, q3, qc } from '#/lib/api'

type Tab = 'exports' | 'line-items' | 'quality' | 'status'
type DataSearch = { tab?: Exclude<Tab, 'exports'>; q?: string; statement?: string }
export const Route = createFileRoute('/data')({
  validateSearch: (s: Record<string, unknown>): DataSearch => ({
    ...(s.tab === 'line-items' || s.tab === 'quality' || s.tab === 'status' ? { tab: s.tab } : {}),
    ...(typeof s.q === 'string' && s.q ? { q: s.q.slice(0, 100) } : {}),
    ...(typeof s.statement === 'string' && s.statement ? { statement: s.statement.slice(0, 40) } : {}),
  }),
  head: () => ({ meta: [{ title: tr('Data · Open Company Facts', 'Daten · Open Company Facts') }] }),
  component: DataPage,
})

const bytes = (n?: number | null) => {
  if (!n && n !== 0) return '—'
  const u = ['B', 'KB', 'MB', 'GB']
  let i = 0
  let v = n
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++ }
  return `${fixed(v, v < 10 && i > 0 ? 1 : 0)} ${u[i]}`
}

const FLAG_TEXT = (t: T): Record<string, string> => ({
  yoy_jump: t('more than 60% change against the previous year', 'mehr als 60 % Veränderung gegenüber dem Vorjahr'),
  bs_not_balanced: t('assets ≠ liabilities + equity', 'Aktiva ≠ Verbindlichkeiten + Eigenkapital'),
  margin_out_of_range: t('implausible margin', 'unplausible Marge'),
  sign_unexpected: t('unexpected sign', 'unerwartetes Vorzeichen'),
  calc_mismatch: t('does not match the sum of its components', 'entspricht nicht der Summe seiner Bestandteile'),
})

/** /data: open bulk exports, the line-item taxonomy with its mappings, and the quality-check list. */
function DataPage() {
  const t = useT()
  const { tab = 'exports' } = Route.useSearch()
  const tabs: { key: Tab; label: string; icon: React.ReactNode }[] = [
    { key: 'exports', label: t('Bulk exports', 'Gesamtexporte'), icon: <Download className="size-4" aria-hidden="true" /> },
    { key: 'line-items', label: t('Line items', 'Posten'), icon: <ListTree className="size-4" aria-hidden="true" /> },
    { key: 'quality', label: t('Quality checks', 'Qualitätsprüfungen'), icon: <ShieldCheck className="size-4" aria-hidden="true" /> },
    { key: 'status', label: t('Data status', 'Datenstatus'), icon: <Activity className="size-4" aria-hidden="true" /> },
  ]
  return (
    <Page>
      <p className="caps">{t('Open data', 'Offene Daten')}</p>
      <h1 className="mt-2 font-display text-headline font-semibold">{t('Data', 'Daten')}</h1>
      <p className="mt-2 max-w-[65ch] text-muted-foreground">
        {t('Everything on this site is available in bulk. The taxonomy that turns XBRL facts into comparable line items is public, and so is every value that failed a plausibility check.', 'Alle Daten dieser Website gibt es auch gesammelt zum Download. Die Taxonomie, die XBRL-Fakten in vergleichbare Posten überführt, ist öffentlich – ebenso jeder Wert, der eine Plausibilitätsprüfung nicht bestanden hat.')}
      </p>
      <nav aria-label={t('Data sections', 'Datenbereiche')} className="mt-8 border-b">
        <ul className="-mb-px flex gap-6 overflow-x-auto">
          {tabs.map((x) => (
            <li key={x.key}>
              <Link
                to="/data"
                search={x.key === 'exports' ? {} : { tab: x.key }}
                replace
                aria-current={tab === x.key ? 'page' : undefined}
                className={`inline-flex h-12 items-center gap-2 border-b-2 text-sm font-medium whitespace-nowrap ${tab === x.key ? 'border-brand text-foreground' : 'border-transparent text-muted-foreground hover:text-foreground'}`}
              >
                {x.icon}{x.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
      <div className="mt-8">
        {tab === 'exports' && <Exports />}
        {tab === 'line-items' && <LineItems />}
        {tab === 'quality' && <Quality />}
        {tab === 'status' && <div className="space-y-10"><DataFreshness /><DataStatus /><DataStatusTable /></div>}
      </div>
    </Page>
  )
}

function Exports() {
  const t = useT()
  const ex = useQuery(q3.exports())
  const stats = useQuery(qc.stats())
  if (ex.isPending) return <div role="status" aria-label={t('Loading exports', 'Exporte werden geladen')} className="space-y-3"><Skeleton className="h-14" /><Skeleton className="h-14" /><Skeleton className="h-14" /></div>
  // API returns snapshots (newest first), each with its files; older shapes: plain file list or { items }
  const raw = ex.data
  const snapshots: ExportSnapshot[] = Array.isArray(raw) && raw.length > 0 && 'files' in raw[0] ? (raw as ExportSnapshot[]) : []
  const latest = snapshots[0]
  const items: ExportFile[] = latest ? latest.files : Array.isArray(raw) ? (raw as ExportFile[]) : raw && 'items' in raw ? raw.items : []
  if (ex.isError || items.length === 0) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState
          icon={<Database className="size-5" aria-hidden="true" />}
          title={ex.isError && !isNotReady(ex.error) ? t('Exports could not be loaded. Reload the page in a moment.', 'Die Exporte konnten nicht geladen werden. Bitte die Seite gleich neu laden.') : t('No export has been built yet', 'Es wurde noch kein Export erstellt')}
          body={t(`Nightly Parquet and DuckDB snapshots of companies, filings, XBRL facts and standardised values appear here.${stats.data ? ` The next one will contain ${stats.data.filings.toLocaleString(numLocale())} filings from ${stats.data.companies} companies.` : ''}`, `Hier erscheinen nächtliche Parquet- und DuckDB-Stände von Unternehmen, Dokumenten, XBRL-Fakten und standardisierten Werten.${stats.data ? ` Der nächste wird ${stats.data.filings.toLocaleString(numLocale())} Dokumente von ${stats.data.companies} Unternehmen enthalten.` : ''}`)}
        />
      </Card>
    )
  }
  return (
    <div className="space-y-4">
      {latest && (
        <p className="text-sm text-muted-foreground">
          {t('Snapshot of ', 'Stand vom ')}<span className="font-mono text-foreground">{latest.date}</span>
          {latest.generated_at && <> · {t('built', 'erstellt')} {latest.generated_at.slice(11, 16)} UTC</>}
          {snapshots.length > 1 && <> · {t(`${snapshots.length - 1} older snapshot${snapshots.length > 2 ? 's' : ''} kept`, `${snapshots.length - 1} ${snapshots.length > 2 ? 'ältere Stände' : 'älterer Stand'} aufbewahrt`)}</>}
        </p>
      )}
      {latest?.licence && (
        <section aria-labelledby="h-licence" className="rounded-lg border p-4 text-sm">
          <h2 id="h-licence" className="font-medium">{t('Licence (applies to every file below)', 'Lizenz (gilt für alle Dateien unten)')}</h2>
          <p className="mt-2 whitespace-pre-line text-muted-foreground">{latest.licence}</p>
          {latest.notes && <p className="mt-2 text-muted-foreground">{t('Notes: ', 'Hinweise: ')}{latest.notes}</p>}
        </section>
      )}
      <div className="relative overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label={t('Export files, scrolls sideways', 'Exportdateien, seitlich scrollbar')}>
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">{t('Bulk export files with rows and size', 'Exportdateien mit Zeilenzahl und Größe')}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('File', 'Datei')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Rows', 'Zeilen')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Size', 'Größe')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium"><span className="sr-only">{t('Download', 'Herunterladen')}</span></th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {items.map((f) => (
              <tr key={f.name} className="hover:bg-muted/50">
                <th scope="row" className="px-4 py-3 text-left font-medium">
                  <span className="font-mono">{f.name}</span>
                  {f.licence && <span className="block text-xs font-normal text-muted-foreground">{f.licence}</span>}
                  {f.sha256 && <span className="block truncate font-mono text-xs font-normal text-subtle" title={f.sha256}>sha256 {f.sha256.slice(0, 16)}…</span>}
                </th>
                <td className="px-4 py-3 text-right font-mono">{f.rows?.toLocaleString(numLocale()) ?? '—'}</td>
                <td className="px-4 py-3 text-right font-mono">{bytes(f.bytes)}</td>
                <td className="px-4 py-3 text-right">
                  <Button variant="outline" size="sm" asChild>
                    <a href={exportUrl(f)} download><Download aria-hidden="true" />{t('Download', 'Herunterladen')}<span className="sr-only"> {f.name}</span></a>
                  </Button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">{t('Every row keeps its source; sources.csv lists the upstream licence of each. Open a Parquet file in pandas, Polars or DuckDB; the DuckDB file holds every table at once.', 'Jede Zeile behält ihre Quelle; sources.csv nennt jeweils die Lizenz der Ursprungsquelle. Parquet-Dateien lassen sich in pandas, Polars oder DuckDB öffnen; die DuckDB-Datei enthält alle Tabellen zugleich.')}</p>
    </div>
  )
}

function LineItems() {
  const t = useT()
  const li = useQuery(q3.lineItems())
  // filters live in the URL: a filtered list can be shared and survives reload and back
  const { q: filter = '', statement = 'all' } = Route.useSearch()
  const navigate = Route.useNavigate()
  const setFilter = (v: string) => navigate({ search: (x: DataSearch) => ({ ...x, q: v || undefined }), replace: true })
  const setStatement = (v: string) => navigate({ search: (x: DataSearch) => ({ ...x, statement: v === 'all' ? undefined : v }), replace: true })
  const rows = useMemo(() => {
    const f = filter.trim().toLowerCase()
    return (li.data ?? []).filter((r) => (statement === 'all' || r.statement === statement) && (!f || r.name.toLowerCase().includes(f) || r.code.includes(f) || r.mappings?.some((m) => m.concept.toLowerCase().includes(f))))
  }, [li.data, filter, statement])
  if (li.isPending) return <div role="status" aria-label={t('Loading line items', 'Posten werden geladen')} className="space-y-3"><Skeleton className="h-10" /><Skeleton className="h-64" /></div>
  if (li.isError || !li.data?.length) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState icon={<ListTree className="size-5" aria-hidden="true" />} title={li.isError && !isNotReady(li.error) ? t('Line items could not be loaded', 'Die Posten konnten nicht geladen werden') : t('The line-item list is not published yet', 'Die Postenliste ist noch nicht veröffentlicht')} body={t('It lists every standardised line item and the XBRL concepts mapped to it, with the mapping version.', 'Sie nennt jeden standardisierten Posten und die ihm zugeordneten XBRL-Konzepte samt Version der Zuordnung.')} />
      </Card>
    )
  }
  const statements = [...new Set(li.data.map((r) => r.statement))]
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1 space-y-1">
          <label htmlFor="li-filter" className="text-sm text-muted-foreground">{t('Filter by name, code or concept', 'Nach Name, Code oder Konzept filtern')}</label>
          <Input id="li-filter" name="q" type="search" autoComplete="off" spellCheck={false} value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t('e.g. revenue, ifrs-full:Assets…', 'z. B. revenue, ifrs-full:Assets…')} />
        </div>
        <div className="space-y-1">
          <label htmlFor="li-st" className="text-sm text-muted-foreground">{t('Statement', 'Rechenwerk')}</label>
          <select id="li-st" name="statement" className="h-9 rounded-md border border-input bg-background px-2 text-sm" value={statement} onChange={(e) => setStatement(e.target.value)}>
            <option value="all">{t('All statements', 'Alle Rechenwerke')}</option>
            {statements.map((s) => <option key={s} value={s}>{statementLabels(t)[s] ?? s}</option>)}
          </select>
        </div>
      </div>
      <p className="text-sm text-muted-foreground">{t(`${rows.length} of ${li.data.length} line items`, `${rows.length} von ${li.data.length} Posten`)}</p>
      <div className="relative overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label={t('Line items, scrolls sideways', 'Posten, seitlich scrollbar')}>
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">{t('Standardised line items and their XBRL concept mappings', 'Standardisierte Posten und ihre Zuordnung zu XBRL-Konzepten')}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Line item', 'Posten')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Statement', 'Rechenwerk')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Mapped concepts (priority order)', 'Zugeordnete Konzepte (nach Priorität)')}</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((r) => (
              <tr key={r.code} className="align-top hover:bg-muted/50">
                <th scope="row" className="px-4 py-2.5 text-left font-medium" style={{ paddingLeft: `${16 + Math.min(r.depth ?? 0, 4) * 14}px` }}>
                  {r.name}
                  <span className="block font-mono text-xs font-normal text-subtle">{r.code}{r.template && r.template !== 'industrial' ? ` · ${r.template}` : ''}</span>
                </th>
                <td className="px-4 py-2.5 text-muted-foreground">{statementLabels(t)[r.statement] ?? r.statement}</td>
                <td className="px-4 py-2.5">
                  {r.mappings?.length ? (
                    <ul className="space-y-0.5 font-mono text-xs">
                      {r.mappings.map((m) => <li key={`${m.taxonomy}:${m.concept}`}>{m.taxonomy}:{m.concept}{m.mapping_version ? <span className="text-subtle"> · v{m.mapping_version}</span> : null}</li>)}
                    </ul>
                  ) : <span className="text-xs text-subtle">{t('derived or not mapped yet', 'abgeleitet oder noch nicht zugeordnet')}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function Quality() {
  const t = useT()
  const qf = useQuery(q3.qcFlags())
  if (qf.isPending) return <div role="status" aria-label={t('Loading quality checks', 'Qualitätsprüfungen werden geladen')} className="space-y-3"><Skeleton className="h-14" /><Skeleton className="h-14" /></div>
  if (qf.isError) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState icon={<ShieldCheck className="size-5" aria-hidden="true" />} title={isNotReady(qf.error) ? t('The quality-check list is not published yet', 'Die Liste der Qualitätsprüfungen ist noch nicht veröffentlicht') : t('Quality checks could not be loaded', 'Die Qualitätsprüfungen konnten nicht geladen werden')} body={t('Every standardised value is checked for balance, year-over-year jumps, signs and sums. Flagged values are shown with a warning, never silently changed.', 'Jeder standardisierte Wert wird auf Bilanzausgleich, Sprünge gegenüber dem Vorjahr, Vorzeichen und Summen geprüft. Auffällige Werte werden mit Warnhinweis gezeigt, nie stillschweigend geändert.')} />
      </Card>
    )
  }
  if (qf.data.length === 0) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState icon={<ShieldCheck className="size-5" aria-hidden="true" />} title={t('No value is flagged right now', 'Derzeit ist kein Wert markiert')} body={t('All standardised values pass the balance, year-over-year, sign and sum checks.', 'Alle standardisierten Werte bestehen die Prüfungen auf Bilanzausgleich, Vorjahresvergleich, Vorzeichen und Summen.')} />
      </Card>
    )
  }
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">{t(`${qf.data.length} flagged value${qf.data.length === 1 ? '' : 's'}. Check them against the source filing before you use them.`, `${qf.data.length} ${qf.data.length === 1 ? 'markierter Wert' : 'markierte Werte'}. Vor der Verwendung bitte mit dem Quelldokument abgleichen.`)}</p>
      <div className="relative overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label={t('Flagged values, scrolls sideways', 'Markierte Werte, seitlich scrollbar')}>
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">{t('Standardised values that failed a plausibility check', 'Standardisierte Werte, die eine Plausibilitätsprüfung nicht bestanden haben')}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Company', 'Unternehmen')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Line item', 'Posten')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Period', 'Periode')}</th>
              <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Value (m)', 'Wert (Mio.)')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Why', 'Grund')}</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {qf.data.map((f, i) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: flags have no id of their own
              <tr key={i} className="hover:bg-muted/50">
                <th scope="row" className="px-4 py-2.5 text-left font-medium">
                  {f.company_slug ? <Link to="/companies/$slug/financials" params={{ slug: f.company_slug }} className="text-link hover:underline">{f.company_name ?? f.company_slug}</Link> : (f.company_name ?? '—')}
                </th>
                <td className="px-4 py-2.5">{f.label ?? f.line_item_name ?? f.line_item_code}</td>
                <td className="px-4 py-2.5 text-right font-mono">{f.fiscal_period && f.fiscal_period !== 'FY' ? `${f.fiscal_period} ` : 'FY'}{f.fiscal_year}</td>
                <td className="px-4 py-2.5 text-right font-mono">{f.currency ? `${f.currency} ` : ''}{formatAmount(f.value, 'millions', f.line_item_code)}</td>
                <td className="px-4 py-2.5 text-warning">{/* API sends flags + reasons; older shape: qc_flags + reason */}
                  {f.reason ?? f.reasons?.join(' ') ?? (f.qc_flags ?? f.flags ?? []).map((x) => FLAG_TEXT(t)[x] ?? x).join(', ')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
