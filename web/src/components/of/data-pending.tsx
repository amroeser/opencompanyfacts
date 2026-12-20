/**
 * Explains missing figures for a company whose XBRL report is still in the extraction queue, moves its jobs to the
 * front of the queue on visit, and refreshes the page's data once the figures exist (polls while waiting).
 */
import { type QueryClient, useQuery, useQueryClient } from '@tanstack/react-query'
import { Hourglass, TriangleAlert } from 'lucide-react'
import { useEffect, useRef } from 'react'

import { API_URL } from '#/lib/api'
import { numLocale, useT, apiFetch } from '#/lib/i18n'

export interface DataStatus {
  company_id: string
  state: 'ready' | 'running' | 'queued' | 'failed' | 'not_queued' | 'none'
  has_financials: boolean
  has_text: boolean
  xbrl_filings: { esef: number; sec: number }
  jobs: Record<'extract_facts' | 'fetch_text', { queued: number; running: number; done: number; failed: number; dead: number; position: number | null; retry_at: string | null; errors: string[] }>
  explain: string
  bumped?: number
}

async function call(path: string, method: 'GET' | 'POST' = 'GET'): Promise<DataStatus> {
  const res = await apiFetch(`${API_URL}${path}`, { method })
  if (!res.ok) throw new Error(String(res.status))
  return res.json() as Promise<DataStatus>
}

/**
 * Refetches only the queries of one company: keys that contain its id, or one of the slugs/LEIs under which its
 * company record is cached (some endpoints are keyed by slug). `skip` names key prefixes to leave alone.
 * Client-only (called from effects), so the module-level map holds no request state on the server.
 */
const lastInvalidated = new Map<string, number>()
export function invalidateCompany(qc: QueryClient, companyId: string, skip: readonly string[] = []) {
  // several mounted notices (overview + tab) see the same transition: refetch once
  const now = Date.now()
  if (now - (lastInvalidated.get(companyId) ?? 0) < 2_000) return Promise.resolve()
  lastInvalidated.set(companyId, now)
  const keys = new Set<unknown>([companyId])
  for (const [key, data] of qc.getQueriesData<{ id?: string; slug?: string; lei?: string | null }>({ queryKey: ['company'] })) {
    if (data?.id !== companyId) continue
    keys.add(key[1])
    if (data.slug) keys.add(data.slug)
    if (data.lei) keys.add(data.lei)
  }
  return qc.invalidateQueries({
    predicate: (x) => !skip.includes(String(x.queryKey[0])) && x.queryKey.some((k) => keys.has(k)),
  })
}

export function useDataStatus(companyId: string | undefined) {
  const qc = useQueryClient()
  const bumped = useRef<string | null>(null)
  const q = useQuery({
    queryKey: ['data-status', companyId],
    queryFn: () => call(`/v1/companies/${companyId}/data-status`),
    enabled: !!companyId,
    staleTime: 5_000,
    refetchInterval: (query) => {
      const s = query.state.data?.state
      return s === 'queued' || s === 'running' ? 15_000 : false
    },
  })
  // first visit: move this company's waiting jobs to the front of the queue (server rate-limits to once a minute)
  useEffect(() => {
    const s = q.data?.state
    if (!companyId || bumped.current === companyId || !(s === 'queued' || s === 'failed')) return
    bumped.current = companyId
    call(`/v1/companies/${companyId}/data-status/prioritise`, 'POST')
      .then((d) => qc.setQueryData(['data-status', companyId], d))
      .catch(() => undefined)
  }, [companyId, q.data?.state, qc])
  // figures arrived: reload this company's data (not the whole cache)
  const prev = useRef<string | undefined>(undefined)
  useEffect(() => {
    const s = q.data?.state
    if (companyId && prev.current && prev.current !== 'ready' && s === 'ready') void invalidateCompany(qc, companyId, ['data-status'])
    prev.current = s
  }, [q.data?.state, qc, companyId])
  return q
}

/** Renders nothing when figures exist or no XBRL filing is known; otherwise a status note with queue position. */
export function DataPendingNotice({ companyId, what: whatProp }: { companyId: string | undefined; what?: string }) {
  const t = useT()
  const what = whatProp ?? t('figures', 'die Kennzahlen')
  const { data } = useDataStatus(companyId)
  if (!data || data.state === 'ready' || data.state === 'none') return null
  const fx = data.jobs.extract_facts
  const failed = data.state === 'failed'
  const Icon = failed ? TriangleAlert : Hourglass
  const detail =
    data.state === 'running' ? t('Extraction is running now; this page updates by itself.', 'Die Auslesung läuft gerade; diese Seite aktualisiert sich von selbst.')
      : data.state === 'queued' ? t(
        `Position ${fx.position?.toLocaleString(numLocale()) ?? '?'} in the extraction queue${fx.failed ? ` (retry after an error at ${fx.retry_at?.slice(11, 16)} UTC)` : ''}. Opening this page moved it forward; it updates by itself.`,
        `Platz ${fx.position?.toLocaleString(numLocale()) ?? '?'} in der Warteschlange${fx.failed ? ` (neuer Versuch nach einem Fehler um ${fx.retry_at?.slice(11, 16)} UTC)` : ''}. Der Aufruf dieser Seite hat den Auftrag vorgezogen; sie aktualisiert sich von selbst.`)
        : failed ? t(`Last error: ${fx.errors[0] ?? 'unknown'}.`, `Letzter Fehler: ${fx.errors[0] ?? 'unbekannt'}.`)
          : t('An operator can schedule it with `python -m app.ingest_fxo_all` or `python -m app.ingest_edgar facts`.', 'Ein Betreiber kann sie mit `python -m app.ingest_fxo_all` oder `python -m app.ingest_edgar facts` einplanen.')
  return (
    <div role="status" aria-live="polite" data-testid="data-pending" data-state={data.state}
      className={`flex gap-3 rounded-lg border p-4 text-sm ${failed ? 'border-danger/40' : 'border-info/40 bg-info-soft/40'}`}>
      <Icon className={`mt-0.5 size-4 shrink-0 ${failed ? 'text-danger' : 'text-info'}`} aria-hidden="true" />
      <div>
        <p className="font-medium">
          {failed
            ? t(`The XBRL report could not be processed, so ${what} are missing.`, `Der XBRL-Bericht konnte nicht verarbeitet werden, daher fehlen ${what}.`)
            : t(`${what[0].toUpperCase()}${what.slice(1)} are on the way.`, `${what[0].toUpperCase()}${what.slice(1)} folgen in Kürze.`)}
        </p>
        <p className="mt-1 text-muted-foreground">{data.explain} {detail}</p>
      </div>
    </div>
  )
}
