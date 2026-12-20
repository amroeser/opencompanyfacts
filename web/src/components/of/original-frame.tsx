import { useQuery } from '@tanstack/react-query'
import { Download, ExternalLink, ShieldCheck } from 'lucide-react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { documentUrl, originalQuery } from '#/lib/api'
import { useT } from '#/lib/i18n'

/**
 * The original filing, rendered in an isolated frame.
 *
 * Two layers keep third-party HTML away from this site: the document is served by a separate sandbox origin
 * (app/sandbox.py, CSP `sandbox`, no scripts), and the frame itself is `sandbox=""` (no scripts, forms,
 * popups, top navigation or same-origin access). When the original is not HTML (for example a PDF), the
 * reader gets the official viewer and a download instead.
 */
export function OriginalFrame({ filingId, sourceUrl, canDownload, tall = false }: { filingId: string; sourceUrl: string; canDownload: boolean; tall?: boolean }) {
  const t = useT()
  const info = useQuery(originalQuery(filingId))

  if (info.isPending) return <Skeleton role="status" aria-label={t("Loading the original", "Original wird geladen")} className={tall ? 'h-[80vh]' : 'h-[70vh]'} />

  if (info.isSuccess && info.data.renderable && info.data.sandbox_url) {
    return (
      <figure className="m-0 overflow-hidden rounded-lg border bg-card">
        <figcaption className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted px-3 py-2 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <ShieldCheck className="size-3.5 text-brand" aria-hidden="true" />
            {t('Original document, shown in an isolated frame without scripts', 'Originaldokument, in einem isolierten Rahmen ohne Skripte angezeigt')}
          </span>
          <a href={sourceUrl} target="_blank" rel="noreferrer noopener" className="text-link hover:underline">{t('Open at source', 'An der Quelle öffnen')}</a>
        </figcaption>
        <iframe
          title={t("Original filing document", "Original-Dokument der Veröffentlichung")}
          src={info.data.sandbox_url}
          sandbox=""
          referrerPolicy="no-referrer"
          loading="lazy"
          className={`block w-full bg-paper ${tall ? 'h-[80vh]' : 'h-[70vh]'}`}
        />
      </figure>
    )
  }

  // not HTML (PDF), not found, or the sandbox is unavailable: link out, never render on this origin
  const reason = info.isSuccess ? info.data.reason : null
  return (
    <Card className="gap-0 p-6">
      <div className="flex gap-4">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-brand-soft text-brand"><ShieldCheck className="size-5" aria-hidden="true" /></span>
        <div>
          <h2 className="text-lg font-semibold">{t('The original opens at its official source', 'Das Original öffnet sich an seiner offiziellen Quelle')}</h2>
          <p className="mt-1 max-w-prose text-sm text-muted-foreground">
            {reason ?? t('This original cannot be shown in the isolated frame on this instance.', 'Dieses Original kann auf dieser Instanz nicht im isolierten Rahmen angezeigt werden.')} {t('Open the official viewer, or download the file and open it locally.', 'Öffnen Sie den offiziellen Viewer oder laden Sie die Datei herunter und öffnen Sie sie lokal.')}
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button asChild>
              <a href={sourceUrl} target="_blank" rel="noreferrer noopener"><ExternalLink aria-hidden="true" />{t('Open the official viewer', 'Offiziellen Viewer öffnen')}</a>
            </Button>
            {canDownload && (
              <Button variant="outline" asChild>
                <a href={documentUrl(filingId)}><Download aria-hidden="true" />{t('Download', 'Herunterladen')}</a>
              </Button>
            )}
          </div>
        </div>
      </div>
    </Card>
  )
}
