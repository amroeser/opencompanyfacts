import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { BookOpen } from 'lucide-react'
import { useState } from 'react'

import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, PageHeader } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { tr, useT } from '#/lib/i18n'
import { KIND_LABEL, METHOD_KINDS, type MethodKind, qm } from '#/lib/methods-api'
import { useDebounced } from '#/lib/use-debounced'
import { cn } from '#/lib/utils'

interface Search { kind?: MethodKind; q?: string }

export const Route = createFileRoute('/methods/')({
  head: () => ({ meta: [{ title: tr('Methods · Open Company Facts', 'Methodik · Open Company Facts') }] }),
  validateSearch: (s: Record<string, unknown>): Search => ({
    kind: METHOD_KINDS.includes(s.kind as MethodKind) ? (s.kind as MethodKind) : undefined,
    q: typeof s.q === 'string' && s.q.trim() ? s.q.slice(0, 80) : undefined,
  }),
  component: MethodsPage,
})

function MethodsPage() {
  const t = useT()
  const sp = Route.useSearch()
  const navigate = useNavigate({ from: '/methods/' })
  const idx = useQuery(qm.index())
  const [q, setQ] = useState(sp.q ?? '')
  const query = useDebounced(q.trim().toLowerCase(), 150)
  const labels = KIND_LABEL(t)
  const items = (idx.data?.items ?? []).filter((i) => (!sp.kind || i.kind === sp.kind)
    && (!query || i.code.toLowerCase().includes(query) || i.label.toLowerCase().includes(query)))

  return (
    <Page>
      <PageHeader
        title={t('Methods', 'Methodik')}
        lede={t('How every figure is defined, computed and sourced, what point in time it stands for, and its known limitations. Changes to published values are in the correction log.',
          'Wie jede Zahl definiert, berechnet und belegt ist, für welchen Zeitpunkt sie steht und welche Grenzen bekannt sind. Änderungen veröffentlichter Werte stehen im Korrekturlog.')}
        actions={<>
          <Link to="/known-limitations" className="text-sm text-link hover:underline">{t('Known limitations', 'Bekannte Grenzen')}</Link>
          <Link to="/corrections" className="text-sm text-link hover:underline">{t('Correction log', 'Korrekturlog')}</Link>
        </>}
      />
      <div className="mt-8 flex flex-wrap items-center gap-3">
        <label className="sr-only" htmlFor="methods-q">{t('Find a metric', 'Kennzahl suchen')}</label>
        <Input id="methods-q" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('Find a metric (name or code)', 'Kennzahl suchen (Name oder Code)')} className="max-w-xs" />
        <fieldset className="flex flex-wrap gap-1">
          <legend className="sr-only">{t('Kind', 'Art')}</legend>
          {([undefined, ...METHOD_KINDS] as (MethodKind | undefined)[]).map((k) => (
            <button key={k ?? 'all'} type="button" aria-pressed={sp.kind === k}
              onClick={() => void navigate({ search: (s) => ({ ...s, kind: k }), replace: true })}
              className={cn('min-h-8 rounded-sm border px-2.5 text-sm focus-visible:outline-2 focus-visible:outline-ring',
                sp.kind === k ? 'border-foreground text-foreground' : 'text-muted-foreground hover:text-foreground')}>
              {k ? labels[k] : t('All', 'Alle')}{k && idx.data ? <span className="ml-1 font-mono text-xs">{idx.data.kinds[k]}</span> : null}
            </button>
          ))}
        </fieldset>
      </div>
      {idx.isPending ? (
        <Skeleton className="mt-6 h-96 w-full" role="status" aria-label={t('Loading methods', 'Methodik wird geladen')} />
      ) : idx.isError ? (
        <Card className="mt-6 p-0 shadow-none"><EmptyState icon={<BookOpen className="size-5" aria-hidden="true" />} title={t('Methods not available', 'Methodik nicht verfügbar')} body={t('The API did not answer. Try again later.', 'Die API hat nicht geantwortet. Später erneut versuchen.')} /></Card>
      ) : (
        <div className="mt-6 space-y-8">
          {METHOD_KINDS.filter((k) => items.some((i) => i.kind === k)).map((k) => (
            <section key={k} aria-labelledby={`h-${k}`}>
              <h2 id={`h-${k}`} className="text-base font-semibold tracking-tight">{labels[k]} <span className="font-mono text-xs text-muted-foreground">{items.filter((i) => i.kind === k).length}</span></h2>
              <ul className="mt-3 grid gap-x-8 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
                {items.filter((i) => i.kind === k).map((i) => (
                  <li key={`${i.kind}-${i.code}`} className="min-w-0">
                    <Link to="/methods/$code" params={{ code: i.code }} search={i.kind === 'reported' && i.also.length ? { kind: 'reported' } : {}}
                      className="group block rounded-sm py-1 focus-visible:outline-2 focus-visible:outline-ring">
                      <span className="text-link group-hover:underline">{i.label}</span>
                      <span className="ml-1.5 font-mono text-xs text-muted-foreground">{i.code}</span>
                      {i.summary && <span className="block truncate text-xs text-muted-foreground">{i.summary}</span>}
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
          {items.length === 0 && <p className="text-sm text-muted-foreground">{t('No metric matches.', 'Keine Kennzahl passt.')}</p>}
        </div>
      )}
    </Page>
  )
}
