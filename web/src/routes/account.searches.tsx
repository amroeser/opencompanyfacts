import { createFileRoute, Link } from '@tanstack/react-router'
import { Bookmark, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { API_URL } from '#/lib/api'
import { tr, useT } from '#/lib/i18n'
import { deleteSaved, listSaved, readKey, type SavedSearch } from '#/lib/saved-searches'

export const Route = createFileRoute('/account/searches')({
  head: () => ({ meta: [{ title: tr('Saved searches · Open Company Facts', 'Gespeicherte Suchen · Open Company Facts') }, { name: 'robots', content: 'noindex' }] }),
  component: SavedSearchesPage,
})

/** Saved searches: re-run a seminar query, copy its API path for a notebook, cite it with its date. */
function SavedSearchesPage() {
  const t = useT()
  const [key, setKey] = useState<string | null>(null)
  const [items, setItems] = useState<SavedSearch[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => setKey(readKey()), [])

  /** hidden at once, deleted on the server when the toast closes without Undo, or at once when the page is left (closed,
   *  reloaded, another site) while the toast still shows */
  const removeWithUndo = (s: SavedSearch) => {
    if (!key) return
    const at = (items ?? []).findIndex((x) => x.id === s.id)
    let undone = false
    let done = false
    setItems((xs) => (xs ?? []).filter((x) => x.id !== s.id))
    const restore = () => setItems((xs) => { const now = (xs ?? []).filter((x) => x.id !== s.id); return [...now.slice(0, at), s, ...now.slice(at)] })
    const commit = () => {
      window.removeEventListener('pagehide', commit)
      if (undone || done) return
      done = true
      deleteSaved(key, s.id).catch((e: Error) => {
        restore()
        toast.error(t(`“${s.name}” could not be deleted: ${e.message}. Try again.`, `„${s.name}“ konnte nicht gelöscht werden: ${e.message}. Versuchen Sie es erneut.`))
      })
    }
    window.addEventListener('pagehide', commit)
    toast(t(`“${s.name}” deleted.`, `„${s.name}“ gelöscht.`), {
      action: { label: t('Undo', 'Rückgängig'), onClick: () => { undone = true; window.removeEventListener('pagehide', commit); restore() } },
      onAutoClose: commit,
      onDismiss: commit,
    })
  }
  useEffect(() => {
    if (!key) return
    listSaved(key).then(setItems).catch((e: Error) => setError(e.message))
  }, [key])

  return (
    <Page crumbs={[{ label: t('Home', 'Start'), to: '/' }, { label: t('Account', 'Konto'), to: '/account' }, { label: t('Saved searches', 'Gespeicherte Suchen') }]}>
      <h1 className="font-display text-headline font-semibold">{t('Saved searches', 'Gespeicherte Suchen')}</h1>
      <p className="mt-2 max-w-[65ch] text-muted-foreground">
        {t("Queries you saved for coursework. Re-running one shows today's data; the save date tells readers when you asked.", 'Abfragen, die Sie für Studienarbeiten gespeichert haben. Eine erneute Ausführung zeigt die Daten von heute; das Speicherdatum zeigt Lesern, wann Sie gefragt haben.')}
      </p>
      <div className="mt-6">
        {key === null ? (
          <Skeleton className="h-24" />
        ) : !key ? (
          <Card className="p-0">
            <EmptyState icon={<Bookmark className="size-5" aria-hidden="true" />} title={t('No API key in this tab', 'Kein API-Schlüssel in diesem Tab')}
              body={t('Saved searches belong to the owner of an API key. Add your key on the account page first.', 'Gespeicherte Suchen gehören dem Inhaber eines API-Schlüssels. Hinterlegen Sie Ihren Schlüssel zuerst auf der Kontoseite.')}
              action={<Link to="/account" className="text-link hover:underline">{t('Open account', 'Konto öffnen')}</Link>} />
          </Card>
        ) : error ? (
          <p role="alert" className="text-sm text-danger">{t(`Could not load saved searches: ${error}. Check the API key on the account page, then reload.`, `Gespeicherte Suchen konnten nicht geladen werden: ${error}. Prüfen Sie den API-Schlüssel auf der Kontoseite und laden Sie dann neu.`)}</p>
        ) : items === null ? (
          <div role="status" aria-label={t('Loading saved searches', 'Gespeicherte Suchen werden geladen')} className="space-y-2"><Skeleton className="h-16" /><Skeleton className="h-16" /></div>
        ) : items.length === 0 ? (
          <Card className="p-0">
            <EmptyState icon={<Bookmark className="size-5" aria-hidden="true" />} title={t('Nothing saved yet', 'Noch nichts gespeichert')}
              body={t('Run a search and choose “Save search” to keep it here.', 'Führen Sie eine Suche aus und wählen Sie „Suche speichern“, um sie hier abzulegen.')}
              action={<Link to="/search" className="text-link hover:underline">{t('Search filings', 'Veröffentlichungen durchsuchen')}</Link>} />
          </Card>
        ) : (
          <ul className="divide-y rounded-lg border" aria-label={t('Saved searches', 'Gespeicherte Suchen')}>
            {items.map((s) => (
              <li key={s.id} className="flex flex-wrap items-start justify-between gap-3 p-4">
                <div className="min-w-0">
                  <a href={s.web_path} className="font-medium break-words text-link hover:underline">{s.name}</a>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {s.kind} · {t('saved', 'gespeichert')} {s.saved_at.slice(0, 10)}{s.api_version ? ` · API ${s.api_version}` : ''}
                  </p>
                  <code className="mt-1 block font-mono text-xs break-all text-muted-foreground">{API_URL}{s.api_path}</code>
                </div>
                <Button variant="ghost" size="sm" aria-label={t(`Delete ${s.name}`, `${s.name} löschen`)}
                  onClick={() => removeWithUndo(s)}>
                  <Trash2 aria-hidden="true" />{t('Delete', 'Löschen')}
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Page>
  )
}
