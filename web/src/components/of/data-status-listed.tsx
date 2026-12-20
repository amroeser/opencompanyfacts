/** Data status: what each listed German company is missing, why, and which job fetches it (checked every day). */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { useState } from 'react'

import { Skeleton } from '#/components/ui/skeleton'
import { API_URL } from '#/lib/api'
import { useT, apiFetch } from '#/lib/i18n'

interface Item { key: string; label: string; why: string | null; job: string; when: string; advisory: boolean }
interface Listed {
  checked_at: string | null
  companies: number
  complete: number
  counts: Record<string, { label: string; advisory: boolean; companies: number }>
  items: { slug: string; name: string; indices: string | null; complete: boolean; load: string | null; missing: Item[] }[]
}

export function DataStatusTable() {
  const t = useT()
  const [only, setOnly] = useState('')
  const st = useQuery({
    queryKey: ['data-status-listed', only],
    queryFn: async () => {
      const res = await apiFetch(`${API_URL}/v1/data-status/listed${only ? `?missing=${only}` : ''}`)
      if (!res.ok) throw new Error(String(res.status))
      return res.json() as Promise<Listed>
    },
    staleTime: 60_000,
  })
  if (st.isPending) return <div role="status" aria-label={t('Loading data status', 'Datenstand wird geladen')}><Skeleton className="h-40" /></div>
  if (st.isError) return <p role="alert">{t('The data status could not be loaded.', 'Der Datenstand konnte nicht geladen werden.')}</p>
  const d = st.data
  if (!d.companies) return <p className="text-muted-foreground">{t('The daily check has not run yet.', 'Die tägliche Prüfung ist noch nicht gelaufen.')}</p>
  return (
    <div className="space-y-4" data-testid="data-status">
      <p>
        {t(`${d.complete} of ${d.companies} companies listed in Germany have all important data. Checked ${d.checked_at?.slice(0, 16).replace('T', ' ')} UTC.`, `${d.complete} von ${d.companies} in Deutschland börsennotierten Unternehmen haben alle wichtigen Daten. Geprüft ${d.checked_at?.slice(0, 16).replace('T', ' ')} UTC.`)}
      </p>
      <label className="flex flex-wrap items-center gap-2 text-sm">
        {t('Show companies without', 'Unternehmen zeigen ohne')}
        <select className="h-9 rounded-md border bg-background px-2" value={only} onChange={(e) => setOnly(e.target.value)}>
          <option value="">{t('anything (all companies)', 'Einschränkung (alle Unternehmen)')}</option>
          {Object.entries(d.counts).map(([k, c]) => <option key={k} value={k}>{c.label} ({c.companies}{c.advisory ? t(', optional', ', optional') : ''})</option>)}
        </select>
      </label>
      <div className="overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label={t('Companies and missing data, scrolls sideways', 'Unternehmen und fehlende Daten, seitlich scrollbar')}>
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">{t('Missing data per listed company, with the reason and the job that fetches it', 'Fehlende Daten je börsennotiertem Unternehmen, mit Grund und dem Job, der sie lädt')}</caption>
          <thead className="bg-muted">
            <tr>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Company', 'Unternehmen')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Missing, and why', 'Was fehlt und warum')}</th>
              <th scope="col" className="caps px-4 py-3 text-left font-medium">{t('Last load', 'Zuletzt geladen')}</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {d.items.map((c) => (
              <tr key={c.slug} className="align-top">
                <th scope="row" className="px-4 py-3 text-left font-medium">
                  <Link to="/companies/$slug" params={{ slug: c.slug }} className="text-link hover:underline">{c.name}</Link>
                  {c.indices && <span className="block text-xs font-normal text-muted-foreground">{c.indices}</span>}
                </th>
                <td className="px-4 py-3">
                  {c.missing.length === 0 ? t('nothing', 'nichts') : (
                    <ul className="space-y-1">
                      {c.missing.map((m) => (
                        <li key={m.key} className={m.advisory ? 'text-muted-foreground' : ''}>
                          <span className="font-medium">{m.label}</span>{m.advisory ? t(' (optional)', ' (optional)') : ''}: {m.why} <span className="text-xs text-muted-foreground">[{m.job}, {m.when}]</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
                <td className="px-4 py-3">{c.load ?? t('never', 'nie')}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}