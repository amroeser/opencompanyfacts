/* S05: search inside the current filing (uses /v1/search scoped to the company, filtered to this filing). */
import { useQuery } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import { useId, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Input } from '#/components/ui/input'
import { q, type SearchHit } from '#/lib/api'
import { numLocale, useT } from '#/lib/i18n'

interface Props {
  filingId: string
  companyId: string
  onJump: (hit: SearchHit, term: string) => void
  onClear: () => void
}

export function FilingSearch({ filingId, companyId, onJump, onClear }: Props) {
  const t = useT()
  const id = useId()
  const [draft, setDraft] = useState('')
  const [term, setTerm] = useState('')
  const results = useQuery(q.search(term, companyId))
  const hits = (results.data ?? []).filter((h) => h.filing_id === filingId).sort((a, b) => a.char_start - b.char_start)

  return (
    <div className="space-y-2">
      <form
        role="search"
        className="flex gap-1.5"
        onSubmit={(e) => {
          e.preventDefault()
          setTerm(draft.trim())
        }}
      >
        <label htmlFor={id} className="sr-only">{t('Search in this filing', 'In diesem Bericht suchen')}</label>
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input id={id} name="q" type="search" autoComplete="off" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder={t('Search in this filing…', 'In diesem Bericht suchen…')} className="h-9 pl-8" />
        </div>
        {term ? (
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t('Clear search in filing', 'Suche im Bericht leeren')}
            onClick={() => {
              setDraft('')
              setTerm('')
              onClear()
            }}
          >
            <X aria-hidden="true" />
          </Button>
        ) : (
          <Button type="submit" variant="outline" className="h-9">{t('Find', 'Suchen')}</Button>
        )}
      </form>
      {term && (
        <div aria-live="polite" className="text-sm">
          {results.isPending ? (
            <p className="text-muted-foreground">{t('Searching…', 'Suche läuft…')}</p>
          ) : results.isError ? (
            <p className="text-danger">{t('Search is unavailable right now.', 'Die Suche ist gerade nicht verfügbar.')}</p>
          ) : hits.length === 0 ? (
            <p className="text-muted-foreground">{t(`No passage in this filing matches “${term}”.`, `Keine Textstelle in diesem Bericht passt zu „${term}“.`)}</p>
          ) : (
            <>
              <p className="text-muted-foreground">{hits.length} {hits.length === 1 ? t('passage', 'Textstelle') : t('passages', 'Textstellen')}</p>
              <ol className="mt-1.5 max-h-72 space-y-1 overflow-y-auto">
                {hits.map((h) => (
                  <li key={h.chunk_id}>
                    <button
                      type="button"
                      onClick={() => onJump(h, term)}
                      className="w-full rounded-md px-2 py-1.5 text-left text-xs leading-snug hover:bg-muted"
                    >
                      <span className="block font-mono text-subtle">{t('at character', 'bei Zeichen')} {h.char_start.toLocaleString(numLocale())}</span>
                      <span className="line-clamp-2 text-muted-foreground">{h.snippet.replaceAll('<<', '').replaceAll('>>', '')}</span>
                    </button>
                  </li>
                ))}
              </ol>
            </>
          )}
        </div>
      )}
    </div>
  )
}
