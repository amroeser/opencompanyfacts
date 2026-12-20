import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { Landmark, X } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, FilterChip } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { amount, type BankRow, pct, qBanks, sourceLabel } from '#/lib/banks-api'
import { type T, tr, useT } from '#/lib/i18n'

type Search = { compare?: string; q?: string; source?: 'eba' | 'fdic' }

export const Route = createFileRoute('/banks')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    compare: typeof s.compare === 'string' && s.compare ? s.compare.slice(0, 600) : undefined,
    q: typeof s.q === 'string' && s.q ? s.q.slice(0, 100) : undefined,
    source: s.source === 'eba' || s.source === 'fdic' ? s.source : undefined,
  }),
  head: () => ({ meta: [{ title: tr('Bank capital · Open Company Facts', 'Eigenkapital von Banken · Open Company Facts') }] }),
  component: BanksPage,
})

const COLS = (t: T): { key: string; label: string }[] => [
  { key: 'cet1_ratio', label: 'CET1' },
  { key: 'total_capital_ratio', label: t('Total capital', 'Gesamtkapital') },
  { key: 'leverage_ratio', label: t('Leverage', 'Verschuldungsquote') },
  { key: 'npl_ratio', label: t('NPL ratio', 'NPL-Quote') },
  { key: 'rwa', label: 'RWA' },
  { key: 'total_assets', label: t('Total assets', 'Bilanzsumme') },
]

/** Supervisory capital and credit quality of EU and US banks; pick up to 10 to compare side by side. */
function BanksPage() {
  const t = useT()
  const sources = sourceLabel(t)
  const { compare, q, source } = Route.useSearch()
  const navigate = Route.useNavigate()
  const [text, setText] = useState(q ?? '')
  const picked = (compare ?? '').split(',').filter(Boolean).slice(0, 10)
  const list = useQuery(qBanks.list(q ?? '', source ?? ''))
  const cmp = useQuery(qBanks.compare(picked))
  const toggle = (slug: string) => {
    const next = picked.includes(slug) ? picked.filter((s) => s !== slug) : [...picked, slug].slice(0, 10)
    navigate({ search: (s: Search) => ({ ...s, compare: next.length ? next.join(',') : undefined }), replace: true })
  }

  return (
    <Page>
      <p className="caps">{t('Supervisory data', 'Aufsichtsdaten')}</p>
      <h1 className="mt-2 font-display text-headline font-semibold text-balance">{t('Bank capital & credit quality', 'Eigenkapital und Kreditqualität von Banken')}</h1>
      <p className="mt-1 max-w-[75ch] text-sm text-muted-foreground">
        {t('Capital ratios, leverage, non-performing loans and size from the EBA EU-wide transparency exercise (consolidated banking groups) and FDIC call reports (US insured banks). Select banks to compare them side by side.',
          'Kapitalquoten, Verschuldungsquote, notleidende Kredite und Größe aus der EU-weiten Transparenzübung der EBA (konsolidierte Bankengruppen) und den Call Reports der FDIC (versicherte US-Banken). Banken auswählen, um sie nebeneinander zu vergleichen.')}
      </p>

      {picked.length > 0 && (
        <section aria-labelledby="h-compare" className="mt-6">
          <h2 id="h-compare" className="text-base font-semibold">{t('Comparison', 'Vergleich')}</h2>
          <Card className="relative mt-3 gap-0 overflow-x-auto p-0 shadow-none">
            {cmp.isPending ? (
              <div role="status" aria-label={t('Loading comparison', 'Vergleich wird geladen')} className="space-y-2 p-4">{picked.map((k) => <Skeleton key={k} className="h-12" />)}</div>
            ) : cmp.isError || !cmp.data?.items.length ? (
              <p className="p-4 text-sm text-muted-foreground" role="status">{t('None of the selected banks has supervisory data. Remove them and pick again from the list below.', 'Für keine der ausgewählten Banken liegen Aufsichtsdaten vor. Bitte entfernen und neu aus der Liste unten wählen.')}</p>
            ) : (
              <BankTable rows={cmp.data.items} picked={picked} onToggle={toggle} caption={t('Selected banks', 'Ausgewählte Banken')} removable />
            )}
          </Card>
        </section>
      )}

      <section aria-labelledby="h-all" className="mt-8">
        <h2 id="h-all" className="text-base font-semibold">{t('All covered banks', 'Alle erfassten Banken')}</h2>
        <form className="mt-3 flex flex-wrap items-end gap-3" role="search"
          onSubmit={(ev) => { ev.preventDefault(); navigate({ search: (s: Search) => ({ ...s, q: text || undefined }), replace: true }) }}>
          <div className="grid gap-1.5">
            <Label htmlFor="bank-q">{t('Bank name or LEI', 'Name der Bank oder LEI')}</Label>
            <Input id="bank-q" type="search" name="bank" autoComplete="off" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} placeholder={t('e.g. Deutsche Bank…', 'z. B. Deutsche Bank …')} className="w-72 max-w-full" />
          </div>
          <div className="flex flex-wrap gap-2" role="group" aria-label={t('Source', 'Quelle')}>
            {(['eba', 'fdic'] as const).map((s) => (
              <FilterChip key={s} label={sources[s]} count={s === 'eba' ? 'EU' : 'US'} pressed={source === s}
                onPressedChange={(on) => navigate({ search: (x: Search) => ({ ...x, source: on ? s : undefined }), replace: true })} />
            ))}
          </div>
        </form>
        <Card className="relative mt-3 gap-0 overflow-x-auto p-0 shadow-none">
          {list.isPending ? (
            // a screenful of two-line bank rows, so the footer does not start in view and fly out when the list arrives
            <div role="status" aria-label={t('Loading banks', 'Banken werden geladen')} className="space-y-2 p-4">{Array.from({ length: 12 }, (_, i) => `sk-${i}`).map((k) => <Skeleton key={k} className="h-12" />)}</div>
          ) : list.isError ? (
            <p className="p-4 text-sm" role="alert">{t('Banks could not be loaded. Try again later.', 'Die Banken konnten nicht geladen werden. Bitte später erneut versuchen.')}</p>
          ) : !list.data?.items.length ? (
            <EmptyState icon={<Landmark className="size-5" aria-hidden />} title={t('No banks found', 'Keine Banken gefunden')}
              body={q ? t(`No covered bank matches “${q}”.`, `Keine erfasste Bank passt zu „${q}“.`) : t('This instance has no supervisory bank data yet. Run python -m app.banks all.', 'Diese Instanz hat noch keine Aufsichtsdaten zu Banken. python -m app.banks all ausführen.')} />
          ) : (
            <BankTable rows={list.data.items} picked={picked} onToggle={toggle} caption={t('Covered banks, largest first', 'Erfasste Banken, die größten zuerst')} />
          )}
        </Card>
        {list.data && (
          <p className="mt-3 text-xs text-muted-foreground">
            {list.data.note} {t('Sources:', 'Quellen:')} {Object.values(list.data.licences).join('; ')}.
          </p>
        )}
      </section>
    </Page>
  )
}

