import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, FilterChip } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { type Lang, numLocale, type T, tr, useLang, useT } from '#/lib/i18n'
import { type CalendarItem, qm } from '#/lib/market-api'

type Search = { q?: string; from?: string; to?: string; country?: string; kind?: 'annual' | 'interim' | 'quarterly'; view?: 'list' | 'month'; month?: string }
const ISO = /^\d{4}-\d{2}-\d{2}$/
const KINDS = ['annual', 'interim', 'quarterly'] as const

export const Route = createFileRoute('/calendar')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    q: s.q !== undefined && s.q !== null && String(s.q).trim() ? String(s.q).trim().slice(0, 100) : undefined,
    from: typeof s.from === 'string' && ISO.test(s.from) ? s.from : undefined,
    to: typeof s.to === 'string' && ISO.test(s.to) ? s.to : undefined,
    country: typeof s.country === 'string' && /^[A-Za-z]{2}$/.test(s.country) ? s.country.toUpperCase() : undefined,
    kind: KINDS.includes(s.kind as (typeof KINDS)[number]) ? (s.kind as Search['kind']) : undefined,
    view: s.view === 'month' ? 'month' : undefined,
    month: typeof s.month === 'string' && /^\d{4}-\d{2}$/.test(s.month) ? s.month : undefined,
  }),
  head: () => ({ meta: [{ title: tr('Reporting calendar · Open Company Facts', 'Berichtskalender · Open Company Facts') }] }),
  component: CalendarPage,
})

const KIND_LABEL = (t: T): Record<string, string> => ({ annual: t('Annual report', 'Geschäftsbericht'), interim: t('Interim report', 'Halbjahresbericht'), quarterly: t('Quarterly report', 'Quartalsbericht') })

const LIST_LIMIT = 500
const MONTH_LIMIT = 3000
/** The list shows this many weeks at first, then grows by the same step: 500 reports in one go made a 20,000px page. */
const WEEKS_STEP = 2
const regionNames = { en: new Intl.DisplayNames('en', { type: 'region' }), de: new Intl.DisplayNames('de', { type: 'region' }) }
const countryName = (c: string, lang: Lang) => { try { return regionNames[lang].of(c) ?? c } catch { return c } }
const DAY = 86_400_000
/** Monday of the ISO week a date falls in, as YYYY-MM-DD. */
const weekStart = (iso: string) => { const d = new Date(`${iso}T00:00:00Z`); return new Date(d.getTime() - ((d.getUTCDay() + 6) % 7) * DAY).toISOString().slice(0, 10) }
// "Sat 5 Dec" (German "Sa 5. Dez."): built from parts, so no locale adds a comma
const dayLabel = (iso: string, lang: Lang) => {
  const d = new Date(`${iso}T00:00:00Z`)
  const part = (o: Intl.DateTimeFormatOptions) => d.toLocaleDateString(lang, { ...o, timeZone: 'UTC' })
  return lang === 'de'
    ? `${part({ weekday: 'short' })} ${d.getUTCDate()}. ${part({ month: 'short' })}`
    : `${part({ weekday: 'short' })} ${d.getUTCDate()} ${part({ month: 'short' })}`
}
const weekLabel = (monday: string, lang: Lang) => {
  const sunday = new Date(new Date(`${monday}T00:00:00Z`).getTime() + 6 * DAY).toISOString().slice(0, 10)
  return `${dayLabel(monday, lang)} – ${dayLabel(sunday, lang)}`
}
/** How the date was estimated, in words: "usually reports about 35 days after period end (last 6 reports)". */
function basisText(i: CalendarItem, t: T) {
  if (i.method !== 'cadence-median' || i.basis.median_lag_days === null || i.basis.median_lag_days === undefined) return t('Estimated from the legal deadline only', 'Nur aus der gesetzlichen Frist geschätzt')
  const n = i.basis.n ?? 0
  return t(`Usually reports about ${i.basis.median_lag_days} days after period end${n ? ` (last ${n} report${n === 1 ? '' : 's'})` : ''}`,
    `Berichtet meist etwa ${i.basis.median_lag_days} Tage nach Periodenende${n ? ` (${n === 1 ? 'letzter Bericht' : `letzte ${n} Berichte`})` : ''}`)
}
const monthEnd = (month: string) => { const [y, m] = month.split('-').map(Number); return `${month}-${String(new Date(Date.UTC(y, m, 0)).getUTCDate()).padStart(2, '0')}` }

