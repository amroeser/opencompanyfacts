import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowLeft, BookOpen } from 'lucide-react'

import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState, PageHeader } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { tr, useT } from '#/lib/i18n'
import { isNotFound, KIND_LABEL, METHOD_KINDS, type Method, type MethodKind, qm } from '#/lib/methods-api'

interface Search { kind?: MethodKind }

export const Route = createFileRoute('/methods/$code')({
  head: ({ params }) => ({ meta: [{ title: tr(`Method: ${params.code} · Open Company Facts`, `Methodik: ${params.code} · Open Company Facts`) }] }),
  validateSearch: (s: Record<string, unknown>): Search => ({ kind: METHOD_KINDS.includes(s.kind as MethodKind) ? (s.kind as MethodKind) : undefined }),
  component: MethodPage,
})

function MethodPage() {
  const t = useT()
  const { code } = Route.useParams()
  const { kind } = Route.useSearch()
  const m = useQuery(qm.method(code, kind))
  return (
    <Page crumbs={[{ label: t('Home', 'Start'), to: '/' }, { label: t('Methods', 'Methodik'), to: '/methods' }, { label: m.data?.label ?? code }]}>
      {m.isPending ? (
        <Skeleton className="h-96 w-full" role="status" aria-label={t('Loading method', 'Methodik wird geladen')} />
      ) : m.isError || !m.data ? (
        <Card className="p-0 shadow-none">
          <EmptyState icon={<BookOpen className="size-5" aria-hidden="true" />}
            title={isNotFound(m.error) ? t('No method note for this code', 'Keine Methodik zu diesem Code') : t('Method not available', 'Methodik nicht verfügbar')}
            body={t('All metrics with a method note are listed on the methods page.', 'Alle Kennzahlen mit Methodik stehen auf der Methodikseite.')}
            action={<Link to="/methods" className="text-sm text-link hover:underline">{t('All methods', 'Alle Methoden')}</Link>} />
        </Card>
      ) : <MethodBody m={m.data} />}
    </Page>
  )
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t py-5">
      <h2 className="caps text-xs text-muted-foreground">{title}</h2>
      <div className="mt-2 text-sm">{children}</div>
    </section>
  )
}

