import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { History } from 'lucide-react'
import { useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, PageHeader } from '#/components/of/data'
import { fmtInput } from '#/components/of/explain'
import { Page } from '#/components/of/shell'
import { fixed } from '#/lib/format'
import { tr, useT } from '#/lib/i18n'
import { type Correction, CORRECTION_KINDS, type CorrectionKind, qm } from '#/lib/methods-api'
import { cn } from '#/lib/utils'

interface Search { company?: string; kind?: CorrectionKind; line_item?: string; offset?: number }

export const Route = createFileRoute('/corrections')({
  head: () => ({ meta: [{ title: tr('Correction log · Open Company Facts', 'Korrekturlog · Open Company Facts') }] }),
  validateSearch: (s: Record<string, unknown>): Search => ({
    company: typeof s.company === 'string' && s.company.trim() ? s.company.trim().slice(0, 120) : undefined,
    kind: CORRECTION_KINDS.includes(s.kind as CorrectionKind) ? (s.kind as CorrectionKind) : undefined,
    line_item: typeof s.line_item === 'string' && /^[a-z0-9_]{1,80}$/.test(s.line_item) ? s.line_item : undefined,
    offset: Number.isInteger(Number(s.offset)) && Number(s.offset) > 0 ? Number(s.offset) : undefined,
  }),
  component: CorrectionsPage,
})

function Value({ v, cur }: { v: number | null; cur: string | null }) {
  return v === null ? <span className="text-muted-foreground">—</span> : <>{fmtInput(v)}{cur && cur !== 'N/A' ? <span className="ml-1 text-xs text-muted-foreground">{cur}</span> : null}</>
}

function FilingLink({ f, fallback }: { f: Correction['old_filing']; fallback: string }) {
  if (!f) return null
  return <Link to="/filings/$id" params={{ id: f.id }} className="text-link hover:underline">{f.title ?? fallback}{f.released ? ` (${f.released})` : ''}</Link>
}

function Row({ c }: { c: Correction }) {
  const t = useT()
  const day = c.effective_at.slice(0, 10)
  if (c.kind === 'method_change') {
    return (
      <tr className="align-top">
        <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">{day}</td>
        <td className="px-4 py-2.5" colSpan={3}>
          <span className="font-medium">{c.component_label}</span>
          <span className="block font-mono text-xs text-muted-foreground">{c.version_from} → {c.version_to}</span>
        </td>
        <td className="px-4 py-2.5 text-right font-mono text-xs">{c.values_affected != null ? t(`${c.values_affected.toLocaleString()} values`, `${c.values_affected.toLocaleString('de-DE')} Werte`) : ''}</td>
        <td className="px-4 py-2.5">{c.kind_label}</td>
      </tr>
    )
  }
  return (
    <tr className="align-top">
      <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">{day}</td>
      <td className="px-4 py-2.5">
        {c.company && <Link to="/companies/$slug" params={{ slug: c.company.slug }} className="text-link hover:underline">{c.company.name}</Link>}
        <span className="block text-xs text-muted-foreground">
          {c.line_item_code ? <Link to="/methods/$code" params={{ code: c.line_item_code }} className="hover:underline">{c.line_item_label}</Link> : c.line_item_label}
          {c.fiscal_year ? ` · FY${c.fiscal_year}` : ''}{c.fiscal_period && c.fiscal_period !== 'FY' ? ` ${c.fiscal_period}` : ''}
        </span>
      </td>
      <td className="px-4 py-2.5 text-right font-mono whitespace-nowrap"><Value v={c.old_value} cur={c.old_currency} /></td>
      <td className="px-4 py-2.5 text-right font-mono whitespace-nowrap"><Value v={c.new_value} cur={c.new_currency} /></td>
      <td className="px-4 py-2.5 text-right font-mono whitespace-nowrap">{c.rel_change == null ? '—' : `${c.rel_change >= 0 ? '+' : ''}${fixed(c.rel_change * 100, 1)} %`}</td>
      <td className="px-4 py-2.5">
        {c.kind_label}
        <span className="block text-xs text-muted-foreground">
          {c.new_filing && c.new_filing.id !== c.old_filing?.id
            ? <>{t('now from', 'jetzt aus')} <FilingLink f={c.new_filing} fallback={t('filing', 'Bericht')} /></>
            : <FilingLink f={c.old_filing} fallback={t('filing', 'Bericht')} />}
          {c.note ? ` · ${c.note}` : ''}
          {c.old_mapping_version && c.new_mapping_version && c.old_mapping_version !== c.new_mapping_version ? ` · ${c.old_mapping_version} → ${c.new_mapping_version}` : ''}
        </span>
      </td>
    </tr>
  )
}

