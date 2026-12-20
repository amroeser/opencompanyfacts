/** The industry trend report (PDF) for one trend radar scope and year: POST /v1/trends/report-pdf, followed in the background
 *  like the company and fund reports. Server: app/report_pdf/trends.py */
import { useState } from 'react'

import { API_URL } from '#/lib/api'
import { ReportList, trackReport, useReports } from '#/lib/background-reports'
import { tr, useLang, useT, apiFetch } from '#/lib/i18n'

type Lang = 'de' | 'en'

async function startTrendReport(scope: string, year: number | null, language: Lang, theme?: number): Promise<{ id: string; year: number }> {
  const res = await apiFetch(`${API_URL}/v1/trends/report-pdf`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ scope, year, language, theme }),
  })
  if (!res.ok) throw new Error(res.status === 404 ? tr('There is no trend radar for this industry and year.', 'Für diese Branche und dieses Jahr gibt es kein Trendradar.') : res.status === 429 ? tr('Too many reports are waiting; try again in a minute.', 'Zu viele Berichte in der Warteschlange; bitte in einer Minute erneut versuchen.') : tr('The report could not be started. Try again in a minute.', 'Der Bericht konnte nicht gestartet werden. Bitte in einer Minute erneut versuchen.'))
  return res.json() as Promise<{ id: string; year: number }>
}

/** With theme: the topic profile (a few pages on one topic) instead of the whole report. */
export function TrendReportButton({ scope, year, name, theme, compact = false }: { scope: string; year: number | null; name: string; theme?: { id: number; label: string }; compact?: boolean }) {
  const t = useT()
  const [siteLang] = useLang()
  const [lang, setLang] = useState<'de' | 'en'>(siteLang)   // the report's language: the site language unless picked here (picking does not switch the site)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const subject = `trends:${scope}:${year ?? 'latest'}${theme ? `:${theme.id}` : ''}`
  const what = theme ? t('Topic profile', 'Themensteckbrief') : t('Trend report', 'Trendbericht')
  const langId = `trend-report-lang-${theme?.id ?? 'all'}`
  const { running } = useReports(subject)
  const start = async () => {
    setErr(null)
    setBusy(true)
    try {
      const j = await startTrendReport(scope, year, lang, theme?.id)
      trackReport({ id: j.id, label: `${what} ${theme ? `${theme.label} · ` : ''}${name} FY${j.year} (${lang === 'de' ? 'Deutsch' : 'English'})`, subject })
    } catch (e) {
      setErr((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <label className="sr-only" htmlFor={langId}>{t('Report language', 'Sprache des Berichts')}</label>
      <select id={langId} value={lang} onChange={(e) => setLang(e.target.value as Lang)} className={`${compact ? 'h-8 text-xs' : 'h-9'} rounded-md border border-input bg-background px-2 text-foreground`}>
        <option value="de">Deutsch</option><option value="en">English</option>
      </select>
      <button type="button" onClick={start} disabled={busy}
        className={`${compact ? 'h-8 border px-2.5 text-xs hover:bg-muted' : 'h-9 bg-primary px-3 text-primary-foreground hover:bg-primary/90'} rounded-md font-medium transition-colors disabled:opacity-60`}>
        {busy ? t('Starting…', 'Wird gestartet …') : running.length ? (theme ? t('Make another topic profile', 'Weiteren Themensteckbrief erstellen') : t('Make another trend report', 'Weiteren Trendbericht erstellen')) : `${what} (PDF)`}
      </button>
      {err ? <span role="alert" className="basis-full text-destructive">{err}</span> : null}
      <div className="basis-full"><ReportList subject={subject} /></div>
    </div>
  )
}
