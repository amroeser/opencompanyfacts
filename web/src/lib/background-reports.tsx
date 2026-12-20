/**
 * Reports made in the background: a started PDF report is followed on every page, also after a reload (kept in
 * localStorage), and announced with a message and a download button when it is ready. While it runs, a small message
 * stays in the corner. When the tab is hidden and the browser allows it, a system notification is shown as well.
 *
 *   trackReport({ id, label, subject })         a PDF job (GET /v1/report-pdf/{id}); subject: the fund or company id
 *   trackReport({ loadId, label, subject })     a company load that makes the report afterwards (GET /v1/company-loads/{id})
 *   <BackgroundReports />                        once, in the root layout
 *   <ReportList subject={id} />                  on the subject's page: reports being made and the finished ones, with download
 *
 * Finished reports are remembered for a day, so coming back to the page (or "Open page" in the message) shows them.
 */
import { queryOptions, useQueryClient } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useEffect, useSyncExternalStore } from 'react'
import { toast } from 'sonner'

import { getLoad } from '#/components/of/company-load'
import { type ReportPdfJob, reportPdf } from '#/lib/valuation-api'
import { tr, useLang, useT } from '#/lib/i18n'

export const pdfJobOpen = (j: ReportPdfJob | undefined) => !j || j.status === 'queued' || j.status === 'running'
/** One cache entry per PDF job. The tracker below polls it; a page that shows the job reads the same entry, so the
 *  job is fetched once per tick, not once per reader. */
export const pdfJobQuery = (id: string) =>
  queryOptions({
    queryKey: ['report-pdf-job', id],
    queryFn: () => reportPdf.get(id),
    staleTime: 1_500,
  })

export interface Tracked {
  /** PDF job id; empty while a company load runs first */
  id: string
  loadId?: string
  label: string
  /** the page the report was started on */
  from: string
  /** the fund or company the report is about */
  subject?: string
  started: number
  /** the message in the corner; kept when a company load hands over to its PDF job, so it is updated, not replaced */
  toastId?: string
  /** the reader hid the running message; the finished one is still shown */
  hidden?: boolean
}

export interface Finished {
  id: string
  label: string
  subject?: string
  from: string
  pages: number | null
  presentation: boolean
  finished: number
}

const SLOT = 'opencompanyfacts.backgroundReports'
const DONE_SLOT = 'opencompanyfacts.finishedReports'
const DONE_AGE = 24 * 3600_000              // the server cleans its files up; older entries would only answer 410
const EVENT = 'ocf-background-reports'
const MAX_AGE = 6 * 3600_000

function read(): Tracked[] {
  try {
    const xs = JSON.parse(localStorage.getItem(SLOT) ?? '[]') as Tracked[]
    return xs.filter((x) => Date.now() - x.started < MAX_AGE)
  } catch {
    return []
  }
}

function write(xs: Tracked[]) {
  try {
    localStorage.setItem(SLOT, JSON.stringify(xs))
  } catch {
    /* not remembered across reloads */
  }
  window.dispatchEvent(new Event(EVENT))
}

function readFinished(): Finished[] {
  try {
    const xs = JSON.parse(localStorage.getItem(DONE_SLOT) ?? '[]') as Finished[]
    return xs.filter((x) => Date.now() - x.finished < DONE_AGE)
  } catch {
    return []
  }
}

function remember(f: Finished) {
  try {
    localStorage.setItem(DONE_SLOT, JSON.stringify([f, ...readFinished().filter((x) => x.id !== f.id)].slice(0, 30)))
  } catch {
    /* not remembered */
  }
  window.dispatchEvent(new Event(EVENT))
}

function subscribe(fn: () => void) {
  window.addEventListener(EVENT, fn)
  window.addEventListener('storage', fn)
  return () => {
    window.removeEventListener(EVENT, fn)
    window.removeEventListener('storage', fn)
  }
}
// snapshots must be stable between changes: the raw strings are compared, the parsed lists cached
let cache: { raw: string; v: { running: Tracked[]; finished: Finished[] } } = { raw: '', v: { running: [], finished: [] } }
function snapshot() {
  let raw = ''
  try { raw = `${localStorage.getItem(SLOT) ?? ''}|${localStorage.getItem(DONE_SLOT) ?? ''}` } catch { /* storage blocked */ }
  if (raw !== cache.raw) cache = { raw, v: { running: read(), finished: readFinished() } }
  return cache.v
}
const EMPTY = { running: [] as Tracked[], finished: [] as Finished[] }