function CorrectionsPage() {
  const t = useT()
  const sp = Route.useSearch()
  const navigate = useNavigate({ from: '/corrections' })
  const [company, setCompany] = useState(sp.company ?? '')
  const q = useQuery(qm.corrections(sp))
  const set = (p: Partial<Search>) => void navigate({ search: (s) => ({ ...s, offset: undefined, ...p }) })
  const d = q.data
  const legend = d?.kinds.find((k) => k.kind === sp.kind)
  return (
    <Page>
      <PageHeader
        title={t('Correction log', 'Korrekturlog')}
        lede={t('Every relevant change of a published figure, written automatically: restatements by the issuer, corrected readings, values withdrawn, and new versions of the mappings. Unchanged re-reads are not listed.',
          'Jede relevante Änderung einer veröffentlichten Zahl, automatisch erfasst: Anpassungen durch den Emittenten, korrigierte Auslesungen, zurückgezogene Werte und neue Versionen der Zuordnungen. Unveränderte Neu-Auslesungen sind nicht aufgeführt.')}
        actions={<>
          <Link to="/methods" className="text-sm text-link hover:underline">{t('Methods', 'Methodik')}</Link>
          <Link to="/known-limitations" className="text-sm text-link hover:underline">{t('Known limitations', 'Bekannte Grenzen')}</Link>
        </>}
      />
      <form className="mt-8 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); set({ company: company.trim() || undefined }) }}>
        <div>
          <label htmlFor="corr-company" className="block text-xs text-muted-foreground">{t('Company (slug, LEI or id)', 'Unternehmen (Slug, LEI oder ID)')}</label>
          <Input id="corr-company" value={company} onChange={(e) => setCompany(e.target.value)} className="mt-1 w-64" />
        </div>
        <Button type="submit" variant="outline">{t('Filter', 'Filtern')}</Button>
        {(sp.company || sp.line_item) && (
          <Button type="button" variant="ghost" onClick={() => { setCompany(''); set({ company: undefined, line_item: undefined }) }}>
            {t('Show all companies', 'Alle Unternehmen zeigen')}
          </Button>
        )}
      </form>
      <fieldset className="mt-4 flex flex-wrap gap-1">
        <legend className="sr-only">{t('Kind of change', 'Art der Änderung')}</legend>
        {([undefined, ...CORRECTION_KINDS] as (CorrectionKind | undefined)[]).map((k) => (
          <button key={k ?? 'all'} type="button" aria-pressed={sp.kind === k} onClick={() => set({ kind: k })}
            className={cn('min-h-8 rounded-sm border px-2.5 text-sm focus-visible:outline-2 focus-visible:outline-ring',
              sp.kind === k ? 'border-foreground text-foreground' : 'text-muted-foreground hover:text-foreground')}>
            {k ? d?.kinds.find((x) => x.kind === k)?.label ?? k : t('All', 'Alle')}
            {k && d ? <span className="ml-1 font-mono text-xs">{d.counts[k]}</span> : null}
          </button>
        ))}
      </fieldset>
      {legend && <p className="mt-2 max-w-[80ch] text-sm text-muted-foreground">{legend.explanation}</p>}
      {sp.line_item && <p className="mt-2 text-sm">{t('Line item:', 'Posten:')} <Link to="/methods/$code" params={{ code: sp.line_item }} className="font-mono text-link hover:underline">{sp.line_item}</Link></p>}
      {q.isPending ? <Skeleton className="mt-6 h-96 w-full" role="status" aria-label={t('Loading corrections', 'Korrekturen werden geladen')} />
        : q.isError || !d ? (
          <Card className="mt-6 p-0 shadow-none"><EmptyState icon={<History className="size-5" aria-hidden="true" />} title={t('Correction log not available', 'Korrekturlog nicht verfügbar')} body={t('The company was not found or the API did not answer.', 'Das Unternehmen wurde nicht gefunden oder die API hat nicht geantwortet.')} /></Card>
        ) : d.items.length === 0 ? (
          <Card className="mt-6 p-0 shadow-none"><EmptyState icon={<History className="size-5" aria-hidden="true" />} title={t('No corrections', 'Keine Korrekturen')} body={t('Nothing in the log matches this filter.', 'Nichts im Log passt zu diesem Filter.')} /></Card>
        ) : (
          <>
            <Card className="mt-6 gap-0 overflow-x-auto p-0 shadow-none">
              <table className="w-full text-sm">
                <caption className="sr-only">{t('Corrections, newest first', 'Korrekturen, neueste zuerst')}</caption>
                <thead className="bg-muted">
                  <tr>
                    <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Effective', 'Wirksam')}</th>
                    <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Figure', 'Zahl')}</th>
                    <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Before', 'Vorher')}</th>
                    <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('After', 'Nachher')}</th>
                    <th scope="col" className="caps px-4 py-3 text-right font-medium">{t('Change', 'Änderung')}</th>
                    <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Why', 'Warum')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y">{d.items.map((c) => <Row key={c.id} c={c} />)}</tbody>
              </table>
            </Card>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm text-muted-foreground">
              <span>{t(`${d.total.toLocaleString()} entries`, `${d.total.toLocaleString('de-DE')} Einträge`)}{d.scanned_to ? t(` · history read up to ${d.scanned_to.slice(0, 10)}`, ` · Historie gelesen bis ${d.scanned_to.slice(0, 10)}`) : ''}</span>
              <span className="flex gap-2">
                {(sp.offset ?? 0) > 0 && <Button variant="outline" size="sm" onClick={() => set({ offset: Math.max(0, (sp.offset ?? 0) - 50) || undefined })}>{t('Newer', 'Neuer')}</Button>}
                {d.next_offset != null && <Button variant="outline" size="sm" onClick={() => set({ offset: d.next_offset ?? undefined })}>{t('Older', 'Älter')}</Button>}
              </span>
            </div>
          </>
        )}
    </Page>
  )
}
