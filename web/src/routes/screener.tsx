import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ArrowDown, ArrowUp, Download, Plus, SlidersHorizontal, Trash2 } from 'lucide-react'
import { useId, useMemo, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { CompanyLogoById } from '#/components/of/company-logo'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { IndexSelect } from '#/components/of/index-select'
import { ScrollRegion } from '#/components/of/financial-table'
import { numLocale, type T, tr, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { downloadCsv } from '#/lib/download'
import { type Condition, fmtMetric, type Metric, qk, screenerQuery } from '#/lib/scores-api'

type Op = Condition['op']
const OPS: { v: Op; label: string }[] = [
  { v: 'gte', label: '≥' }, { v: 'gt', label: '>' }, { v: 'lte', label: '≤' }, { v: 'lt', label: '<' }, { v: 'eq', label: '=' }, { v: 'neq', label: '≠' },
]
const POPULAR = ['piotroski_f', 'quality_score', 'altman_z', 'operating_margin', 'net_margin', 'fcf_margin', 'roe', 'roa', 'revenue_growth',
  'net_debt', 'net_debt_to_ebitda', 'equity_ratio', 'current_ratio', 'revenue', 'net_income', 'free_cash_flow', 'payout_ratio']

const PRESETS = (t: T): { id: string; label: string; conds: Condition[]; sort?: string }[] => [
  { id: 'f-score', label: 'F-Score ≥ 7', conds: [{ code: 'piotroski_f', op: 'gte', value: 7 }], sort: 'piotroski_f' },
  { id: 'net-cash', label: t('Net cash', 'Nettofinanzvermögen'), conds: [{ code: 'net_debt', op: 'lt', value: 0 }], sort: 'quality_score' },
  { id: 'fcf-margin', label: t('FCF margin > 10%', 'FCF-Marge > 10 %'), conds: [{ code: 'fcf_margin', op: 'gt', value: 0.1 }], sort: 'fcf_margin' },
  { id: 'quality', label: t('Quality ≥ 80', 'Qualität ≥ 80'), conds: [{ code: 'quality_score', op: 'gte', value: 80 }], sort: 'quality_score' },
  { id: 'altman', label: t('Altman safe zone', 'Altman: sichere Zone'), conds: [{ code: 'altman_z', op: 'gt', value: 2.9 }], sort: 'altman_z' },
]

/** Column headers: sentence case, short lines (at most three) instead of a tall tracked-caps stack; full label in the title. */
const HEAD = 'py-2.5 align-bottom text-xs font-medium text-muted-foreground'

/** Country and industry under a company name: one line, the full text on hover and for screen readers. */
function MetaLine({ parts }: { parts: (string | null | undefined)[] }) {
  const text = parts.filter(Boolean).join(' · ')
  if (!text) return null
  return <span className="block max-w-[18rem] truncate text-xs font-normal text-muted-foreground" title={text}>{text}</span>
}

interface Search { c?: string; country?: string; industry?: string; index?: string; sort?: string; order?: 'asc' | 'desc'; page?: number }

const encode = (cs: Condition[]) => cs.map((c) => `${c.code}:${c.op}:${c.value}`).join(',')
function decode(s?: string): Condition[] {
  if (!s) return []
  return s.split(',').map((x) => x.split(':')).filter((p) => p.length === 3 && !Number.isNaN(Number(p[2])) && OPS.some((o) => o.v === p[1]))
    .map(([code, op, value]) => ({ code, op: op as Op, value: Number(value) }))
}

export const Route = createFileRoute('/screener')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    c: typeof s.c === 'string' ? s.c.slice(0, 600) : undefined,
    country: typeof s.country === 'string' ? s.country.slice(0, 120) : undefined,
    industry: typeof s.industry === 'string' ? s.industry.slice(0, 100) : undefined,
    index: typeof s.index === 'string' && /^[A-Z0-9]{2,12}$/.test(s.index) ? s.index : undefined,
    sort: typeof s.sort === 'string' ? s.sort.slice(0, 80) : undefined,
    order: s.order === 'asc' ? 'asc' : s.order === 'desc' ? 'desc' : undefined,
    page: typeof s.page === 'number' && s.page > 0 ? Math.floor(s.page) : undefined,
  }),
  head: () => ({ meta: [{ title: tr('Screener · Open Company Facts', 'Screener · Open Company Facts') }] }),
  component: ScreenerPage,
})

