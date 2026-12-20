/* Overview tile: the company's consensus surprises of the last periods (consensus dated before the report against the
 * figure that report first published) and the outcome of its own signals. Backend: GET /v1/companies/{key}/accuracy. */
import { useQuery } from '@tanstack/react-query'
import { Link } from '@tanstack/react-router'
import { ArrowRight } from 'lucide-react'

import { OverviewCard } from '#/components/of/company-overview'
import { fmtSigned, qa, type Surprise } from '#/lib/accuracy-api'
import { numLocale, type T, useT } from '#/lib/i18n'

function amount(v: number | null, metric: string, t: T): string {
  if (v == null) return '—'
  const perShare = metric === 'eps' || metric === 'dps'
  const a = Math.abs(v)
  const f = (x: number, d: number) => x.toLocaleString(numLocale(), { maximumFractionDigits: d })
  if (!perShare && a >= 1e9) return `${f(v / 1e9, 2)} ${t('bn', 'Mrd.')}`
  if (!perShare && a >= 1e6) return `${f(v / 1e6, 0)} ${t('m', 'Mio.')}`
  return f(v, 2)
}

const DIRECTION = (t: T): Record<Surprise['direction'], string> => ({
  beat: t('beat', 'übertroffen'), miss: t('missed', 'verfehlt'), inline: t('in line', 'im Rahmen'), above: t('above', 'darüber'), below: t('below', 'darunter'),
})

export function AccuracyCard({ companyId }: { companyId: string }) {
  const t = useT()
  const q = useQuery({ ...qa.company(companyId), retry: false })
  const d = q.data
  if (!d) return null
  const s = d.consensus.surprises
  const sig = d.signals.summary
  if (s.length === 0 && d.consensus.pending.length === 0 && sig.yes + sig.no + sig.open + sig.void === 0) return null
  const dir = DIRECTION(t)
  return (
    <OverviewCard id="h-accuracy" title={t('Consensus surprises', 'Konsens-Überraschungen')}
      action={<Link to="/accuracy" className="inline-flex items-center gap-1 text-sm text-link hover:underline">{t('Track record', 'Treffsicherheit')} <ArrowRight className="size-3.5" aria-hidden="true" /></Link>}>
      {s.length === 0 ? (
        <p className="p-4 text-sm text-muted-foreground">
          {d.consensus.pending.length
            ? t(`No reported period to compare yet; ${d.consensus.pending.length} consensus value(s) wait for the report.`,
              `Noch kein berichteter Zeitraum zum Vergleich; ${d.consensus.pending.length} Konsenswert(e) warten auf den Bericht.`)
            : t('No consensus before a report in this instance.', 'In dieser Instanz kein Konsens vor einem Bericht.')}
        </p>
      ) : (
        <ul className="divide-y">
          {s.slice(0, 8).map((x) => (
            <li key={`${x.metric}-${x.fiscal_year}-${x.period}`} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-4 py-2.5">
              <div className="min-w-0">
                <span className="font-medium">{x.metric_label}</span>
                <span className="ml-2 font-mono text-xs text-muted-foreground">{x.period === 'FY' ? `FY${x.fiscal_year}` : `${x.period} ${x.fiscal_year}`}</span>
                <p className="text-xs text-muted-foreground">
                  {t(`consensus ${amount(x.consensus, x.metric, t)}, reported ${amount(x.actual, x.metric, t)}`,
                    `Konsens ${amount(x.consensus, x.metric, t)}, berichtet ${amount(x.actual, x.metric, t)}`)}{x.currency ? ` ${x.currency}` : ''}
                </p>
              </div>
              <span className="font-mono text-sm" title={dir[x.direction]}>
                {fmtSigned(x.surprise_pct)} <span className="text-xs text-muted-foreground">{dir[x.direction]}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
      {sig.yes + sig.no + sig.open > 0 && (
        <p className="border-t px-4 py-2.5 text-xs text-muted-foreground">
          {t(`Own signals for this share: ${sig.yes} right, ${sig.no} wrong, ${sig.open} open${sig.void ? `, ${sig.void} void` : ''}.`,
            `Eigene Signale zu dieser Aktie: ${sig.yes} richtig, ${sig.no} falsch, ${sig.open} offen${sig.void ? `, ${sig.void} ungültig` : ''}.`)}
        </p>
      )}
    </OverviewCard>
  )
}
