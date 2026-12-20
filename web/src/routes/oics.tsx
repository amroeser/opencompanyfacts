import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { ChevronRight, ListTree } from 'lucide-react'
import type * as React from 'react'
import { useEffect, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { fixed } from '#/lib/format'
import { numLocale, tr, useT } from '#/lib/i18n'
import { displayPath, methodLabel, type OicsNode, qOics } from '#/lib/oics-api'

interface Search { q?: string; code?: string; page?: number }

export const Route = createFileRoute('/oics')({
  validateSearch: (s: Record<string, unknown>): Search => ({
    q: typeof s.q === 'string' && s.q ? s.q.slice(0, 100) : undefined,
    code: typeof s.code === 'string' && /^[A-Z]{2}(\.[A-Z]{2,3}){0,3}$/.test(s.code) ? s.code : undefined,
    page: typeof s.page === 'number' && s.page > 1 ? Math.floor(s.page) : undefined,
  }),
  head: () => ({ meta: [{ title: tr('Industry classification (OICS) · Open Company Facts', 'Branchenklassifikation (OICS) · Open Company Facts') }] }),
  component: OicsPage,
})

function OicsPage() {
  const t = useT()
  const search = Route.useSearch()
  const navigate = useNavigate({ from: '/oics' })
  const [draft, setDraft] = useState(search.q ?? '')
  useEffect(() => {
    const tm = setTimeout(() => { if ((draft || undefined) !== search.q) navigate({ search: (s: Search) => ({ ...s, q: draft || undefined }), replace: true }) }, 300)
    return () => clearTimeout(tm)
  }, [draft])
  const tree = useQuery(qOics.tree(search.q))

  return (
    <Page>
      <header>
        <p className="caps">{t('Industry classification', 'Branchenklassifikation')}</p>
        <h1 className="mt-1 font-display text-headline font-semibold text-balance">{t('Industries', 'Branchen')}</h1>
        <p className="mt-2 max-w-[70ch] text-muted-foreground">
          {t('Sectors, groups, industries and classes of the Open Industry Classification Standard (OICS), with the companies in this instance that we assigned to them. Assignments are our own, from SEC SIC codes, Wikidata industries and keyword rules; each one shows its basis and confidence.',
            'Sektoren, Gruppen, Branchen und Klassen des Open Industry Classification Standard (OICS), mit den Unternehmen dieser Instanz, die wir ihnen zugeordnet haben. Die Zuordnungen sind unsere eigenen, aus SEC-SIC-Codes, Wikidata-Branchen und Stichwortregeln; jede zeigt ihre Grundlage und Konfidenz.')}
        </p>
      </header>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] [&>*]:min-w-0">
        <Card className="gap-0 p-4">
          <div className="space-y-1">
            <Label htmlFor="oics-q">{t('Search the taxonomy', 'Taxonomie durchsuchen')}</Label>
            <Input id="oics-q" name="q" type="search" autoComplete="off" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t('e.g. insurance, chips, RSD…', 'z. B. Versicherung, Chips, RSD…')} />
          </div>
          {/* one short line is announced when the result changes, not the whole tree */}
          <p className="sr-only" role="status">
            {tree.data ? (tree.data.sectors.length ? `${tree.data.sectors.length} ${tree.data.sectors.length === 1 ? t('sector shown', 'Sektor angezeigt') : t('sectors shown', 'Sektoren angezeigt')}` : t(`No match for “${search.q}”`, `Kein Treffer für „${search.q}“`)) : ''}
          </p>
          <div className="mt-4">
            {tree.isPending ? (
              <div className="space-y-2" role="status" aria-label={t('Loading taxonomy', 'Taxonomie wird geladen')}>{Array.from({ length: 8 }, (_, i) => <Skeleton key={i} className="h-6 w-full" />)}</div>
            ) : tree.isError ? (
              <EmptyState icon={<ListTree className="size-5" aria-hidden="true" />} title={t('The taxonomy is not available', 'Die Taxonomie ist nicht verfügbar')} body={t('It has not been loaded into this instance yet.', 'Sie wurde in diese Instanz noch nicht geladen.')} />
            ) : tree.data.sectors.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t(`No sector, industry or class matches “${search.q}”.`, `Kein Sektor, keine Branche und keine Klasse passt zu „${search.q}“.`)}</p>
            ) : (
              <>
                <p className="mb-2 text-xs text-muted-foreground">
                  OICS v{tree.data.version} · {tree.data.classified_companies.toLocaleString(numLocale())} {t('companies classified', 'Unternehmen klassifiziert')}
                </p>
                <div className="mb-1 flex justify-between border-b pb-1 text-xs font-medium text-muted-foreground" aria-hidden="true">
                  <span className="pl-7">{t('Sector', 'Sektor')}</span><span>{t('Companies', 'Unternehmen')}</span>
                </div>
                <ul className="space-y-1" aria-label={t('OICS sectors', 'OICS-Sektoren')}>
                  {tree.data.sectors.map((s) => <TreeNode key={s.code} node={s} selected={search.code} open={!!search.q} />)}
                </ul>
              </>
            )}
          </div>
        </Card>

        <NodePanel code={search.code} page={search.page ?? 1} sectors={tree.data?.sectors} />
      </div>

      {tree.data && (
        <p className="mt-8 text-xs text-muted-foreground">
          {t('Taxonomy', 'Taxonomie')}: {tree.data.attribution} {t('Unchanged; company assignments added by Open Company Facts.', 'Unverändert; die Unternehmenszuordnungen stammen von Open Company Facts.')}{' '}
          <a href={tree.data.licence_url} target="_blank" rel="noopener noreferrer" className="text-link underline">{t('Licence', 'Lizenz')}</a>
        </p>
      )}
    </Page>
  )
}