/** Running and finished reports about one fund or company, kept up to date. */
export function useReports(subject: string | undefined): { running: Tracked[]; finished: Finished[] } {
  const all = useSyncExternalStore(subscribe, snapshot, () => EMPTY)
  if (!subject) return EMPTY
  return { running: all.running.filter((x) => x.subject === subject), finished: all.finished.filter((x) => x.subject === subject) }
}

const time = (ms: number, lang: string = 'en') => new Date(ms).toLocaleString(lang, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

/** The reports about this subject: those being made, and the finished ones of the last day with their downloads. */
export function ReportList({ subject, exclude }: { subject: string; /** a job this page already shows */ exclude?: string | null }) {
  const t = useT()
  const [lang] = useLang()
  const all = useReports(subject)
  const running = all.running.filter((t) => t.id !== exclude)
  const finished = all.finished.filter((f) => f.id !== exclude)
  if (!running.length && !finished.length) return null
  return (
    <ul className="mt-2 space-y-1 text-sm" aria-label={t('Your reports', 'Ihre Berichte')}>
      {running.map((r) => (
        <li key={key(r)} className="text-muted-foreground">{t(`${r.label}: being made (started ${time(r.started)})…`, `${r.label}: wird erstellt (gestartet ${time(r.started, lang)}) …`)}</li>
      ))}
      {finished.map((f) => (
        <li key={f.id} className="flex flex-wrap items-baseline gap-x-3">
          <span>{f.label}{f.pages ? t(`, ${f.pages} pages`, `, ${f.pages} Seiten`) : ''} <span className="text-xs text-muted-foreground">({time(f.finished, lang)})</span></span>
          <a href={reportPdf.downloadUrl(f.id)} className="text-link underline underline-offset-2">{t('Download PDF', 'PDF herunterladen')}</a>
          {f.presentation ? <a href={reportPdf.presentationUrl(f.id)} className="text-link underline underline-offset-2">{t('Presentation', 'Präsentation')}</a> : null}
        </li>
      ))}
    </ul>
  )
}

const key = (t: Pick<Tracked, 'id' | 'loadId'>) => t.id || `load:${t.loadId}`

/** Follow a report from now on, on every page. Asks once for permission to notify (called from the click that starts it). */
export function trackReport(t: { id?: string | null; loadId?: string | null; label: string; subject?: string; from?: string }) {
  if (!t.id && !t.loadId) return
  const item: Tracked = { id: t.id ?? '', loadId: t.loadId ?? undefined, label: t.label, subject: t.subject, from: t.from ?? window.location.pathname, started: Date.now() }
  write([...read().filter((x) => key(x) !== key(item)), item])
  if ('Notification' in window && Notification.permission === 'default') void Notification.requestPermission().catch(() => undefined)
}

function done(t: Tracked) {
  write(read().filter((x) => key(x) !== key(t)))
}

function notify(title: string, body: string) {
  if (typeof document === 'undefined' || !document.hidden || !('Notification' in window) || Notification.permission !== 'granted') return
  try {
    const n = new Notification(title, { body, tag: title })
    n.onclick = () => window.focus()
  } catch {
    /* some browsers allow notifications only from a service worker */
  }
}

// links in a message: at least 24 px tall, so they can be hit on touch
const TOAST_LINK = 'inline-flex min-h-6 items-center underline underline-offset-2'

export function BackgroundReports() {
  const qc = useQueryClient()
  useEffect(() => {
    let stop = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const shown = new Set<string>()

    let busy = false
    let errors = 0
    const tick = async () => {
      if (busy) return                                  // a wake during a running poll must not start a second one
      busy = true
      const xs = read()
      for (const t of xs) {
        const k = t.toastId ?? key(t)
        if (!shown.has(k) && !t.hidden) {
          shown.add(k)
          toast.loading(tr(`${t.label}: being made`, `${t.label}: wird erstellt`), {
            id: k, duration: Number.POSITIVE_INFINITY,
            description: tr('You can keep browsing. A message appears here when it is ready.', 'Sie können weiter surfen. Eine Meldung erscheint hier, sobald er fertig ist.'),
            // a dismissal, not the primary action; remembered, so the message stays hidden after a reload
            cancel: { label: tr('Hide', 'Ausblenden'), onClick: () => { toast.dismiss(k); write(read().map((x) => (key(x) === key(t) ? { ...x, hidden: true } : x))) } },
          })
        }
        try {
          if (!t.id && t.loadId) {
            const l = await getLoad(t.loadId)
            if (l.report_job_id) {
              write([...read().filter((x) => key(x) !== key(t)), { ...t, id: l.report_job_id, toastId: k }])
            } else if (l.status === 'failed' || (l.status === 'done' && l.error)) {
              toast.error(tr(`${t.label}: the data could not be loaded`, `${t.label}: Die Daten konnten nicht geladen werden`), { id: k, duration: 15_000, closeButton: true, description: `${l.error ?? tr('Unknown error.', 'Unbekannter Fehler.')} ${tr('Try again later from the company page.', 'Bitte später von der Unternehmensseite erneut versuchen.')}` })
              done(t)
            }
            continue
          }
          const j = await qc.fetchQuery(pdfJobQuery(t.id))
          if (j.status === 'done') {
            const pages = j.result?.pages ? tr(`${j.result.pages} pages`, `${j.result.pages} Seiten`) : tr('ready', 'fertig')
            const elsewhere = t.from && t.from !== window.location.pathname
            toast.success(tr(`${t.label} is ready`, `${t.label} ist fertig`), {
              id: k, duration: Number.POSITIVE_INFINITY, closeButton: true,
              description: elsewhere ? (
                <>{pages} · <a href={reportPdf.downloadUrl(t.id)} className={TOAST_LINK}>{tr('Download PDF', 'PDF herunterladen')}</a> · <Link to={t.from} className={TOAST_LINK} onClick={() => toast.dismiss(k)}>{tr('Open the page it was started on', 'Ausgangsseite öffnen')}</Link></>
              ) : <>{pages} · <a href={reportPdf.downloadUrl(t.id)} className={TOAST_LINK}>{tr('Download PDF', 'PDF herunterladen')}</a></>,
            })
            notify(tr(`${t.label} is ready`, `${t.label} ist fertig`), tr(`${pages}. Open Open Company Facts to download it.`, `${pages}. Zum Herunterladen Open Company Facts öffnen.`))
            remember({ id: t.id, label: t.label, subject: t.subject, from: t.from, pages: j.result?.pages ?? null, presentation: !!j.result?.presentation, finished: Date.now() })
            done(t)
          } else if (j.status === 'failed') {
            toast.error(tr(`${t.label} failed`, `${t.label} fehlgeschlagen`), { id: k, duration: 20_000, closeButton: true, description: `${j.error ?? tr('Unknown error.', 'Unbekannter Fehler.')} ${tr('Start it again; if it fails twice, the report service may be down.', 'Bitte erneut starten; schlägt es zweimal fehl, ist der Berichtsdienst möglicherweise nicht erreichbar.')}` })
            notify(tr(`${t.label} failed`, `${t.label} fehlgeschlagen`), j.error ?? '')
            done(t)
          }
          errors = 0
        } catch (e) {
          if ((e as { status?: number }).status === 404 || (e as { status?: number }).status === 410) {
            toast.dismiss(k)
            done(t)
          } else errors += 1
        }
      }
      busy = false
      // every 2 s while something runs; slower in a hidden tab and after network errors; idle: only wakes on events
      const wait = !read().length ? 60_000 : Math.min(30_000, (document.hidden ? 10_000 : 2000) * 2 ** Math.min(errors, 4))
      if (!stop) timer = setTimeout(tick, wait)
    }
    const wake = () => {
      clearTimeout(timer)
      void tick()
    }
    window.addEventListener(EVENT, wake)
    window.addEventListener('storage', wake)        // another tab started or finished one
    document.addEventListener('visibilitychange', wake)
    void tick()
    return () => {
      stop = true
      clearTimeout(timer)
      window.removeEventListener(EVENT, wake)
      window.removeEventListener('storage', wake)
      document.removeEventListener('visibilitychange', wake)
    }
  }, [qc])
  return null
}