/** Estimated reporting dates: past filing rhythm per company, capped at the legal deadline. Estimates, not announcements. */
function CalendarPage() {
  const t = useT()
  const [lang] = useLang()
  const kindLabel = KIND_LABEL(t)
  const s = Route.useSearch()
  const navigate = Route.useNavigate()
  // today's month is only known in the browser: resolving it during render would differ between server and client
  const [thisMonth, setThisMonth] = useState<string | null>(null)
  useEffect(() => setThisMonth(new Date().toISOString().slice(0, 7)), [])
  // the month grid loads the month it shows; a company search or a date range loads that instead
  const monthGrid = s.view === 'month' && !s.q && !s.from && !s.to
  const month = monthGrid ? s.month ?? thisMonth ?? undefined : undefined
  const limit = s.view === 'month' ? MONTH_LIMIT : LIST_LIMIT
  const cal = useQuery({
    ...qm.calendar({ q: s.q, from: month ? `${month}-01` : s.from, to: month ? monthEnd(month) : s.to, country: s.country, kind: s.kind }, limit),
    enabled: !monthGrid || !!month,
  })
  const [weeksShown, setWeeksShown] = useState(WEEKS_STEP)
  // a new query starts again with the first weeks
  // biome-ignore lint/correctness/useExhaustiveDependencies: reset on filter change only
  useEffect(() => setWeeksShown(WEEKS_STEP), [s.q, s.from, s.to, s.country, s.kind])
  const countries = useQuery(qm.calendarCountries())
  const codes = [...new Set([...Object.keys(countries.data ?? {}), ...(s.country ? [s.country] : [])])].sort((a, b) => countryName(a, lang).localeCompare(countryName(b, lang)))
  const byDay = new Map<string, CalendarItem[]>()
  for (const i of cal.data ?? []) byDay.set(i.expected_date, [...(byDay.get(i.expected_date) ?? []), i])
  const byWeek = new Map<string, [string, CalendarItem[]][]>()
  for (const [day, items] of byDay) { const w = weekStart(day); byWeek.set(w, [...(byWeek.get(w) ?? []), [day, items]]) }
  const weeks = [...byWeek.entries()]
  const hiddenWeeks = weeks.length - weeksShown
  const truncated = (cal.data?.length ?? 0) >= limit
  const set = (p: Partial<Search>) => navigate({ search: (prev) => ({ ...prev, ...p }), replace: true, resetScroll: false })

  return (
    <Page>
      <p className="caps">{t('Estimates', 'Schätzungen')}</p>
      <h1 className="mt-2 font-display text-headline font-semibold text-balance">{t('Reporting calendar', 'Berichtskalender')}</h1>
      <p className="mt-1 max-w-[75ch] text-sm text-muted-foreground">
        {t('When companies are likely to publish their next report: the median delay of their past reports after period end, capped at the legal deadline (EU: 4 months for annual, 3 months for half-year reports; US: 60–90 days for 10-K, 40–45 days for 10-Q). These are estimates, not company announcements.',
          'Wann Unternehmen voraussichtlich ihren nächsten Bericht veröffentlichen: der Median der Verzögerung ihrer bisherigen Berichte nach Periodenende, begrenzt durch die gesetzliche Frist (EU: 4 Monate für Jahres-, 3 Monate für Halbjahresberichte; USA: 60–90 Tage für 10-K, 40–45 Tage für 10-Q). Das sind Schätzungen, keine Ankündigungen der Unternehmen.')}
      </p>

      {/* date fields at a fixed width: their intrinsic width follows the font's digits and would re-wrap this row on the font swap */}
      <div className="mt-6 flex flex-wrap items-end gap-4">
        <CompanyInput value={s.q ?? ''} onSearch={(q) => set({ q: q || undefined, month: undefined })} />
        <div className="space-y-1"><Label htmlFor="cal-from">{t('From', 'Von')}</Label><Input id="cal-from" name="from" type="date" value={s.from ?? ''} className="w-[11.5rem]" onChange={(e) => set({ from: e.target.value || undefined })} /></div>
        <div className="space-y-1"><Label htmlFor="cal-to">{t('To', 'Bis')}</Label><Input id="cal-to" name="to" type="date" value={s.to ?? ''} className="w-[11.5rem]" onChange={(e) => set({ to: e.target.value || undefined })} /></div>
        <div className="space-y-1"><Label htmlFor="cal-cc">{t('Country', 'Land')}</Label>
          <select id="cal-cc" name="country" className="h-9 w-48 rounded-md border border-input bg-background px-2 text-base md:text-sm text-foreground" value={s.country ?? ''} onChange={(e) => set({ country: e.target.value || undefined })}>
            <option value="">{t('All countries', 'Alle Länder')}</option>
            {codes.map((c) => <option key={c} value={c}>{countryName(c, lang)}{countries.data?.[c] ? ` (${countries.data[c]})` : ''}</option>)}
          </select>
        </div>
        <div className="inline-flex rounded-md border bg-muted p-0.5" role="group" aria-label={t('View', 'Ansicht')}>
          {(['list', 'month'] as const).map((v) => (
            <button key={v} type="button" aria-pressed={(s.view ?? 'list') === v}
              className={`inline-flex h-8 items-center rounded-sm px-3 text-sm transition-colors ${(s.view ?? 'list') === v ? 'bg-background font-medium text-foreground shadow-sm' : 'text-muted-foreground hover:text-foreground'}`}
              onClick={() => set({ view: v === 'list' ? undefined : 'month' })}>{v === 'list' ? t('List', 'Liste') : t('Month', 'Monat')}</button>
          ))}
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label={t('Report kind', 'Berichtsart')}>
          <FilterChip label={t('All', 'Alle')} count="" pressed={!s.kind} onPressedChange={() => set({ kind: undefined })} />
          {KINDS.map((k) => <FilterChip key={k} label={kindLabel[k]} count="" pressed={s.kind === k} onPressedChange={() => set({ kind: k })} />)}
        </div>
      </div>

      {truncated && (
        <p className="mt-6 text-sm text-muted-foreground">
          {t(`Only the first ${limit.toLocaleString(numLocale())} expected reports are loaded. Search for a company or narrow the dates to see the others.`, `Nur die ersten ${limit.toLocaleString(numLocale())} erwarteten Berichte sind geladen. Suchen Sie nach einem Unternehmen oder grenzen Sie den Zeitraum ein, um die übrigen zu sehen.`)}
        </p>
      )}

      {/* one short announcement per result; the list itself is not a live region (it would read every row) */}
      <p role="status" className="sr-only">{cal.data ? t(`${cal.data.length.toLocaleString(numLocale())} expected reports`, `${cal.data.length.toLocaleString(numLocale())} erwartete Berichte`) : ''}</p>
      <div className="mt-6 space-y-8">
        {cal.isPending ? (
          // a week header and a screenful of company rows, so the footer does not start in view and fly out
          <div role="status" aria-label={t('Loading calendar…', 'Kalender wird geladen …')} className="space-y-2"><Skeleton className="h-9 w-56" />{Array.from({ length: 10 }, (_, i) => `sk-${i}`).map((k) => <Skeleton key={k} className="h-16" />)}</div>
        ) : cal.isError ? (
          <Card className="p-0 shadow-none"><EmptyState icon={<CalendarDays className="size-5" aria-hidden="true" />} title={t('The calendar could not be loaded', 'Der Kalender konnte nicht geladen werden')} body={t('Reload the page to try again.', 'Laden Sie die Seite neu, um es erneut zu versuchen.')} /></Card>
        ) : byDay.size === 0 && !(s.view === 'month' && month) ? (
          <Card className="p-0 shadow-none"><EmptyState icon={<CalendarDays className="size-5" aria-hidden="true" />} title={t('No expected reports in this range', 'Keine erwarteten Berichte in diesem Zeitraum')} body={s.q ? t('Check the spelling, or clear the dates and the country filter.', 'Prüfen Sie die Schreibweise oder entfernen Sie Datum und Länderfilter.') : t('Widen the date range or clear the country filter.', 'Erweitern Sie den Zeitraum oder entfernen Sie den Länderfilter.')} /></Card>
        ) : s.view === 'month' ? (
          <MonthView byDay={byDay} month={month ?? s.month ?? [...byDay.keys()].sort()[0].slice(0, 7)} onMonth={(m) => set({ month: m })} />
        ) : (
          <>
            {weeks.slice(0, weeksShown).map(([monday, days]) => (
              // one block per week; its header stays in view while scrolling through the week
              <section key={monday} aria-labelledby={`w-${monday}`} className="[contain-intrinsic-size:auto_640px] [content-visibility:auto]">
                <h2 id={`w-${monday}`} className="sticky top-15 z-10 -mx-1 mb-2 bg-background/95 px-1 py-2 text-sm font-semibold backdrop-blur">
                  {t('Week of', 'Woche vom')} {weekLabel(monday, lang)}
                  <span className="font-normal text-muted-foreground"> · {days.reduce((n, [, items]) => n + items.length, 0).toLocaleString(numLocale())} {t('expected', 'erwartet')}</span>
                </h2>
                <Card className="gap-0 overflow-hidden p-0 shadow-none">
                  {days.map(([day, items]) => (
                    <div key={day} className="border-b last:border-b-0">
                      <h3 className="bg-muted/50 px-4 py-1.5 text-xs font-medium text-muted-foreground">
                        <time dateTime={day}>{dayLabel(day, lang)}</time> · {items.length.toLocaleString(numLocale())} {t('expected', 'erwartet')}
                      </h3>
                      <ul className="divide-y">
                        {items.map((i) => (
                          <li key={`${i.company_id}-${i.report_kind}`} className="grid gap-1 px-4 py-2.5 sm:grid-cols-[1fr_auto] sm:items-baseline sm:gap-4">
                            <span className="min-w-0">
                              <Link to="/companies/$slug" params={{ slug: i.company_slug }} className="font-medium text-link hover:underline">{i.company_name}</Link>
                              {i.country_code && <span className="ml-2 font-mono text-xs text-subtle" title={countryName(i.country_code, lang)}>{i.country_code}</span>}
                              <span className="block text-sm text-muted-foreground">{kindLabel[i.report_kind] ?? i.report_kind} {t('for the period ended', 'für die Periode bis')} <span className="font-mono">{i.period_end}</span></span>
                            </span>
                            <span className="text-xs text-muted-foreground sm:text-right" title={i.basis.deadline_rule}>
                              {basisText(i, t)}
                              {i.legal_deadline ? <span className="block">{t('Legal deadline', 'Gesetzliche Frist')} <span className="font-mono">{i.legal_deadline}</span></span> : null}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ))}
                </Card>
              </section>
            ))}
            {hiddenWeeks > 0 && (
              <div className="flex justify-center">
                <Button variant="outline" onClick={() => setWeeksShown((n) => n + WEEKS_STEP)}>
                  {Math.min(WEEKS_STEP, hiddenWeeks) === 1
                    ? t('Show the next 1 week', 'Die nächste Woche zeigen')
                    : t(`Show the next ${Math.min(WEEKS_STEP, hiddenWeeks)} weeks`, `Die nächsten ${Math.min(WEEKS_STEP, hiddenWeeks)} Wochen zeigen`)}
                  <span className="text-muted-foreground">{t(`(${hiddenWeeks} more)`, `(${hiddenWeeks} weitere)`)}</span>
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </Page>
  )
}

/* Keeps what is typed in its own state and searches after a short pause. */
function CompanyInput({ value, onSearch }: { value: string; onSearch: (q: string) => void }) {
  const t = useT()
  const [text, setText] = useState(value)
  useEffect(() => setText((prev) => (prev.trim() === value ? prev : value)), [value])
  useEffect(() => {
    if (text.trim() === value) return
    const timer = setTimeout(() => onSearch(text.trim()), 300)
    return () => clearTimeout(timer)
  })
  return (
    <div className="space-y-1"><Label htmlFor="cal-q">{t('Company', 'Unternehmen')}</Label>
      <Input id="cal-q" name="q" type="search" className="w-56" placeholder={t('Name, ticker or ISIN…', 'Name, Ticker oder ISIN …')} autoComplete="off" spellCheck={false} value={text} onChange={(e) => setText(e.target.value)} />
    </div>
  )
}

/* Month grid: a real table (weekday columns), each day lists up to 3 companies + "n more". */
function MonthView({ byDay, month, onMonth }: { byDay: Map<string, CalendarItem[]>; month: string; onMonth: (m: string) => void }) {
  const t = useT()
  const [lang] = useLang()
  const [y, m] = month.split('-').map(Number)
  const first = new Date(Date.UTC(y, m - 1, 1))
  const days = new Date(Date.UTC(y, m, 0)).getUTCDate()
  const lead = (first.getUTCDay() + 6) % 7 // Monday first
  const cells: (number | null)[] = [...Array(lead).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)]
  while (cells.length % 7) cells.push(null)
  const weeks = Array.from({ length: cells.length / 7 }, (_, w) => cells.slice(w * 7, w * 7 + 7))
  const shift = (d: number) => { const n = new Date(Date.UTC(y, m - 1 + d, 1)); return `${n.getUTCFullYear()}-${String(n.getUTCMonth() + 1).padStart(2, '0')}` }
  const label = first.toLocaleDateString(lang, { month: 'long', year: 'numeric', timeZone: 'UTC' })
  return (
    <Card className="gap-0 overflow-x-auto p-0 shadow-none">
      <div className="flex items-center justify-between border-b px-4 py-2">
        <Button variant="ghost" size="icon" onClick={() => onMonth(shift(-1))} aria-label={t('Previous month', 'Vorheriger Monat')}><ChevronLeft aria-hidden="true" /></Button>
        <h2 className="font-semibold" aria-live="polite">{label}</h2>
        <Button variant="ghost" size="icon" onClick={() => onMonth(shift(1))} aria-label={t('Next month', 'Nächster Monat')}><ChevronRight aria-hidden="true" /></Button>
      </div>
      <table className="w-full min-w-[720px] table-fixed text-xs">
        <caption className="sr-only">{t('Expected reports in', 'Erwartete Berichte im')} {label}</caption>
        <thead><tr>{[t('Mon', 'Mo'), t('Tue', 'Di'), t('Wed', 'Mi'), t('Thu', 'Do'), t('Fri', 'Fr'), t('Sat', 'Sa'), t('Sun', 'So')].map((d) => <th key={d} scope="col" className="caps py-2 font-medium">{d}</th>)}</tr></thead>
        <tbody>
          {weeks.map((w, wi) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: fixed grid
            <tr key={wi} className="align-top">
              {w.map((d, di) => {
                const iso = d ? `${month}-${String(d).padStart(2, '0')}` : ''
                const items = d ? byDay.get(iso) ?? [] : []
                return (
                  // biome-ignore lint/suspicious/noArrayIndexKey: fixed grid
                  <td key={di} className="h-24 border p-1.5">
                    {d && <span className="font-mono text-muted-foreground">{d}</span>}
                    {items.length > 0 && (
                      <ul className="mt-1 space-y-0.5">
                        {items.slice(0, 3).map((i) => (
                          <li key={`${i.company_id}-${i.report_kind}`} className="truncate">
                            <Link to="/companies/$slug" params={{ slug: i.company_slug }} className="text-link hover:underline" title={`${i.company_name}: ${KIND_LABEL(t)[i.report_kind]}`}>{i.company_name}</Link>
                          </li>
                        ))}
                        {items.length > 3 && <li className="text-muted-foreground">+{items.length - 3} {t('more', 'weitere')}</li>}
                      </ul>
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  )
}