function TreeNode({ node, selected, open }: { node: OicsNode; selected?: string; open: boolean }) {
  const t = useT()
  const isSel = selected === node.code
  const inPath = !!selected && selected.startsWith(`${node.code}.`)
  const label = (
    <Link
      to="/oics"
      search={(s: Search) => ({ ...s, code: node.code, page: undefined })}
      className={`flex min-h-6 min-w-0 flex-1 items-baseline gap-2 rounded-sm px-1 hover:text-link ${isSel ? 'bg-brand-soft font-medium text-brand' : ''}`}
      aria-current={isSel ? 'true' : undefined}
    >
      <span className="min-w-0">{node.name}</span>
      <span className="font-mono text-xs text-subtle" translate="no">{node.class_id ?? node.code.split('.').at(-1)}</span>
      {node.companies > 0 && (
        <span className="ml-auto shrink-0 font-mono text-xs tabular-nums text-muted-foreground">
          {node.companies.toLocaleString(numLocale())}<span className="sr-only">{t(' companies', ' Unternehmen')}</span>
        </span>
      )}
    </Link>
  )
  // an only child repeating its parent's name is a pass-through: show its children directly
  const kids = node.children.length === 1 && node.children[0].name === node.name ? node.children[0].children : node.children
  if (kids.length === 0) return <li className="flex pl-7">{label}</li>
  return <Branch node={node} kids={kids} label={label} selected={selected} open={open || isSel || inPath} />
}

/* expandable branch: a real toggle button next to the link (a link inside <summary> would nest interactive elements) */
function Branch({ node, kids, label, selected, open }: { node: OicsNode; kids: OicsNode[]; label: React.ReactNode; selected?: string; open: boolean }) {
  const t = useT()
  const [expanded, setExpanded] = useState(open)
  useEffect(() => { if (open) setExpanded(true) }, [open])
  const listId = `oics-${node.code.replace(/\./g, '-')}`
  return (
    <li>
      <div className="flex items-center gap-1">
        <button
          type="button"
          className="inline-flex size-6 shrink-0 items-center justify-center rounded-sm text-subtle hover:bg-muted"
          aria-expanded={expanded}
          aria-controls={listId}
          aria-label={expanded ? t(`Collapse ${node.name}`, `${node.name} zuklappen`) : t(`Expand ${node.name}`, `${node.name} aufklappen`)}
          onClick={() => setExpanded((v) => !v)}
        >
          <ChevronRight className={`size-4 transition-transform ${expanded ? 'rotate-90' : ''}`} aria-hidden="true" />
        </button>
        {label}
      </div>
      <ul id={listId} hidden={!expanded} className="ml-4 border-l pl-2">
        {kids.map((k) => <TreeNode key={k.code} node={k} selected={selected} open={open && !!selected && selected.startsWith(k.code)} />)}
      </ul>
    </li>
  )
}