/** Compare key: the company page when the bank has one, else the supervisor's id ("eba:<LEI>", "fdic:<cert>"). */
function bankKey(r: BankRow): string {
  return r.company?.slug ?? `${r.source}:${r.entity_id}`
}

function BankTable({ rows, picked, onToggle, caption, removable }: {
  rows: BankRow[]; picked: string[]; onToggle: (slug: string) => void; caption: string; removable?: boolean
}) {
  const t = useT()
  const cols = COLS(t)
  const sources = sourceLabel(t)
  return (
    <table className="w-full min-w-[760px] text-sm">
      <caption className="sr-only">{caption}</caption>
      <thead className="border-b text-left text-xs text-muted-foreground">
        <tr>
          <th scope="col" className="px-4 py-2 font-medium">{t('Bank', 'Bank')}</th>
          <th scope="col" className="px-2 py-2 font-medium">{t('Date', 'Stichtag')}</th>
          {cols.map((c) => <th key={c.key} scope="col" className="px-2 py-2 text-right font-medium whitespace-nowrap">{c.label}</th>)}
          <th scope="col" className="px-4 py-2"><span className="sr-only">{t('Compare', 'Vergleichen')}</span></th>
        </tr>
      </thead>
      <tbody className="divide-y">
        {rows.map((r) => {
          const key = bankKey(r)
          const on = picked.includes(key)
          return (
            <tr key={`${r.source}-${r.entity_id}`}>
              <th scope="row" className="max-w-[18rem] px-4 py-2 text-left font-normal">
                {r.company ? (
                  <Link to="/companies/$slug" params={{ slug: r.company.slug }} className="font-medium text-link hover:underline">{r.entity_name}</Link>
                ) : <span className="font-medium">{r.entity_name}</span>}
                <span className="block text-xs text-muted-foreground">{sources[r.source]}</span>
              </th>
              <td className="px-2 py-2 font-mono text-xs whitespace-nowrap text-muted-foreground">{r.ref_date}</td>
              {cols.map((c) => (
                <td key={c.key} className="px-2 py-2 text-right font-mono whitespace-nowrap tabular-nums">
                  {r.units[c.key] === 'ratio' ? pct(r.metrics[c.key]) : amount(r.metrics[c.key], r.units[c.key])}
                </td>
              ))}
              <td className="px-4 py-2 text-right">
                <button type="button" onClick={() => onToggle(key)} aria-pressed={on}
                  className="inline-flex min-h-7 items-center gap-1 rounded-md border px-2 py-1 text-xs whitespace-nowrap hover:border-border-strong focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring">
                  {removable ? <><X className="size-3" aria-hidden /> {t('Remove', 'Entfernen')}</> : on ? t('Selected', 'Ausgewählt') : t('Compare', 'Vergleichen')}
                  <span className="sr-only"> {r.entity_name}</span>
                </button>
              </td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
