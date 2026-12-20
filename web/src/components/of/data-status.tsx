/* Data > Data status: sources closed by robots.txt (daily check) and how fresh SEC filings are. */
import { useQuery } from '@tanstack/react-query'
import { CircleCheck, Database } from 'lucide-react'

import { EmptyState } from '#/components/of/data'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { API_URL } from '#/lib/api'
import { type T, useT, numLocale, apiFetch } from '#/lib/i18n'

type Check = { host: string; path: string; job: string; gives: string; alternative: string | null; replaced: boolean; state_since: string }
type Delay = { n: number; median_min: number; p90_min: number }
type Status = {
  checked_at: string | null
  stale: boolean
  counts: Record<string, number>
  blocked: Check[]
  unreachable: Check[]
  stopped_requests: { host: string; path: string; job: string; runs: number; last_at: string }[]
  edgar: { polled_at: string | null; newest_filing_at: string | null; index_day: string | null; feed_errors: number; pending: number; delays: Record<string, Delay> }
}

const when = (s: string | null, t: T) => (s ? new Date(s).toLocaleString(numLocale(), { dateStyle: 'medium', timeStyle: 'short' }) : t('not yet', 'noch nicht'))
const span = (m: number) => (m < 120 ? `${Math.round(m)} min` : `${Math.round(m / 60)} h`)
const way = (t: T): Record<string, string> => ({ feed: t('SEC feed', 'SEC-Feed'), submissions: t('Company list', 'Unternehmensliste'), index: t('Daily index', 'Tagesindex') })

export function DataStatus() {
  const t = useT()
  const q = useQuery<Status>({
    queryKey: ['data-status-sources'],
    queryFn: async () => {
      const r = await apiFetch(`${API_URL}/v1/data-status/sources`)
      if (!r.ok) throw new Error(String(r.status))
      return r.json()
    },
  })
  if (q.isPending) return <div role="status" aria-label={t('Loading data status', 'Datenstatus wird geladen')} className="space-y-3"><Skeleton className="h-14" /><Skeleton className="h-14" /></div>
  if (q.isError) {
    return (
      <Card className="p-0 shadow-none">
        <EmptyState icon={<Database className="size-5" aria-hidden="true" />} title={t('The data status could not be loaded', 'Der Datenstatus konnte nicht geladen werden')} body={t('Please try again in a moment.', 'Bitte versuchen Sie es gleich noch einmal.')} />
      </Card>
    )
  }
  const d = q.data
  const open = d.blocked.filter((b) => !b.replaced)
  return (
    <div className="space-y-10">
      <section aria-labelledby="ds-closed">
        <h2 id="ds-closed" className="text-lg font-semibold">{t('Closed sources', 'Gesperrte Quellen')}</h2>
        <p className="mt-1 max-w-[65ch] text-sm text-muted-foreground">
          {t('We ask every source once a day whether programs may read it (robots.txt). What is closed is not read. Last check: ', 'Wir fragen jede Quelle einmal täglich, ob Programme sie lesen dürfen (robots.txt). Was gesperrt ist, wird nicht gelesen. Letzte Prüfung: ')}{when(d.checked_at, t)}
          {d.checked_at && d.stale ? t(' (too long ago)', ' (zu lange her)') : ''}.
        </p>
        {d.checked_at && open.length === 0 && (
          <p className="mt-3 flex items-center gap-2 text-sm"><CircleCheck className="size-4" aria-hidden="true" />{t('No source in use is closed.', 'Keine genutzte Quelle ist gesperrt.')}</p>
        )}
        {d.blocked.length + d.unreachable.length > 0 && (
          <Rows head={[t('Source', 'Quelle'), t('What is missing', 'Was fehlt'), t('Job', 'Auftrag'), t('Since', 'Seit'), t('Instead', 'Ersatz')]} rows={[
            ...d.blocked.map((b) => [b.host + b.path, b.gives, b.job, when(b.state_since, t), b.replaced ? t(`Replaced: ${b.alternative}`, `Ersetzt: ${b.alternative}`) : (b.alternative ?? t('No replacement yet', 'Noch kein Ersatz'))]),
            ...d.unreachable.map((b) => [b.host + b.path, b.gives, b.job, when(b.state_since, t), t('robots.txt does not answer; tried again tomorrow', 'robots.txt antwortet nicht; neuer Versuch morgen')]),
          ]} />
        )}
      </section>
      {d.stopped_requests.length > 0 && (
        <section aria-labelledby="ds-stopped">
          <h2 id="ds-stopped" className="text-lg font-semibold">{t('Requests stopped in the last 7 days', 'Gestoppte Abrufe der letzten 7 Tage')}</h2>
          <Rows head={[t('Address', 'Adresse'), t('Job', 'Auftrag'), t('Runs', 'Läufe'), t('Last', 'Zuletzt')]} rows={d.stopped_requests.map((s) => [s.host + s.path, s.job, String(s.runs), when(s.last_at, t)])} />
        </section>
      )}
      <section aria-labelledby="ds-sec">
        <h2 id="ds-sec" className="text-lg font-semibold">{t('New SEC filings', 'Neue SEC-Einreichungen')}</h2>
        <p className="mt-1 max-w-[65ch] text-sm text-muted-foreground">
          {t('Last asked: ', 'Zuletzt abgefragt: ')}{when(d.edgar.polled_at, t)}{t('. Newest filing in the feed: ', '. Neueste Einreichung im Feed: ')}{when(d.edgar.newest_filing_at, t)}{t('. Daily index read up to ', '. Tagesindex gelesen bis ')}{d.edgar.index_day ?? t('not yet', 'noch nicht')}.
          {d.edgar.feed_errors > 0 ? t(` The feed did not answer ${d.edgar.feed_errors} times in a row.`, ` Der Feed hat ${d.edgar.feed_errors}-mal in Folge nicht geantwortet.`) : ''}
          {d.edgar.pending > 0 ? t(` Waiting: ${d.edgar.pending}.`, ` Wartend: ${d.edgar.pending}.`) : ''}
        </p>
        {Object.keys(d.edgar.delays).length > 0 && (
          <Rows head={[t('Way', 'Weg'), t('Filings measured', 'Gemessene Einreichungen'), t('Half arrive within', 'Die Hälfte kommt binnen'), t('Nine of ten within', 'Neun von zehn binnen')]}
            rows={Object.entries(d.edgar.delays).map(([k, v]) => [way(t)[k] ?? k, String(v.n), span(v.median_min), span(v.p90_min)])} />
        )}
      </section>
    </div>
  )
}

function Rows({ head, rows }: { head: string[]; rows: string[][] }) {
  return (
    <div className="mt-3 overflow-x-auto" tabIndex={0} role="group" aria-label={head[0]}>
      <table className="w-full text-sm">
        <thead><tr className="border-b text-left">{head.map((h) => <th key={h} scope="col" className="py-2 pr-4 font-medium">{h}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.join('|')} className="border-b align-top">{r.map((c, i) => <td key={head[i]} className="py-2 pr-4 break-words">{c}</td>)}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}