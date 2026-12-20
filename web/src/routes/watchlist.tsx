import { createFileRoute, Link } from '@tanstack/react-router'
import { BellRing, Download, Star, Trash2, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { tr, useT } from '#/lib/i18n'
import { downloadJson, useWatchlist, type WatchItem } from '#/lib/watchlist'

export const Route = createFileRoute('/watchlist')({
  head: () => ({ meta: [{ title: tr('Watchlist · Open Company Facts', 'Beobachtungsliste · Open Company Facts') }] }),
  component: WatchlistPage,
})

function WatchlistPage() {
  const t = useT()
  const { items, remove, replace, available } = useWatchlist()
  const file = useRef<HTMLInputElement>(null)
  const latest = useRef(items)
  latest.current = items
  /** remove at once, offer the way back: the item returns to the place it had */
  const removeWithUndo = (w: WatchItem) => {
    const at = items.findIndex((x) => x.slug === w.slug)
    remove(w.slug)
    toast(t(`${w.name} removed from the watchlist.`, `${w.name} von der Beobachtungsliste entfernt.`), {
      action: {
        label: t('Undo', 'Rückgängig'),
        onClick: () => {
          const now = latest.current.filter((x) => x.slug !== w.slug)
          replace([...now.slice(0, at), w, ...now.slice(at)])
        },
      },
    })
  }
  const [msg, setMsg] = useState<string | null>(null)

  const onImport = async (f: File | undefined) => {
    if (!f) return
    try {
      const data = JSON.parse(await f.text()) as WatchItem[]
      if (!Array.isArray(data) || !data.every((d) => typeof d.slug === 'string' && typeof d.name === 'string')) throw new Error('format')
      replace(data)
      setMsg(t(`Imported ${data.length} companies.`, `${data.length} Unternehmen importiert.`))
    } catch {
      setMsg(t('This file is not a watchlist export. Choose a file saved with Export on this page.', 'Diese Datei ist kein Export einer Beobachtungsliste. Wählen Sie eine Datei, die mit „Exportieren“ auf dieser Seite gespeichert wurde.'))
    }
  }

  return (
    <Page>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="caps">{t('Saved in this browser', 'In diesem Browser gespeichert')}</p>
          <h1 className="mt-1 font-display text-headline font-semibold">{t('Watchlist', 'Beobachtungsliste')}</h1>
          <p className="mt-2 max-w-[60ch] text-muted-foreground">{t('Companies you follow. Nothing is stored on the server; export the list to move it to another browser.', 'Unternehmen, denen Sie folgen. Auf dem Server wird nichts gespeichert; exportieren Sie die Liste, um sie in einen anderen Browser zu übernehmen.')}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" asChild>
            <Link to="/settings/digest"><BellRing aria-hidden="true" />{t('Digest', 'Digest')}</Link>
          </Button>
          <Button variant="outline" onClick={() => downloadJson('opencompanyfacts-watchlist.json', items)} disabled={items.length === 0}
            title={items.length === 0 ? t('Nothing to export yet', 'Noch nichts zu exportieren') : undefined}>
            <Download aria-hidden="true" />{t('Export', 'Exportieren')}
          </Button>
          <Button variant="outline" onClick={() => file.current?.click()} disabled={!available}>
            <Upload aria-hidden="true" />{t('Import', 'Importieren')}
          </Button>
          <input ref={file} type="file" accept="application/json" className="sr-only" aria-label={t('Import watchlist file', 'Datei mit Beobachtungsliste importieren')} onChange={(e) => onImport(e.target.files?.[0])} />
        </div>
      </header>
      <p className="mt-2 text-sm" role="status">{msg}</p>
      {!available && <p className="mt-2 text-sm text-warning">{t('Browser storage is blocked, so the watchlist cannot be saved here.', 'Der Browserspeicher ist blockiert, daher kann die Beobachtungsliste hier nicht gespeichert werden.')}</p>}
      <Card className="mt-6 gap-0 overflow-hidden p-0">
        {items.length === 0 ? (
          <EmptyState icon={<Star className="size-5" aria-hidden="true" />} title={t('Your watchlist is empty', 'Ihre Beobachtungsliste ist leer')} body={t('Open a company and press Follow to keep it here.', 'Öffnen Sie ein Unternehmen und klicken Sie auf „Folgen“, um es hier abzulegen.')} action={<Link to="/companies" className="text-link hover:underline">{t('Browse companies', 'Unternehmen durchsuchen')}</Link>} />
        ) : (
          <ul className="divide-y">
            {items.map((w) => (
              <li key={w.slug} className="flex items-center justify-between gap-4 px-4 py-3">
                <span className="min-w-0">
                  <Link to="/companies/$slug" params={{ slug: w.slug }} className="font-medium hover:text-link">{w.name}</Link>
                  <span className="block font-mono text-xs text-subtle">{t('added', 'hinzugefügt')} {w.added}</span>
                </span>
                <Button variant="ghost" size="icon" onClick={() => removeWithUndo(w)} aria-label={t(`Remove ${w.name} from the watchlist`, `${w.name} von der Beobachtungsliste entfernen`)}>
                  <Trash2 aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </Page>
  )
}
