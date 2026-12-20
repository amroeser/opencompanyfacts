/* Sanctions and export-control screening (overview, next to the red flags).
 * Backend: app/routers/sanctions.py. Identifier matches are hits; name matches are unchecked hints. */
import { useQuery } from '@tanstack/react-query'
import { AlertTriangle, ChevronDown, ExternalLink, ShieldCheck } from 'lucide-react'

import { Skeleton } from '#/components/ui/skeleton'
import { useT } from '#/lib/i18n'
import { type SanctionsMatch, sq } from '#/lib/sanctions-api'
import { cn } from '#/lib/utils'
import { OverviewCard } from './company-overview'
import { EmptyState } from './data'

function MatchItem({ m }: { m: SanctionsMatch }) {
  const t = useT()
  const hit = m.match_kind === 'identifier'
  return (
    <li>
      <details className="group">
        <summary className="flex min-h-11 cursor-pointer list-none items-start gap-2 px-4 py-2.5 [&::-webkit-details-marker]:hidden">
          <span className={cn('inline-flex h-5 shrink-0 items-center rounded-sm px-1.5 text-xs font-medium',
            hit ? 'bg-danger-soft text-danger' : 'bg-muted text-muted-foreground')}>
            {hit ? t('Hit', 'Treffer') : t('Hint, unchecked', 'Hinweis, ungeprüft')}
          </span>
          <span className="min-w-0 flex-1 text-sm">
            <span className="text-muted-foreground">{m.subject_label}:</span> {m.subject_name}
            <span className="ml-1.5 text-muted-foreground">→ {m.entry.name}</span>
            <span className="ml-1.5 font-mono text-xs text-muted-foreground">{m.entry.authority}{hit ? '' : ` · ${m.score.toFixed(2)}`}</span>
          </span>
          <ChevronDown className="mt-0.5 size-4 shrink-0 transition-transform group-open:rotate-180 motion-reduce:transition-none" aria-hidden="true" />
        </summary>
        <div className="space-y-2 px-4 pb-3 text-sm">
          <p>{m.entry.list_name}{m.entry.listed_on ? t(`, listed ${m.entry.listed_on}`, `, gelistet ${m.entry.listed_on}`) : ''}</p>
          {m.entry.programs.length > 0 && <p className="font-mono text-xs text-muted-foreground">{m.entry.programs.join(', ')}</p>}
          <ul className="list-disc pl-5 text-xs text-muted-foreground">
            {m.reasons.map((r) => <li key={r}>{r}</li>)}
          </ul>
          {m.entry.source_url && (
            <a href={m.entry.source_url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 text-xs text-link hover:underline">
              {t('Official list entry', 'Eintrag in der amtlichen Liste')} <ExternalLink className="size-3" aria-hidden="true" />
            </a>
          )}
        </div>
      </details>
    </li>
  )
}

export function SanctionsCard({ slug }: { slug: string }) {
  const t = useT()
  const q = useQuery(sq.screening(slug))
  const title = t('Sanctions screening', 'Sanktionsabgleich')
  const disclaimer = t('Automatic screening, not legal advice. Only an exact identifier counts as a hit; name matches are unchecked hints.',
    'Automatischer Abgleich, keine Rechtsberatung. Nur eine exakte Kennung gilt als Treffer; Namensübereinstimmungen sind ungeprüfte Hinweise.')
  if (q.isPending) {
    return (
      <OverviewCard id="h-sanctions" title={title}>
        <p className="border-b px-4 py-2 text-xs text-muted-foreground">{disclaimer}</p>
        <div role="status" aria-label={t('Loading sanctions screening', 'Sanktionsabgleich wird geladen')} className="h-[96px] p-4"><Skeleton className="h-full w-full" /></div>
      </OverviewCard>
    )
  }
  if (q.isError || q.data.lists.length === 0) return null
  const d = q.data
  return (
    <OverviewCard id="h-sanctions" title={title} meta={d.hits.length ? String(d.hits.length) : undefined}>
      <p className="border-b px-4 py-2 text-xs text-muted-foreground">{disclaimer}</p>
      {d.hits.length === 0 && d.hints.length === 0 ? (
        <EmptyState icon={<ShieldCheck className="size-5" aria-hidden="true" />} size="compact"
          title={t('No match on the lists we read', 'Kein Treffer auf den gelesenen Listen')}
          body={t(`Checked against ${d.lists.map((l) => l.authority).filter((a, i, all) => all.indexOf(a) === i).join(', ')}: company, subsidiaries, holders, supply-chain partners, board and management.`,
            `Abgeglichen mit ${d.lists.map((l) => l.authority).filter((a, i, all) => all.indexOf(a) === i).join(', ')}: Unternehmen, Tochtergesellschaften, Anteilseigner, Lieferkettenpartner, Vorstand und Aufsichtsrat.`)} />
      ) : (
        <>
          {d.hits.length > 0 && (
            <p className="flex items-center gap-2 border-b bg-danger-soft px-4 py-2 text-sm text-danger">
              <AlertTriangle className="size-4 shrink-0" aria-hidden="true" />
              {t('An exact identifier is on an official list. Check the list entry and the programme.', 'Eine exakte Kennung steht auf einer amtlichen Liste. Eintrag und Programm prüfen.')}
            </p>
          )}
          <ul className="divide-y">
            {[...d.hits, ...d.hints].map((m) => <MatchItem key={`${m.match_kind}-${m.subject_kind}-${m.subject_name}-${m.entry.id}`} m={m} />)}
          </ul>
        </>
      )}
      <details className="border-t px-4 py-2 text-xs text-muted-foreground">
        <summary className="cursor-pointer">{t('Method', 'Methode')}</summary>
        <p className="mt-1">{d.method}</p>
        <p className="mt-1">{d.note}</p>
      </details>
    </OverviewCard>
  )
}
