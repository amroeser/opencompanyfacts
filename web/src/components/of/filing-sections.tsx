/* Table of contents of a filing in the viewer's side panel: jump to a section, standard sections first.
 * Backend: GET /v1/filings/{id}/sections (app/routers/governance.py). */
import { useQuery } from '@tanstack/react-query'

import { Skeleton } from '#/components/ui/skeleton'
import { type FilingSection, gq } from '#/lib/governance-api'
import { useT } from '#/lib/i18n'

export function FilingSectionsNav({ filingId, onJump, activeStart }: {
  filingId: string
  onJump: (s: FilingSection) => void
  activeStart?: number
}) {
  const t = useT()
  const q = useQuery(gq.sections(filingId))
  if (q.isPending) {
    return (
      <div role="status" aria-label={t('Loading sections', 'Abschnitte werden geladen')} className="space-y-2">
        <Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" />
      </div>
    )
  }
  if (q.isError || !q.data.sections.length) {
    return <p className="text-sm text-muted-foreground">{t('No sections were recognised in this text.', 'In diesem Text wurden keine Abschnitte erkannt.')}</p>
  }
  const { sections, standard_labels: labels } = q.data
  const standard = sections.filter((s) => s.std_key)
  const active = activeStart === undefined ? undefined
    : [...sections].reverse().find((s) => s.char_start <= activeStart + 1_000)?.key

  return (
    <nav aria-label={t('Sections of this filing', 'Abschnitte dieses Dokuments')} className="text-sm">
      {standard.length > 0 && (
        <ul className="mb-3 flex flex-wrap gap-1.5" aria-label={t('Standard sections', 'Standardabschnitte')}>
          {standard.map((s) => (
            <li key={`std-${s.key}`}>
              <button
                type="button"
                onClick={() => onJump(s)}
                className="rounded-full border px-2.5 py-0.5 text-xs hover:border-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                {labels[s.std_key ?? ''] ?? s.title}
              </button>
            </li>
          ))}
        </ul>
      )}
      <ol className="max-h-80 space-y-0.5 overflow-y-auto pr-1">
        {sections.filter((s) => s.level <= 2).map((s) => (
          <li key={s.key} style={{ paddingLeft: `${(s.level - 1) * 0.75}rem` }}>
            <button
              type="button"
              onClick={() => onJump(s)}
              aria-current={active === s.key ? 'location' : undefined}
              className="flex w-full items-baseline gap-2 rounded px-1.5 py-1 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring aria-[current=location]:bg-muted aria-[current=location]:font-medium"
            >
              <span className="min-w-0 flex-1 truncate" title={s.title}>{s.title}</span>
              {s.page_from != null && <span className="shrink-0 font-mono text-xs text-muted-foreground">{t('p.', 'S.')} {s.page_from}</span>}
            </button>
          </li>
        ))}
      </ol>
    </nav>
  )
}