function NodePanel({ code, page, sectors }: { code?: string; page: number; sectors?: OicsNode[] }) {
  const t = useT()
  const navigate = useNavigate({ from: '/oics' })
  const detail = useQuery({ ...qOics.node(code ?? '', (page - 1) * 50), enabled: !!code })
  if (!code) {
    // Nothing picked yet: an overview of the sectors by size, each one a way in, instead of an empty card.
    const ranked = [...(sectors ?? [])].filter((x) => x.companies > 0).sort((a, b) => b.companies - a.companies)
    const max = ranked[0]?.companies ?? 1
    if (ranked.length === 0) {
      return (
        <Card className="p-0">
          <EmptyState icon={<ListTree className="size-5" aria-hidden="true" />} title={t('Pick a sector, industry or class', 'Sektor, Branche oder Klasse wählen')} body={t('The companies assigned to it, with the basis of each assignment, appear here.', 'Hier erscheinen die zugeordneten Unternehmen mit der Grundlage jeder Zuordnung.')} />
        </Card>
      )
    }
    return (
      <Card className="gap-0 p-5">
        <h2 className="text-lg font-semibold">{t('Sectors by number of companies', 'Sektoren nach Zahl der Unternehmen')}</h2>
        <p className="mt-1 text-sm text-muted-foreground">{t('Pick a sector here or in the tree to see its companies and the basis of each assignment.', 'Einen Sektor hier oder im Baum wählen, um seine Unternehmen und die Grundlage jeder Zuordnung zu sehen.')}</p>
        <ul className="mt-4 space-y-2">
          {ranked.map((x) => (
            <li key={x.code}>
              <Link to="/oics" search={{ code: x.code }} className="group block rounded-sm">
                <span className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="min-w-0 truncate group-hover:text-link">{x.name}</span>
                  <span className="shrink-0 font-mono text-xs tabular-nums text-muted-foreground">{x.companies.toLocaleString(numLocale())}<span className="sr-only">{t(' companies', ' Unternehmen')}</span></span>
                </span>
                <span className="mt-1 block h-1.5 rounded-full bg-muted" aria-hidden="true">
                  <span className="block h-1.5 rounded-full bg-chart-1/60" style={{ width: `${(x.companies / max) * 100}%` }} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </Card>
    )
  }
  if (detail.isPending) return <Card className="gap-3 p-5" role="status" aria-label={t('Loading', 'Wird geladen')}><Skeleton className="h-6 w-1/2" /><Skeleton className="h-40 w-full" /></Card>
  if (detail.isError) return <Card className="p-0"><EmptyState icon={<ListTree className="size-5" aria-hidden="true" />} title={t('Unknown OICS code', 'Unbekannter OICS-Code')} body={t('Pick a node from the tree.', 'Einen Knoten im Baum wählen.')} /></Card>
  const d = detail.data
  const pages = Math.max(1, Math.ceil(d.total / 50))
  return (
    <Card className="gap-0 p-5">
      <nav aria-label={t('OICS path', 'OICS-Pfad')} className="font-mono text-xs text-muted-foreground">
        {displayPath([...d.path, d.node]).map((p, i, arr) => (
          <span key={p.code}>{i > 0 && ' › '}{i < arr.length - 1 ? <Link to="/oics" search={{ code: p.code }} className="text-link underline underline-offset-2">{p.name}</Link> : p.name}</span>
        ))}
      </nav>
      <h2 className="mt-2 text-xl font-semibold">{d.node.name} <span className="font-mono text-sm text-subtle" translate="no">{d.node.code}</span></h2>
      {d.node.definition && <p className="mt-2 max-w-[70ch] text-muted-foreground">{d.node.definition}</p>}
      {d.node.aliases.length > 0 && <p className="mt-2 text-sm text-muted-foreground">{t('Also called', 'Auch genannt')}: {d.node.aliases.join(', ')}</p>}
      <h3 className="caps mt-6 mb-2">{d.total.toLocaleString(numLocale())} {t('companies', 'Unternehmen')}</h3>
      {d.companies.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('No company in this instance is assigned here yet.', 'Noch kein Unternehmen dieser Instanz ist hier zugeordnet.')}</p>
      ) : (
        <div className="overflow-x-auto" role="region" aria-label={t('Companies in this node, scrolls sideways', 'Unternehmen in diesem Knoten, seitlich scrollbar')} tabIndex={0}>
          <table className="w-full min-w-[520px] text-sm">
            <caption className="sr-only">{t('Companies classified under', 'Unternehmen klassifiziert unter')} {d.node.name}</caption>
            <thead className="bg-muted">
              <tr>
                <th scope="col" className="caps px-3 py-2 text-left font-medium">{t('Company', 'Unternehmen')}</th>
                <th scope="col" className="caps px-3 py-2 text-left font-medium">{t('Class', 'Klasse')}</th>
                <th scope="col" className="caps px-3 py-2 text-left font-medium">{t('Basis', 'Grundlage')}</th>
                <th scope="col" className="caps px-3 py-2 text-right font-medium">{t('Confidence', 'Konfidenz')}</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {d.companies.map((c) => (
                <tr key={c.id}>
                  <td className="px-3 py-2"><Link to="/companies/$slug" params={{ slug: c.slug }} className="font-medium hover:text-link">{c.name}</Link> <span className="font-mono text-xs text-subtle" translate="no">{c.country_code ?? ''}</span></td>
                  <td className="px-3 py-2 text-muted-foreground">{c.oics_name}</td>
                  <td className="px-3 py-2 text-muted-foreground">{c.method ? methodLabel(c.method, t) : '—'}</td>
                  <td className="px-3 py-2 text-right font-mono tabular-nums">{c.confidence != null ? fixed(c.confidence, 2) : '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {pages > 1 && (
        <nav aria-label={t('Pagination', 'Seitennavigation')} className="mt-4 flex items-center justify-between">
          <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => navigate({ search: (s: Search) => ({ ...s, page: page - 1 > 1 ? page - 1 : undefined }) })}>{t('Previous', 'Zurück')}</Button>
          <span className="font-mono text-xs text-muted-foreground">{t('Page', 'Seite')} {page} {t('of', 'von')} {pages}</span>
          <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => navigate({ search: (s: Search) => ({ ...s, page: page + 1 }) })}>{t('Next', 'Weiter')}</Button>
        </nav>
      )}
    </Card>
  )
}