/** Filter companies on standardised figures, ratios and scores. All state lives in the URL (shareable, reproducible). */
function ScreenerPage() {
  const t = useT()
  const s = Route.useSearch()
  const navigate = useNavigate({ from: '/screener' })
  const conds = useMemo(() => decode(s.c), [s.c])
  const sort = s.sort ?? 'quality_score'
  const order = s.order ?? 'desc'
  const page = s.page ?? 1
  const metrics = useQuery(qk.metrics())
  const byCode = useMemo(() => Object.fromEntries((metrics.data ?? []).map((m) => [m.code, m])) as Record<string, Metric>, [metrics.data])
  const countries = s.country ? s.country.split(',').filter(Boolean) : []
  const res = useQuery(screenerQuery({ conds, country: countries, industry: s.industry, index: s.index, sort, order, offset: (page - 1) * 50 }))
  const set = (patch: Partial<Search>) => navigate({ search: (prev) => ({ ...prev, page: undefined, ...patch }), replace: true, resetScroll: false })

  const setSort = (code: string) => set({ sort: code, order: sort === code && order === 'desc' ? 'asc' : 'desc' })
  const exportCsv = () => {
    const d = res.data
    if (!d) return
    downloadCsv([['Company', 'Country', 'Industry', 'Fiscal year', 'Currency', ...d.columns.map((m) => m.label)],
      ...d.items.map((r) => [r.name, r.country_code ?? '', r.industry ?? '', r.fiscal_year, r.currency ?? '', ...d.columns.map((m) => r.values[m.code] ?? null)])], 'opencompanyfacts-screener')
  }

  return (
    <Page>
      <header className="max-w-3xl">
        <h1 className="font-display text-headline font-semibold">{t('Find companies by their numbers', 'Unternehmen nach ihren Kennzahlen finden')}</h1>
        <p className="mt-2 text-muted-foreground">{t('Filter on standardised line items, ratios and scores from each company’s latest fiscal year. Every value links back to its filing.', 'Filtern Sie nach standardisierten Posten, Kennzahlen und Scores aus dem jeweils letzten Geschäftsjahr. Jeder Wert verweist auf seine Quelle.')}</p>
      </header>

      <div className="mt-6 flex flex-wrap gap-2" role="group" aria-label={t('Presets', 'Vorlagen')}>
        {PRESETS(t).map((p) => (
          <Button key={p.id} size="sm" variant="outline" onClick={() => set({ c: encode(p.conds), sort: p.sort ?? sort, order: 'desc' })}>{p.label}</Button>
        ))}
        <Button asChild size="sm" variant="outline"><Link to="/screener/red-flags">{t('Red flags', 'Warnsignale')}</Link></Button>
      </div>

      <Card className="mt-4 gap-4 p-4 shadow-none">
        <h2 className="flex items-center gap-2 text-sm font-semibold"><SlidersHorizontal className="size-4" aria-hidden="true" /> {t('Conditions', 'Bedingungen')}</h2>
        {conds.length === 0 && <p className="text-sm text-muted-foreground">{t('No conditions: all companies with standardised figures are listed.', 'Keine Bedingungen: Alle Unternehmen mit standardisierten Kennzahlen werden aufgeführt.')}</p>}
        <ul className="space-y-2">
          {conds.map((c, i) => (
            <ConditionRow key={`${c.code}-${i}`} index={i} cond={c} metrics={metrics.data ?? []}
              onChange={(nc) => set({ c: encode(conds.map((x, j) => (j === i ? nc : x))) })}
              onRemove={() => set({ c: encode(conds.filter((_, j) => j !== i)) || undefined })} />
          ))}
        </ul>
        <div className="flex flex-wrap items-end gap-3">
          <Button size="sm" variant="outline" className="h-9" onClick={() => set({ c: encode([...conds, { code: 'roe', op: 'gte', value: 0.15 }]) })}>
            <Plus aria-hidden="true" /> {t('Add condition', 'Bedingung hinzufügen')}
          </Button>
          <TextFilter label={t('Countries (ISO, comma)', 'Länder (ISO, Komma)')} name="country" code value={s.country ?? ''} placeholder="DE,NL,US…" onCommit={(v) => set({ country: v.toUpperCase().replace(/[^A-Z,]/g, '') || undefined })} />
          <TextFilter label={t('Industry contains', 'Branche enthält')} name="industry" value={s.industry ?? ''} placeholder="Semiconductor…" onCommit={(v) => set({ industry: v || undefined })} />
          <IndexSelect id="screener-index" className="w-56" labelClassName="text-xs font-medium text-muted-foreground" value={s.index} onChange={(v) => set({ index: v })} />
          {(conds.length > 0 || s.country || s.industry || s.index) && (
            <Button size="sm" variant="ghost" className="h-9" onClick={() => navigate({ search: {}, replace: true })}>{t('Clear all', 'Alle entfernen')}</Button>
          )}
        </div>
      </Card>

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3" aria-live="polite">
        <p className="text-sm text-muted-foreground">
          {res.isPending ? t('Screening…', 'Wird gefiltert …') : res.isError ? t('The screener could not run these conditions.', 'Der Screener konnte diese Bedingungen nicht ausführen.') : t(`${res.data?.total.toLocaleString(numLocale())} companies`, `${res.data?.total.toLocaleString(numLocale())} Unternehmen`)}
        </p>
        <Button size="sm" variant="outline" onClick={exportCsv} disabled={!res.data?.items.length}><Download aria-hidden="true" /> CSV</Button>
      </div>

      <Card className="mt-2 gap-0 overflow-hidden p-0 shadow-none">
        {res.isPending ? (
          // as tall as a page of results, so the footer does not jump when they arrive
          <div className="space-y-2 p-4" role="status" aria-label={t('Loading results…', 'Ergebnisse werden geladen …')}>{Array.from({ length: 12 }, (_, i) => `sk-${i}`).map((k) => <Skeleton key={k} className="h-11" />)}</div>
        ) : !res.data || res.data.items.length === 0 ? (
          <EmptyState icon={<SlidersHorizontal className="size-5" aria-hidden="true" />} title={t('No company matches', 'Kein Unternehmen erfüllt die Bedingungen')} body={t('Loosen a condition or remove one.', 'Lockern oder entfernen Sie eine Bedingung.')} />
        ) : (
          <ScrollRegion label={t('Screener results, scrolls sideways', 'Screener-Ergebnisse, seitlich scrollbar')}>
            <table className="w-full min-w-[900px] text-sm">
              <caption className="sr-only">{t('Screener results, sorted by', 'Screener-Ergebnisse, sortiert nach')} {byCode[sort]?.label ?? sort} {order === 'desc' ? t('descending', 'absteigend') : t('ascending', 'aufsteigend')}</caption>
              <thead className="bg-muted">
                <tr>
                  <th scope="col" className={cn(HEAD, 'sticky left-0 z-10 w-[24%] min-w-[220px] bg-muted px-4 text-left sm:min-w-[260px]')}>{t('Company', 'Unternehmen')}</th>
                  <th scope="col" className={cn(HEAD, 'px-3 text-left')}>FY</th>
                  {res.data.columns.map((m) => (
                    <th key={m.code} scope="col" aria-sort={sort === m.code ? (order === 'desc' ? 'descending' : 'ascending') : 'none'} className={cn(HEAD, 'px-3 text-right')}>
                      <button type="button" onClick={() => setSort(m.code)} title={m.description ?? undefined}
                        className={cn('ml-auto inline-flex max-w-[14ch] items-end gap-1 rounded-sm text-right text-balance hover:text-foreground', sort === m.code && 'text-foreground')}>
                        <span className="line-clamp-3">{m.label}</span>
                        {sort === m.code && (order === 'desc' ? <ArrowDown className="mb-0.5 size-3 shrink-0" aria-hidden="true" /> : <ArrowUp className="mb-0.5 size-3 shrink-0" aria-hidden="true" />)}
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody className="divide-y">
                {res.data.items.map((r) => (
                  <tr key={r.company_id} className="hover:bg-muted/50">
                    <th scope="row" className="sticky left-0 z-10 bg-card px-4 py-2.5 text-left font-medium">
                      <span className="flex items-center gap-2.5"><CompanyLogoById id={r.company_id} name={r.name} size="xs" /><span className="min-w-0">
                      <Link to="/companies/$slug" params={{ slug: r.slug }} preload="intent" className="line-clamp-2 hover:text-link">{r.name}</Link>
                      <MetaLine parts={[r.country_code, r.industry]} />
                      </span></span>
                    </th>
                    <td className="px-3 py-2.5 font-mono text-xs text-muted-foreground">{r.fiscal_year}</td>
                    {res.data.columns.map((m) => <td key={m.code} className="px-3 py-2.5 text-right font-mono tabular-nums whitespace-nowrap">{fmtMetric(r.values[m.code], m, r.currency)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </ScrollRegion>
        )}
      </Card>
      {res.data && res.data.total > 50 && (
        <nav className="mt-4 flex items-center justify-between text-sm" aria-label={t('Pages', 'Seiten')}>
          <Button size="sm" variant="outline" disabled={page <= 1} onClick={() => navigate({ search: (p) => ({ ...p, page: page - 1 }), replace: true })}>{t('Previous', 'Zurück')}</Button>
          <span className="text-muted-foreground">{t(`Page ${page} of ${Math.ceil(Math.min(res.data.total, 5000) / 50)}`, `Seite ${page} von ${Math.ceil(Math.min(res.data.total, 5000) / 50)}`)}</span>
          <Button size="sm" variant="outline" disabled={page * 50 >= Math.min(res.data.total, 5000)} onClick={() => navigate({ search: (p) => ({ ...p, page: page + 1 }), replace: true })}>{t('Next', 'Weiter')}</Button>
        </nav>
      )}
      <p className="mt-4 text-xs text-muted-foreground">{res.data?.notes.join(' ')} {t('Ratios are shown as percentages where the unit is percent (0.15 = 15%).', 'Kennzahlen mit der Einheit Prozent werden als Prozentwerte gezeigt (0,15 = 15 %).')}</p>
    </Page>
  )
}

function ConditionRow({ index, cond, metrics, onChange, onRemove }: { index: number; cond: Condition; metrics: Metric[]; onChange: (c: Condition) => void; onRemove: () => void }) {
  const t = useT()
  const id = useId()
  const [val, setVal] = useState(String(cond.value))
  const popular = POPULAR.map((c) => metrics.find((m) => m.code === c)).filter(Boolean) as Metric[]
  const groups: [string, Metric[]][] = [[t('Scores', 'Scores'), metrics.filter((m) => m.kind === 'score')], [t('Ratios', 'Kennzahlen'), metrics.filter((m) => m.kind === 'ratio')],
    [t('Line items', 'Posten'), metrics.filter((m) => m.kind === 'line_item' && !m.code.startsWith('x_'))], [t('Issuer-specific items', 'Emittentenspezifische Posten'), metrics.filter((m) => m.code.startsWith('x_'))]]
  const m = metrics.find((x) => x.code === cond.code)
  return (
    <li className="flex flex-wrap items-end gap-2">
      <fieldset className="contents">
        <legend className="sr-only">{t('Condition', 'Bedingung')} {index + 1}</legend>
        <div className="min-w-56 flex-1">
          <Label htmlFor={`${id}-m`} className="text-xs font-medium text-muted-foreground">{t('Metric', 'Kennzahl')}</Label>
          <select id={`${id}-m`} value={cond.code} onChange={(e) => onChange({ ...cond, code: e.target.value })}
            className="mt-1 h-9 w-full rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground">
            {!m && <option value={cond.code}>{cond.code}</option>}
            <optgroup label={t('Popular', 'Häufig genutzt')}>{popular.map((x) => <option key={`p-${x.code}`} value={x.code}>{x.label}</option>)}</optgroup>
            {groups.map(([g, ms]) => ms.length > 0 && <optgroup key={g} label={g}>{ms.map((x) => <option key={x.code} value={x.code}>{x.label}</option>)}</optgroup>)}
          </select>
        </div>
        <div>
          <Label htmlFor={`${id}-o`} className="text-xs font-medium text-muted-foreground">{t('Operator', 'Operator')}</Label>
          <select id={`${id}-o`} value={cond.op} onChange={(e) => onChange({ ...cond, op: e.target.value as Op })} className="mt-1 h-9 rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground">
            {OPS.map((o) => <option key={o.v} value={o.v}>{o.label}</option>)}
          </select>
        </div>
        <div className="w-36">
          <Label htmlFor={`${id}-v`} className="text-xs font-medium text-muted-foreground">
            {t('Value', 'Wert')}{m?.unit === 'percent' ? t(' (0.1 = 10%)', ' (0,1 = 10 %)') : m?.unit === 'currency' ? t(' (full units)', ' (volle Einheiten)') : ''}
          </Label>
          <Input id={`${id}-v`} name={`value-${index + 1}`} autoComplete="off" inputMode="decimal" value={val} onChange={(e) => setVal(e.target.value)}
            onBlur={() => { const n = Number(val.replace(',', '.')); if (!Number.isNaN(n)) onChange({ ...cond, value: n }) }}
            onKeyDown={(e) => { if (e.key === 'Enter') (e.target as HTMLInputElement).blur() }} className="mt-1 h-9" />
        </div>
        <Button size="icon" variant="ghost" onClick={onRemove} aria-label={t(`Remove condition ${index + 1}`, `Bedingung ${index + 1} entfernen`)}><Trash2 aria-hidden="true" /></Button>
      </fieldset>
    </li>
  )
}

function TextFilter({ label, name, code = false, value, placeholder, onCommit }: { label: string; name: string; code?: boolean; value: string; placeholder: string; onCommit: (v: string) => void }) {
  const id = useId()
  const [v, setV] = useState(value)
  return (
    <div className="w-48">
      <Label htmlFor={id} className="text-xs font-medium text-muted-foreground">{label}</Label>
      <Input id={id} name={name} autoComplete="off" spellCheck={code ? false : undefined} translate={code ? 'no' : undefined} value={v} placeholder={placeholder} onChange={(e) => setV(e.target.value)} onBlur={() => v !== value && onCommit(v.trim())}
        onKeyDown={(e) => { if (e.key === 'Enter') onCommit(v.trim()) }} className="mt-1 h-9" />
    </div>
  )
}