function MethodBody({ m }: { m: Method }) {
  const t = useT()
  const kinds = KIND_LABEL(t)
  const rng = m.matching?.plausible_range
  return (
    <article className="max-w-[80ch]">
      <Link to="/methods" className="inline-flex items-center gap-1 text-sm text-link hover:underline"><ArrowLeft className="size-4" aria-hidden="true" /> {t('All methods', 'Alle Methoden')}</Link>
      <PageHeader className="mt-4" source={kinds[m.kind]} title={m.label}
        lede={m.definition ?? undefined}
        actions={<span className="font-mono text-xs text-muted-foreground">{m.code}</span>} />
      {m.also.length > 0 && (
        <p className="mt-3 text-sm text-muted-foreground">
          {t('The same code also exists as', 'Derselbe Code existiert auch als')}{' '}
          {m.also.map((k, i) => (
            <span key={k}>{i > 0 && ', '}<Link to="/methods/$code" params={{ code: m.code }} search={{ kind: k }} className="text-link hover:underline">{kinds[k]}</Link></span>
          ))}.
        </p>
      )}
      <div className="mt-6">
        {m.formula && (
          <Block title={m.kind === 'reported' ? t('Definition (the value is taken as printed)', 'Definition (der Wert wird wie gedruckt übernommen)') : t('Formula', 'Formel')}>
            <code className="block rounded-sm bg-muted px-3 py-2 font-mono text-xs break-words whitespace-pre-wrap">{m.formula}</code>
            {m.inputs.length > 0 && (
              <p className="mt-2 text-muted-foreground">{t('Inputs:', 'Eingangswerte:')}{' '}
                {m.inputs.map((c, i) => <span key={c}>{i > 0 && ', '}<Link to="/methods/$code" params={{ code: c }} className="font-mono text-xs text-link hover:underline">{c}</Link></span>)}
              </p>
            )}
          </Block>
        )}
        <Block title={t('Sources', 'Quellen')}>
          <ul className="list-disc space-y-1 pl-5">{m.sources.map((s) => <li key={s}>{s}</li>)}</ul>
        </Block>
        {m.point_in_time && <Block title={t('Point in time', 'Zeitpunktbezug')}><p>{m.point_in_time}</p></Block>}
        <Block title={t('Known limitations', 'Bekannte Grenzen')}>
          <ul className="list-disc space-y-1.5 pl-5">{m.limitations.map((s) => <li key={s}>{s}</li>)}</ul>
          {m.known_limitations.length > 0 && (
            <>
              <p className="mt-4 text-muted-foreground">{t('Also affected by these general limitations:', 'Außerdem betroffen von diesen allgemeinen Grenzen:')}</p>
              <ul className="mt-1 space-y-1">
                {m.known_limitations.map((k) => (
                  <li key={k.id}><Link to="/known-limitations" hash={k.id} className="text-link hover:underline">{k.title}</Link></li>
                ))}
              </ul>
            </>
          )}
        </Block>
        {m.matching && (
          <Block title={t('How the value is found in reports', 'Wie der Wert in Berichten gefunden wird')}>
            {!m.matching.matched && <p className="mb-2 text-muted-foreground">{t('Not matched yet: catalogued for later use.', 'Noch nicht zugeordnet: für später katalogisiert.')}</p>}
            <dl className="grid gap-x-4 gap-y-2 sm:grid-cols-[12rem_1fr]">
              <dt className="text-muted-foreground">{t('Row labels (English)', 'Zeilenbezeichnungen (Englisch)')}</dt>
              <dd className="font-mono text-xs break-words">{m.matching.patterns_en.join('  ·  ') || '—'}</dd>
              <dt className="text-muted-foreground">{t('Row labels (German)', 'Zeilenbezeichnungen (Deutsch)')}</dt>
              <dd className="font-mono text-xs break-words">{m.matching.patterns_de.join('  ·  ') || '—'}</dd>
              {m.matching.exclude.length > 0 && <><dt className="text-muted-foreground">{t('Never when the label contains', 'Nie, wenn die Bezeichnung enthält')}</dt><dd className="font-mono text-xs break-words">{m.matching.exclude.join('  ·  ')}</dd></>}
              {m.matching.context.length > 0 && <><dt className="text-muted-foreground">{t('Only in tables about', 'Nur in Tabellen zu')}</dt><dd className="font-mono text-xs break-words">{m.matching.context.join('  ·  ')}</dd></>}
              {rng && <><dt className="text-muted-foreground">{t('Plausible range (base unit)', 'Plausibler Bereich (Basiseinheit)')}</dt><dd className="font-mono text-xs">{rng[0] ?? '−∞'} … {rng[1] ?? '∞'}</dd></>}
              {m.matching.esg_datapoint && <><dt className="text-muted-foreground">{t('ESRS datapoint', 'ESRS-Datenpunkt')}</dt><dd className="font-mono text-xs">{m.matching.esg_datapoint}</dd></>}
            </dl>
            <p className="mt-2 text-xs text-muted-foreground">{t('Patterns are case-insensitive regular expressions matched against the row label of a group-level full-year table.', 'Muster sind reguläre Ausdrücke ohne Beachtung der Groß- und Kleinschreibung, verglichen mit der Zeilenbezeichnung einer Konzern-Gesamtjahrestabelle.')}</p>
          </Block>
        )}
        <Block title={t('Version, code and API', 'Version, Code und API')}>
          <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[12rem_1fr]">
            {m.version && <><dt className="text-muted-foreground">{t('Mapping / catalog version', 'Version der Zuordnung / des Katalogs')}</dt><dd className="font-mono text-xs">{m.version}</dd></>}
            <dt className="text-muted-foreground">{t('Source code', 'Quellcode')}</dt><dd className="font-mono text-xs">{m.docs.join(', ')}</dd>
            <dt className="text-muted-foreground">API</dt><dd className="font-mono text-xs">{m.api.join(', ')}</dd>
          </dl>
          {m.kind === 'line_item' && (
            <p className="mt-3"><Link to="/corrections" search={{ line_item: m.code }} className="text-link hover:underline">{t('Corrections of this line item', 'Korrekturen dieses Postens')}</Link></p>
          )}
        </Block>
      </div>
    </article>
  )
}
