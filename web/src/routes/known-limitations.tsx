import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { TriangleAlert } from 'lucide-react'

import { Badge } from '#/components/ui/badge'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, PageHeader } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { tr, type T, useT } from '#/lib/i18n'
import { type KnownLimitation, qm } from '#/lib/methods-api'

export const Route = createFileRoute('/known-limitations')({
  head: () => ({ meta: [{ title: tr('Known limitations · Open Company Facts', 'Bekannte Grenzen · Open Company Facts') }] }),
  component: LimitationsPage,
})

const STATUS = (t: T): Record<string, string> => ({
  documented: t('documented', 'dokumentiert'), 'by-design': t('by design', 'bewusst so'), open: t('open', 'offen'),
})

/** "kind:ratio" -> "all ratios"; "code:roe" -> a link to the metric's method page. */
function Affects({ sel }: { sel: string }) {
  const t = useT()
  const [k, v] = sel.includes(':') ? sel.split(':', 2) : [sel, '']
  if (k === '*') return <Badge variant="outline">{t('all data', 'alle Daten')}</Badge>
  if (k === 'ai') return <Badge variant="outline">{t('AI texts', 'KI-Texte')}</Badge>
  if (k === 'code') return <Link to="/methods/$code" params={{ code: v }} className="font-mono text-xs text-link hover:underline">{v}</Link>
  const what = k === 'kind' ? t('kind', 'Art') : k === 'cat' ? t('category', 'Kategorie') : t('unit', 'Einheit')
  return <Badge variant="outline">{what}: {v.replace(/_/g, ' ')}</Badge>
}

function LimitationsPage() {
  const t = useT()
  const q = useQuery(qm.limitations())
  const status = STATUS(t)
  return (
    <Page>
      <PageHeader
        title={t('Known limitations', 'Bekannte Grenzen')}
        lede={t('What the data and methods cannot do, why, how to notice it in the data, and how it is handled. Limitations of a single metric are on its method page.',
          'Was Daten und Methoden nicht leisten, warum, woran man es in den Daten erkennt und wie damit umgegangen wird. Grenzen einer einzelnen Kennzahl stehen auf ihrer Methodikseite.')}
        actions={<>
          <Link to="/methods" className="text-sm text-link hover:underline">{t('Methods', 'Methodik')}</Link>
          <Link to="/corrections" className="text-sm text-link hover:underline">{t('Correction log', 'Korrekturlog')}</Link>
        </>}
      />
      {q.isPending ? <Skeleton className="mt-8 h-96 w-full" role="status" aria-label={t('Loading', 'Wird geladen')} />
        : q.isError || !q.data ? (
          <Card className="mt-8 p-0 shadow-none"><EmptyState icon={<TriangleAlert className="size-5" aria-hidden="true" />} title={t('Not available', 'Nicht verfügbar')} body={t('The API did not answer. Try again later.', 'Die API hat nicht geantwortet. Später erneut versuchen.')} /></Card>
        ) : (
          <ol className="mt-8 max-w-[80ch] space-y-8">
            {q.data.items.map((l: KnownLimitation) => (
              <li key={l.id} id={l.id} className="scroll-mt-24 border-t pt-5">
                <h2 className="text-base font-semibold tracking-tight">{l.title}</h2>
                <p className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                  <span>{status[l.status] ?? l.status}</span>{l.since && <span>· {t('since', 'seit')} {l.since}</span>}
                  <span>·</span>{l.affects.map((s) => <Affects key={s} sel={s} />)}
                </p>
                <dl className="mt-3 space-y-2 text-sm">
                  <div><dt className="caps text-xs text-muted-foreground">{t('Why', 'Warum')}</dt><dd className="mt-0.5">{l.cause}</dd></div>
                  {l.signature && <div><dt className="caps text-xs text-muted-foreground">{t('How to notice it', 'Woran man es erkennt')}</dt><dd className="mt-0.5">{l.signature}</dd></div>}
                  {l.handling && <div><dt className="caps text-xs text-muted-foreground">{t('How it is handled', 'Wie damit umgegangen wird')}</dt><dd className="mt-0.5">{l.handling}</dd></div>}
                </dl>
              </li>
            ))}
          </ol>
        )}
    </Page>
  )
}
