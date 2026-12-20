/* Regulation radar list: a dated timeline of primary-source publications. Links open the source. */
import { ExternalLink, Landmark } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { useT } from '#/lib/i18n'
import { jurisdictionLabel, type RegItem } from '#/lib/regulation-api'

const fmtDate = (iso: string) => iso.slice(0, 10)

export function RegItemRow({ it }: { it: RegItem }) {
  const t = useT()
  return (
    <li className="grid grid-cols-[6.5rem_1fr] gap-4 px-4 py-3 sm:grid-cols-[7.5rem_1fr]">
      <div className="pt-0.5">
        <time dateTime={it.published_at} className="block font-mono text-sm text-muted-foreground">{fmtDate(it.published_at)}</time>
        <span className="mt-1 inline-flex rounded-sm border px-1.5 text-xs text-muted-foreground" title={jurisdictionLabel(t)[it.jurisdiction]}>
          {it.jurisdiction}
        </span>
      </div>
      <div className="min-w-0">
        <a href={it.url} target="_blank" rel="noopener noreferrer" className="group font-medium text-foreground hover:text-link">
          {it.title}
          <ExternalLink className="ml-1 inline size-3.5 align-baseline text-subtle group-hover:text-link" aria-hidden="true" />
          <span className="sr-only">{t(' (opens the source in a new tab)', ' (öffnet die Quelle in einem neuen Tab)')}</span>
        </a>
        <p className="mt-0.5 text-sm text-muted-foreground">
          {it.authority}
          {it.doc_type ? ` · ${it.doc_type}` : ''}
          {it.doc_ref ? <> · <span className="font-mono">{it.doc_ref}</span></> : null}
          {it.language && it.language !== 'en' ? <> · <span className="uppercase">{it.language}</span></> : null}
        </p>
        {it.teaser && <p className="mt-1 line-clamp-2 text-sm text-muted-foreground">{it.teaser}</p>}
        {it.topics.length > 0 && (
          <ul className="mt-2 flex flex-wrap gap-1.5" aria-label={t('Topics', 'Themen')}>
            {it.topics.map((tp) => (
              <li key={tp.key} className="rounded-full bg-brand-soft px-2 py-0.5 text-xs text-brand">{tp.name}</li>
            ))}
          </ul>
        )}
      </div>
    </li>
  )
}

export function RegList({ items, loading, error, emptyBody }: { items?: RegItem[]; loading: boolean; error: boolean; emptyBody: string }) {
  const t = useT()
  if (loading) {
    return (
      <Card className="gap-3 p-4" role="status" aria-label={t('Loading publications', 'Veröffentlichungen werden geladen')}>
        <Skeleton className="h-5 w-3/4" /><Skeleton className="h-4 w-1/2" /><Skeleton className="h-5 w-2/3" /><Skeleton className="h-4 w-1/3" />
      </Card>
    )
  }
  if (error) {
    return <Card className="p-0"><EmptyState icon={<Landmark className="size-5" aria-hidden="true" />} title={t('Publications could not be loaded', 'Veröffentlichungen konnten nicht geladen werden')} body={t('The regulation feed did not respond. Try again in a minute.', 'Der Regulierungs-Feed antwortet nicht. Bitte in einer Minute erneut versuchen.')} /></Card>
  }
  if (!items || items.length === 0) {
    return <Card className="p-0"><EmptyState icon={<Landmark className="size-5" aria-hidden="true" />} title={t('No publications match', 'Keine passenden Veröffentlichungen')} body={emptyBody} /></Card>
  }
  return (
    <Card className="gap-0 overflow-hidden p-0">
      <ol className="divide-y">{items.map((it) => <RegItemRow key={it.id} it={it} />)}</ol>
    </Card>
  )
}
