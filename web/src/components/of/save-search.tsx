import { Link } from '@tanstack/react-router'
import { Bookmark, Check } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { useT } from '#/lib/i18n'
import { createSaved, readKey, type SavedKind, type SavedSearch } from '#/lib/saved-searches'

/** "Save this search" for coursework: stores the query and filters under the API key owner. */
export function SaveSearch({ kind, params, suggestedName }: { kind: SavedKind; params: SavedSearch['params']; suggestedName: string }) {
  const t = useT()
  const [key, setKey] = useState('')
  const [open, setOpen] = useState(false)
  const [name, setName] = useState(suggestedName)
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle')
  const [error, setError] = useState('')
  useEffect(() => setKey(readKey()), [])
  useEffect(() => { setName(suggestedName); setState('idle') }, [suggestedName])

  if (!key) {
    return (
      <Link to="/account" className="text-sm text-link hover:underline">{t('Add an API key to save searches', 'Zum Speichern von Suchen einen API-Schlüssel hinterlegen')}</Link>
    )
  }
  if (!open) {
    return (
      <Button variant="outline" size="sm" onClick={() => setOpen(true)} disabled={state === 'saved'}>
        {state === 'saved' ? <Check aria-hidden="true" /> : <Bookmark aria-hidden="true" />}
        {state === 'saved' ? t('Saved', 'Gespeichert') : t('Save search', 'Suche speichern')}
      </Button>
    )
  }
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={async (e) => {
        e.preventDefault()
        setState('saving')
        try {
          await createSaved(key, { name: name.trim() || suggestedName, kind, params })
          setState('saved')
          setOpen(false)
        } catch (err) {
          setError(err instanceof Error ? err.message : t('Could not save', 'Speichern fehlgeschlagen'))
          setState('error')
        }
      }}
    >
      <div className="grid gap-1">
        <Label htmlFor="save-name" className="text-xs">{t('Name', 'Name')}</Label>
        <Input id="save-name" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} className="h-8 w-64" />
      </div>
      <Button type="submit" size="sm" disabled={state === 'saving'} aria-busy={state === 'saving'}>{t('Save', 'Speichern')}</Button>
      <Button type="button" variant="ghost" size="sm" onClick={() => setOpen(false)}>{t('Cancel', 'Abbrechen')}</Button>
      {state === 'error' && <p role="alert" className="w-full text-xs text-danger">{error}</p>}
    </form>
  )
}
