/* Red flags (overview) and management & board (ownership tab).
 * Backend: app/routers/governance.py. Red flags are signals for further reading, not accusations. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { ArrowRight, ChevronDown, ExternalLink, ShieldCheck, Users } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { type T, useT } from '#/lib/i18n'
import { cn } from '#/lib/utils'
import { type Person, type RedFlag, type Severity, gq } from '#/lib/governance-api'
import { EmptyState } from './data'
import { OverviewCard } from './company-overview'
import { SectionTitle } from './company-sections'

const SEVERITY = (t: T): Record<Severity, { label: string; cls: string }> => ({
  high: { label: t('High', 'Hoch'), cls: 'bg-danger-soft text-danger' },
  medium: { label: t('Medium', 'Mittel'), cls: 'bg-warning-soft text-warning' },
  low: { label: t('Low', 'Gering'), cls: 'bg-muted text-muted-foreground' },
})

export function SeverityBadge({ severity }: { severity: Severity }) {
  const t = useT()
  const s = SEVERITY(t)[severity]
  return <span className={cn('inline-flex h-5 shrink-0 items-center rounded-sm px-1.5 text-xs font-medium', s.cls)}>{s.label}</span>
}

function EvidenceLink({ flag }: { flag: RedFlag }) {
  const t = useT()
  const e = flag.evidence
  const latest = e.latest as { filing_id?: string } | undefined
  const filingId = e.filing_id ?? latest?.filing_id
  const accession = typeof e.accession === 'string' ? e.accession : null
  return (
    <div className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
      {filingId && (
        <Link to="/filings/$id" params={{ id: filingId }} search={e.offset ? { at: e.offset } : {}} className="text-link hover:underline">
          {e.offset ? t('Open the filing at the passage', 'Dokument an der Stelle öffnen') : t('Open the filing', 'Dokument öffnen')}
        </Link>
      )}
      {accession && (
        <a href={`https://www.sec.gov/Archives/edgar/data/${accession.split('-')[0].replace(/^0+/, '')}/${accession.replaceAll('-', '')}/`}
          target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-link hover:underline">
          {t('SEC filing', 'SEC-Einreichung')} {accession} <ExternalLink className="size-3" aria-hidden="true" />
        </a>
      )}
    </div>
  )
}

/** Overview card: every red flag with severity, rule and source. */
export function RedFlagsCard({ slug }: { slug: string }) {
  const t = useT()
  const q = useQuery(gq.redFlags(slug))
  if (q.isPending) {
    // the card's frame, its intro line and the body at the height of the "nothing found" state
    return (
      <OverviewCard id="h-red-flags" title={t('Red flags', 'Warnsignale')}>
        <p className="border-b px-4 py-2 text-xs text-muted-foreground">{t('Signals for further reading, not accusations. Each one names its rule and its source.', 'Anlässe zum Nachlesen, keine Vorwürfe. Jedes Signal nennt seine Regel und seine Quelle.')}</p>
        <div role="status" aria-label={t('Loading red flags', 'Warnsignale werden geladen')} className="h-[132px] p-4"><Skeleton className="h-full w-full" /></div>
      </OverviewCard>
    )
  }
  if (q.isError) return null
  const d = q.data
  return (
    <OverviewCard id="h-red-flags" title={t('Red flags', 'Warnsignale')} meta={d.count ? String(d.count) : undefined}
      action={<Link to="/screener/red-flags" className="inline-flex items-center gap-1 text-sm text-link hover:underline">{t('Screen all companies', 'Alle Unternehmen prüfen')} <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
      <p className="border-b px-4 py-2 text-xs text-muted-foreground">{t('Signals for further reading, not accusations. Each one names its rule and its source.', 'Anlässe zum Nachlesen, keine Vorwürfe. Jedes Signal nennt seine Regel und seine Quelle.')}</p>
      {d.flags.length === 0 ? (
        <EmptyState icon={<ShieldCheck className="size-5" aria-hidden="true" />} size="compact" title={t('No red flags from our checks', 'Keine Warnsignale aus unseren Prüfungen')}
          body={t('Scores, SEC filings, auditor and going-concern wording, deadlines and consistency checks raised nothing for this company.', 'Scores, SEC-Einreichungen, Formulierungen von Abschlussprüfer und zur Unternehmensfortführung, Fristen und Konsistenzprüfungen ergaben für dieses Unternehmen nichts.')} />
      ) : (
        <ul className="divide-y">
          {d.flags.map((f) => (
            <li key={`${f.flag}-${f.fiscal_year ?? 0}`}>
              <details className="group">
                <summary className="flex min-h-11 cursor-pointer list-none items-start gap-2 px-4 py-2.5 [&::-webkit-details-marker]:hidden">
                  <SeverityBadge severity={f.severity} />
                  <span className="min-w-0 flex-1 text-sm">
                    {f.title}
                    {f.fiscal_year && <span className="ml-1.5 font-mono text-xs text-muted-foreground">FY{f.fiscal_year}</span>}
                  </span>
                  <ChevronDown className="mt-0.5 size-4 shrink-0 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
                </summary>
                <div className="space-y-2 px-4 pb-3 text-sm">
                  <p>{f.explanation}</p>
                  <p className="font-mono text-xs text-muted-foreground"><span className="font-sans font-medium">{t('Rule:', 'Regel:')}</span> {f.rule}</p>
                  {f.evidence.quote && <blockquote className="border-l-2 pl-3 text-xs text-muted-foreground">{f.evidence.quote}</blockquote>}
                  <EvidenceLink flag={f} />
                </div>
              </details>
            </li>
          ))}
        </ul>
      )}
    </OverviewCard>
  )
}

function PersonSources({ p }: { p: Person }) {
  const t = useT()
  return (
    <span className="flex flex-wrap gap-1.5">
      {p.sources.map((s, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: a person's sources have no id and never reorder
        <span key={i} className="text-xs">
          {s.kind === 'wikidata' && s.url ? (
            <a href={s.url} target="_blank" rel="noreferrer noopener" className="text-link hover:underline">Wikidata</a>
          ) : s.kind === 'annual_report' && s.filing_id ? (
            <Link to="/filings/$id" params={{ id: s.filing_id }} search={s.offset ? { at: s.offset } : {}} className="text-link hover:underline">
              {t('Annual report', 'Geschäftsbericht')}{s.page ? t(`, p. ${s.page}`, `, S. ${s.page}`) : ''}
            </Link>
          ) : (
            <span className="text-muted-foreground">{s.label}</span>
          )}
        </span>
      ))}
    </span>
  )
}

/** Ownership tab: management board, supervisory board / board of directors, officers. */
export function PeopleSection({ slug, name }: { slug: string; name: string }) {
  const t = useT()
  const [former, setFormer] = useState(false)
  const q = useQuery(gq.people(slug, former))
  return (
    <section aria-labelledby="h-people" className="space-y-3">
      <SectionTitle id="h-people" action={
        <label className="inline-flex min-h-6 items-center gap-2 text-sm">
          <input type="checkbox" checked={former} onChange={(e) => setFormer(e.target.checked)} className="size-4 accent-[var(--of-accent)]" />
          {t('Include former members', 'Ehemalige Mitglieder einbeziehen')}
        </label>
      }>{t('Management & board', 'Vorstand & Aufsichtsrat')}</SectionTitle>
      {q.isPending ? (
        <div role="status" aria-label={t('Loading people', 'Personen werden geladen')} className="space-y-2"><Skeleton className="h-10" /><Skeleton className="h-10" /></div>
      ) : q.isError || q.data.count === 0 ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<Users className="size-5" aria-hidden="true" />} title={t('No people recorded for this company yet', 'Für dieses Unternehmen sind noch keine Personen erfasst')}
            body={t('Names come from SEC Forms 3/4/5, the annual report and Wikidata. None of these sources named officers or board members here so far.', 'Die Namen stammen aus den SEC-Formularen 3/4/5, dem Geschäftsbericht und Wikidata. Bisher nennt keine dieser Quellen hier Führungskräfte oder Organmitglieder.')} />
        </Card>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-2">
            {q.data.groups.map((g) => (
              <Card key={g.body} className="gap-0 p-0 shadow-none">
                <h3 className="border-b px-4 py-2.5 text-sm font-semibold">{g.label} <span className="font-mono text-xs font-normal text-muted-foreground">{g.people.length}</span></h3>
                <ul className="max-h-96 divide-y overflow-y-auto">
                  {g.people.map((p) => (
                    <li key={`${p.name}-${p.role}`} className="space-y-0.5 px-4 py-2">
                      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                        <span className="font-medium">{p.name}{p.former && <span className="ml-2 rounded-sm bg-muted px-1.5 text-xs font-normal text-muted-foreground">{t('former', 'ehemalig')}</span>}</span>
                        {(p.from || p.to) && (
                          <span className="font-mono text-xs text-muted-foreground">
                            {p.from && p.to ? `${p.from.slice(0, 7)} – ${p.to.slice(0, 7)}` : p.from ? t(`since ${p.from.slice(0, 7)}`, `seit ${p.from.slice(0, 7)}`) : t(`until ${p.to?.slice(0, 7)}`, `bis ${p.to?.slice(0, 7)}`)}
                          </span>
                        )}
                      </div>
                      <p className="text-sm text-muted-foreground">{p.role}</p>
                      <PersonSources p={p} />
                    </li>
                  ))}
                </ul>
              </Card>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">{q.data.note} {t(`People of ${name} as named in these sources.`, `Personen von ${name}, wie in diesen Quellen genannt.`)}</p>
        </>
      )}
    </section>
  )
}
