/** Missing data of a company: what is missing and why, a "Load data" button (never started by a page view) and the progress. */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check, Circle, LoaderCircle, Minus, TriangleAlert } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

import { Button } from '#/components/ui/button'
import { API_URL } from '#/lib/api'
import { useT, apiFetch } from '#/lib/i18n'
import { invalidateCompany } from './data-pending'

export interface LoadStep { key: string; label: string; status: 'running' | 'done' | 'skipped' | 'failed'; seconds: number | null; note: string }
export interface MissingItem { key: string; label: string; why: string | null }
export interface CompanyLoad {
  id: string
  status: 'queued' | 'running' | 'done' | 'failed'
  position: number | null
  steps: LoadStep[]
  done_steps: number
  total_steps: number
  missing: MissingItem[]
  report_job_id: string | null
  error: string | null
}
interface LoadState { eligible: boolean; missing: MissingItem[]; load: CompanyLoad | null }

async function call<T>(path: string, method: 'GET' | 'POST' = 'GET'): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`, { method })
  if (!res.ok) {
    const j = (await res.json().catch(() => null)) as { detail?: unknown } | null
    throw new Error(typeof j?.detail === 'string' ? j.detail : String(res.status))
  }
  return res.json() as Promise<T>
}
const open = (l: CompanyLoad | null | undefined) => l?.status === 'queued' || l?.status === 'running'

export const getLoad = (id: string) => call<CompanyLoad>(`/v1/company-loads/${id}`)

export function LoadProgress({ load }: { load: CompanyLoad }) {
  const t = useT()
  const icon = { running: LoaderCircle, done: Check, skipped: Minus, failed: TriangleAlert }
  const statusLabel: Record<LoadStep['status'], string> = { running: t('running', 'läuft'), done: t('done', 'fertig'), skipped: t('skipped', 'übersprungen'), failed: t('failed', 'fehlgeschlagen') }
  return (
    <div data-testid="load-progress" className="space-y-2 text-sm" aria-live="polite">
      <p className="font-medium">
        {load.status === 'queued' && t(
          `Waiting to start${load.position && load.position > 1 ? `, place ${load.position} in the queue` : ''}. This usually takes 5 to 20 minutes.`,
          `Wartet auf den Start${load.position && load.position > 1 ? `, Platz ${load.position} in der Warteschlange` : ''}. Das dauert meist 5 bis 20 Minuten.`)}
        {load.status === 'running' && t(
          `Loading: ${load.done_steps} of ${load.total_steps} steps done. You can leave this page.`,
          `Wird geladen: ${load.done_steps} von ${load.total_steps} Schritten erledigt. Sie können diese Seite verlassen.`)}
        {load.status === 'done' && t('Loading is finished.', 'Das Laden ist abgeschlossen.')}
        {load.status === 'failed' && `${t('Loading failed', 'Laden fehlgeschlagen')}: ${load.error ?? t('unknown error', 'unbekannter Fehler')}`}
      </p>
      {open(load) && <progress className="h-2 w-full max-w-md" value={load.done_steps} max={load.total_steps} aria-label={t('Steps done', 'Erledigte Schritte')} />}
      {open(load) && load.steps.length > 0 && (
        <ul className="grid gap-1 sm:grid-cols-2">
          {load.steps.map((s) => {
            const Icon = icon[s.status] ?? Circle
            return (
              <li key={s.key} className="flex items-center gap-2">
                <Icon className={`size-4 shrink-0 ${s.status === 'running' ? 'animate-spin motion-reduce:animate-none' : ''}`} aria-hidden="true" />
                <span>{s.label}<span className="text-muted-foreground"> · {s.status === 'skipped' ? s.note || t('not needed', 'nicht nötig') : statusLabel[s.status] ?? s.status}</span></span>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}

export function MissingList({ items, title }: { items: MissingItem[]; title: string }) {
  if (!items.length) return null
  return (
    <div className="text-sm">
      <p className="font-medium">{title}</p>
      <ul className="mt-1 list-disc pl-5 text-muted-foreground">
        {items.map((m) => <li key={m.key}><span className="text-foreground">{m.label}</span>{m.why ? `: ${m.why}` : ''}</li>)}
      </ul>
    </div>
  )
}

export function CompanyLoadNotice({ companyId }: { companyId: string }) {
  const qc = useQueryClient()
  const t = useT()
  const [msg, setMsg] = useState('')
  const { data } = useQuery({
    queryKey: ['company-load', companyId],
    queryFn: () => call<LoadState>(`/v1/companies/${companyId}/load`),
    staleTime: 30_000,
    refetchInterval: (query) => (open(query.state.data?.load) ? 5_000 : false),
  })
  // loading finished while the page was open: reload this company's data (not the whole cache)
  const was = useRef(false)
  useEffect(() => {
    const now = open(data?.load)
    if (was.current && !now) void invalidateCompany(qc, companyId, ['company-load'])
    was.current = now
  }, [data?.load, qc, companyId])
  if (!data?.eligible || (!data.missing.length && !open(data.load))) return null
  const start = async () => {
    setMsg('')
    try {
      await call(`/v1/companies/${companyId}/load`, 'POST')
      await qc.invalidateQueries({ queryKey: ['company-load', companyId] })
    } catch (e) {
      setMsg(t(`Could not start loading: ${(e as Error).message}. Try again in a minute.`, `Laden konnte nicht gestartet werden: ${(e as Error).message}. Bitte in einer Minute erneut versuchen.`))
    }
  }
  return (
    <section aria-label={t('Missing data', 'Fehlende Daten')} data-testid="company-load" className="mb-6 space-y-3 rounded-lg border border-info/40 bg-info-soft/40 p-4">
      {open(data.load) && data.load ? <LoadProgress load={data.load} /> : (
        <>
          <MissingList items={data.missing} title={data.load?.status === 'done' ? t('Still missing after the last load:', 'Nach dem letzten Laden fehlt noch:') : t('Missing for this company:', 'Für dieses Unternehmen fehlt:')} />
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" onClick={start}>{t('Load data', 'Daten laden')}</Button>
            <span className="text-sm text-muted-foreground" role="status">{msg || t('Looks for reports, prices and figures of this company. Takes about 5 to 20 minutes.', 'Sucht Berichte, Kurse und Kennzahlen dieses Unternehmens. Dauert etwa 5 bis 20 Minuten.')}</span>
          </div>
        </>
      )}
    </section>
  )
}
