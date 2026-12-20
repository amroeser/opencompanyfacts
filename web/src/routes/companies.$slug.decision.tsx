import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { CircleAlert, CircleCheck, Printer, Scale, Sparkles, TriangleAlert } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { ToggleGroup, ToggleGroupItem } from '#/components/ui/toggle-group'
import { useCompany } from '#/components/of/company-sections'
import { EmptyState } from '#/components/of/data'
import { ScoreBar, ScoreGauge, SentimentStrip, VarBacktestChart } from '#/components/of/dss-charts'
import {
  type Category, CATEGORIES, categoryLabel, type DecisionSupport, loadProfile, num, pct, type Profile, profileLabel, PROFILES, qd,
} from '#/lib/dss-api'
import { fixed } from '#/lib/format'
import { type T, tr, useT } from '#/lib/i18n'

type Search = { p?: Profile }

export const Route = createFileRoute('/companies/$slug/decision')({
  validateSearch: (s: Record<string, unknown>): Search => ({ p: PROFILES.includes(s.p as Profile) ? (s.p as Profile) : undefined }),
  head: () => ({ meta: [{ title: tr('Decision support · Open Company Facts', 'Entscheidungsunterstützung · Open Company Facts') }] }),
  component: DecisionTab,
})

const PRINT_CSS = `@media print {
  body * { visibility: hidden !important; }
  #dss-report, #dss-report * { visibility: visible !important; }
  #dss-report { position: absolute; inset: 0 auto auto 0; width: 100%; }
  #dss-report [data-print-hide] { display: none !important; }
  #dss-report section, #dss-report .dss-card { break-inside: avoid; }
}`

function DecisionTab() {
  const t = useT()
  const { slug, company } = useCompany()
  const search = Route.useSearch()
  const navigate = useNavigate({ from: '/companies/$slug/decision' })
  const [stored, setStored] = useState<Profile | null>(null)
  useEffect(() => setStored(loadProfile()), [])
  const profile: Profile = search.p ?? stored ?? 'neutral'
  const [llm, setLlm] = useState(false)
  const res = useQuery(qd.run(slug, profile, llm))
  const d = res.data

  return (
    <div id="dss-report" className="space-y-8">
      <style>{PRINT_CSS}</style>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div className="max-w-[70ch]">
          <h2 className="mt-1 font-display text-2xl font-semibold">{company?.name ?? slug}: {t('does the risk fit your profile?', 'passt das Risiko zu Ihrem Profil?')}</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {t('Six categories scored from 0 to 100 and weighted by your risk profile, after the four-layer system of Röser (2026).', 'Sechs Kategorien, bewertet von 0 bis 100 und gewichtet nach Ihrem Risikoprofil, nach dem Vier-Schichten-System von Röser (2026).')}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3" data-print-hide>
          <span className="text-sm text-muted-foreground" id="dss-profile-label">{t('Profile', 'Profil')}</span>
          <ToggleGroup type="single" variant="outline" size="sm" value={profile} aria-labelledby="dss-profile-label"
            onValueChange={(v) => v && navigate({ search: { p: v as Profile }, replace: true, resetScroll: false })}>
            {PROFILES.map((p) => <ToggleGroupItem key={p} value={p} aria-label={profileLabel(t)[p]}>{profileLabel(t)[p]}</ToggleGroupItem>)}
          </ToggleGroup>
          <Link to="/profile" className="text-sm text-link hover:underline">{stored ? t('Change questionnaire', 'Fragebogen ändern') : t('Take the questionnaire', 'Fragebogen ausfüllen')}</Link>
          <Button variant="outline" size="sm" onClick={() => window.print()} disabled={!d}><Printer aria-hidden="true" />{t('Print report', 'Bericht drucken')}</Button>
        </div>
      </header>
      <p className="hidden print:block text-sm">{t('Profile', 'Profil')}: {profileLabel(t)[profile]} · {t('generated', 'erstellt')} {d?.computed_at.slice(0, 16).replace('T', ' ')} UTC · Open Company Facts</p>
      <p className="flex items-center gap-2 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-sm" data-testid="dss-profile-chip">
        <Scale className="size-4 shrink-0" aria-hidden="true" />
        <span>
          {t('Your profile', 'Ihr Profil')}: <strong>{profileLabel(t)[profile]}</strong>{search.p ? t(' (from the link)', ' (aus dem Link)') : stored ? t(' (from your questionnaire)', ' (aus Ihrem Fragebogen)') : t(' (default, questionnaire not taken)', ' (Standard, Fragebogen nicht ausgefüllt)')}.
          {' '}{t('Teaching tool, not investment advice and not a MiFID II suitability assessment.', 'Lehrwerkzeug, keine Anlageberatung und keine Geeignetheitsprüfung nach MiFID II.')}
        </span>
      </p>

      {res.isPending ? (
        <div className="space-y-4" role="status" aria-label={t('Computing decision support', 'Entscheidungsunterstützung wird berechnet')}>
          <Skeleton className="h-40 w-full" />
          <div className="grid gap-4 md:grid-cols-3">{Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-40" />)}</div>
        </div>
      ) : res.isError || !d ? (
        <Card className="p-0"><EmptyState icon={<CircleAlert className="size-5" aria-hidden="true" />} title={t('Decision support could not be computed', 'Die Entscheidungsunterstützung konnte nicht berechnet werden')} body={t('The API did not answer or this company has too little data. Try again in a moment.', 'Die API hat nicht geantwortet oder für dieses Unternehmen liegen zu wenige Daten vor. Bitte gleich erneut versuchen.')} /></Card>
      ) : (
        <Report d={d} onLlm={() => setLlm(true)} llmRequested={llm} llmLoading={llm && res.isFetching} />
      )}
    </div>
  )
}

function Report({ d, onLlm, llmRequested, llmLoading }: { d: DecisionSupport; onLlm: () => void; llmRequested: boolean; llmLoading: boolean }) {
  const t = useT()
  const fit = d.risk_fit
  return (
    <>
      <section aria-labelledby="dss-summary" className="grid gap-6 lg:grid-cols-[18rem_1fr]">
        <h3 id="dss-summary" className="sr-only">{t('Summary', 'Zusammenfassung')}</h3>
        <Card className="dss-card items-center gap-2 p-5">
          <ScoreGauge score={d.total.score} band={d.total.band} label={t(`Total score, ${profileLabel(t)[d.profile].toLowerCase()} weights`, `Gesamtscore, Gewichte „${profileLabel(t)[d.profile]}“`)} />
          {d.total.note && <p className="text-center text-xs text-muted-foreground">{d.total.note}</p>}
        </Card>
        <Card className="dss-card gap-3 p-5">
          <p className={`flex items-start gap-2 font-medium ${fit.fits === false ? 'text-danger' : ''}`}>
            {fit.fits === true ? <CircleCheck className="mt-0.5 size-5 shrink-0 text-success" aria-hidden="true" />
              : fit.fits === false ? <TriangleAlert className="mt-0.5 size-5 shrink-0" aria-hidden="true" />
              : <CircleAlert className="mt-0.5 size-5 shrink-0" aria-hidden="true" />}
            <span>{fit.fits === true ? t('Risk fits your profile. ', 'Das Risiko passt zu Ihrem Profil. ') : fit.fits === false ? t('Risk exceeds your profile. ', 'Das Risiko übersteigt Ihr Profil. ') : t('Risk fit unknown. ', 'Passung des Risikos unbekannt. ')}{fit.text}</span>
          </p>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {CATEGORIES.filter((k) => d.categories[k]).map((k) => (
              <li key={k}><strong>{categoryLabel(t)[k]}</strong> {fixed(d.categories[k]!.score, 0)}/100 — {d.outputs[k].lines[0]?.text}</li>
            ))}
          </ul>
          {d.summary.available ? (
            <div className="rounded-md border bg-muted/40 p-3 text-sm">
              <p className="caps mb-1 flex items-center gap-1"><Sparkles className="size-3.5" aria-hidden="true" />{t('AI summary', 'KI-Zusammenfassung')} ({d.summary.model})</p>
              {d.summary.text!.split(/\n\n+/).map((para, i) => <p key={i} className="mt-1">{para}</p>)}
              <details className="mt-2 text-xs"><summary className="cursor-pointer text-link">{t('Evidence cited', 'Zitierte Belege')}</summary>
                <ol className="mt-1 space-y-1">{d.summary.citations?.map((c) => <li key={c.id}><span className="font-mono">[{c.id}]</span> {c.text} <span className="text-muted-foreground">({c.source})</span></li>)}</ol>
              </details>
            </div>
          ) : d.method.llm_available ? (
            <Button variant="outline" size="sm" className="justify-self-start" onClick={onLlm} disabled={llmLoading} data-print-hide>
              <Sparkles aria-hidden="true" />{llmLoading ? t('Writing summary…', 'Zusammenfassung wird geschrieben…') : t('Write an AI summary with citations', 'KI-Zusammenfassung mit Belegen schreiben')}
            </Button>
          ) : (
            <p className="text-xs text-muted-foreground">{llmRequested ? d.summary.reason : t('AI summary is off on this instance (no LLM key configured). The sentences above come from fixed rules.', 'Die KI-Zusammenfassung ist in dieser Instanz ausgeschaltet (kein LLM-Schlüssel eingerichtet). Die Sätze oben folgen festen Regeln.')}</p>
          )}
        </Card>
      </section>

      <section aria-labelledby="dss-cats">
        <h3 id="dss-cats" className="font-display text-lg font-semibold">{t('Scores by category', 'Scores nach Kategorie')}</h3>
        <div className="mt-3 grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {CATEGORIES.map((k) => <CategoryCard key={k} k={k} d={d} />)}
        </div>
      </section>

      <RiskSection d={d} />
      <HedgingSection d={d} />
      <SentimentSection d={d} />
      <MethodSection d={d} />
    </>
  )
}

function CategoryCard({ k, d }: { k: Category; d: DecisionSupport }) {
  const t = useT()
  const c = d.categories[k]
  const w = d.total.weights[k]
  return (
    <Card className="dss-card gap-3 p-4" data-testid={`dss-cat-${k}`}>
      <div className="flex items-baseline justify-between gap-2">
        <h4 className="font-medium">{categoryLabel(t)[k]}</h4>
        <span className="font-mono text-lg">{c ? fixed(c.score, 0) : '—'}</span>
      </div>
      <ScoreBar score={c?.score ?? null} label={t(`${categoryLabel(t)[k]} score`, `Score ${categoryLabel(t)[k]}`)} />
      <p className="text-xs text-muted-foreground">{c ? t(`weight ${fixed(w * 100, 0)}% (nominal ${fixed((d.total.nominal_weights?.[k] ?? 0) * 100, 0)}%)`, `Gewicht ${fixed(w * 100, 0)}% (nominell ${fixed((d.total.nominal_weights?.[k] ?? 0) * 100, 0)}%)`) : t('not scored: left out of the total', 'nicht bewertet: nicht im Gesamtscore')}{c?.note ? ` · ${c.note}` : ''}</p>
      <ul className="space-y-1 text-sm">
        {d.outputs[k].lines.slice(0, 4).map((l, i) => <li key={i}>{l.text}</li>)}
      </ul>
      {c && (
        <details className="text-xs">
          <summary className="cursor-pointer text-link">{t('Criteria', 'Kriterien')}</summary>
          <table className="mt-1 w-full">
            <tbody className="divide-y">
              {c.criteria.map((cr) => (
                <tr key={cr.name}><td className="py-1 pr-2">{cr.label ?? cr.name}</td><td className="py-1 text-right font-mono">{fmt(cr.value, t)}</td><td className="py-1 pl-2 text-right font-mono">{cr.points == null ? '—' : fixed(cr.points, 0)}</td></tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </Card>
  )
}

const fmt = (v: unknown, t: T) => (v == null ? '—' : typeof v === 'number' ? (Math.abs(v) < 2 ? fixed(v, 3) : fixed(v, 1)) : Array.isArray(v) ? v.join(', ') || t('none', 'keine') : String(v))

function RiskSection({ d }: { d: DecisionSupport }) {
  const t = useT()
  const r = d.data.risk
  return (
    <section aria-labelledby="dss-risk" className="space-y-3">
      <h3 id="dss-risk" className="font-display text-lg font-semibold">{t('Value-at-Risk (EGARCH) and backtest', 'Value-at-Risk (EGARCH) und Backtest')}</h3>
      {!r.available ? (
        <p className="text-sm text-muted-foreground">{t('Not available', 'Nicht verfügbar')}: {r.reason}. {t('Share prices come from an optional price provider that the operator of this instance switches on.', 'Aktienkurse stammen von einem optionalen Kursanbieter, den der Betreiber dieser Instanz einschaltet.')}</p>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            {[['VaR 95%', pct(r.egarch.var['0.95'], 2)], ['VaR 99%', pct(r.egarch.var['0.99'], 2)], ['VaR 99.9%', pct(r.egarch.var['0.999'], 2)], [t('Volatility (252 d)', 'Volatilität (252 T)'), pct(r.volatility.annual_rolling_252)],
              ['Sharpe', num(r.performance.full.sharpe)], ['Sortino', num(r.performance.full.sortino)], [t('Max drawdown', 'Max. Drawdown'), pct(r.performance.full.max_drawdown)], [t('Leverage effect γ', 'Leverage-Effekt γ'), num(r.egarch.params.gamma, 3)]].map(([k, v]) => (
              <div key={k} className="rounded-md border p-3"><dt className="text-xs text-muted-foreground">{k}</dt><dd className="font-mono text-base">{v}</dd></div>
            ))}
          </dl>
          <Card className="dss-card p-4"><VarBacktestChart series={r.backtest.series} /></Card>
          <div className="overflow-x-auto" role="region" aria-label={t('Backtest statistics', 'Backtest-Statistik')} tabIndex={0}>
            <table className="w-full min-w-[560px] text-sm">
              <caption className="sr-only">{t('Exceedances and tests per confidence level', 'Überschreitungen und Tests je Konfidenzniveau')}</caption>
              <thead className="bg-muted"><tr>
                <th scope="col" className="px-3 py-2 text-left">{t('Level', 'Niveau')}</th><th scope="col" className="px-3 py-2 text-right">{t('Expected', 'Erwartet')}</th>
                <th scope="col" className="px-3 py-2 text-right">EGARCH</th><th scope="col" className="px-3 py-2 text-right">Kupiec p</th><th scope="col" className="px-3 py-2 text-right">Christoffersen p (cc)</th>
                <th scope="col" className="px-3 py-2 text-right">{t('Parametric', 'Parametrisch')}</th><th scope="col" className="px-3 py-2 text-right">Kupiec p</th>
              </tr></thead>
              <tbody className="divide-y font-mono">
                {Object.entries(r.backtest.levels).map(([lv, b]) => (
                  <tr key={lv}><td className="px-3 py-2">{fixed(Number(lv) * 100, 1)}%</td><td className="px-3 py-2 text-right">{fixed(b.expected, 1)}</td>
                    <td className="px-3 py-2 text-right">{b.egarch.exceedances}</td><td className="px-3 py-2 text-right">{fixed(b.egarch.kupiec.p_value, 2)}</td><td className="px-3 py-2 text-right">{fixed(b.egarch.christoffersen.p_cc, 2)}</td>
                    <td className="px-3 py-2 text-right">{b.parametric.exceedances}</td><td className="px-3 py-2 text-right">{fixed(b.parametric.kupiec.p_value, 2)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-muted-foreground">{t(`A p-value below 0.05 rejects the model at that level (too many or clustered exceedances). Prices ${r.from} to ${r.to}, ${r.observations} daily returns.`, `Ein p-Wert unter 0,05 verwirft das Modell auf diesem Niveau (zu viele oder gehäufte Überschreitungen). Kurse ${r.from} bis ${r.to}, ${r.observations} Tagesrenditen.`)}</p>
        </>
      )}
    </section>
  )
}

function HedgingSection({ d }: { d: DecisionSupport }) {
  const t = useT()
  const h = d.data.hedging
  const reg = h.regression
  return (
    <section aria-labelledby="dss-hedge" className="space-y-3">
      <h3 id="dss-hedge" className="font-display text-lg font-semibold">{t('Hedging coverage: commodities and currencies', 'Absicherung: Rohstoffe und Währungen')}</h3>
      <p className="max-w-[80ch] text-sm text-muted-foreground">{h.caveat}</p>
      {reg.available && reg.univariate ? (
        <div className="overflow-x-auto" role="region" aria-label={t('Regression results', 'Regressionsergebnisse')} tabIndex={0}>
          <table className="w-full min-w-[560px] text-sm">
            <caption className="sr-only">{t(`Correlation of monthly share returns with risk factors, ${reg.months} months`, `Korrelation der monatlichen Aktienrenditen mit Risikofaktoren, ${reg.months} Monate`)}</caption>
            <thead className="bg-muted"><tr>
              <th scope="col" className="px-3 py-2 text-left">{t('Factor', 'Faktor')}</th><th scope="col" className="px-3 py-2 text-right">Pearson r</th><th scope="col" className="px-3 py-2 text-right">p</th>
              <th scope="col" className="px-3 py-2 text-right">Beta</th><th scope="col" className="px-3 py-2 text-right">{t('Beta (multiple)', 'Beta (multipel)')}</th><th scope="col" className="px-3 py-2 text-left">{t('Assessment', 'Einschätzung')}</th>
            </tr></thead>
            <tbody className="divide-y">
              {Object.entries(reg.univariate).map(([k, u]) => (
                <tr key={k}>
                  <td className="px-3 py-2">{h.factors?.[k] ?? k}</td><td className="px-3 py-2 text-right font-mono">{fixed(u.pearson_r, 2)}</td>
                  <td className="px-3 py-2 text-right font-mono">{fixed(u.p_value, 3)}</td><td className="px-3 py-2 text-right font-mono">{fixed(u.beta, 2)}</td>
                  <td className="px-3 py-2 text-right font-mono">{reg.multiple?.factors[k] ? fixed(reg.multiple.factors[k].beta, 2) : null}</td>
                  <td className="px-3 py-2">{reg.flags?.[k] ? <span className="inline-flex items-center gap-1 text-danger"><TriangleAlert className="size-4" aria-hidden="true" />{t('possibly uncovered', 'möglicherweise ungesichert')}</span> : t('no significant link', 'kein signifikanter Zusammenhang')}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-1 text-xs text-muted-foreground">{t(`Monthly log returns ${reg.from} to ${reg.to}; multiple regression R² ${reg.multiple ? fixed(reg.multiple.r_squared, 2) : ''}.`, `Monatliche Log-Renditen ${reg.from} bis ${reg.to}; multiple Regression R² ${reg.multiple ? fixed(reg.multiple.r_squared, 2) : ''}.`)} {h.factor_basis === 'report' ? t('Factors from the annual report.', 'Faktoren aus dem Geschäftsbericht.') : t('Factors from industry defaults.', 'Faktoren aus Branchenvorgaben.')} {t('Sources', 'Quellen')}: {h.sources?.commodities}; {h.sources?.fx}.</p>
        </div>
      ) : (
        <p className="text-sm">{t('Regression not run', 'Regression nicht gerechnet')}: {reg.reason}.</p>
      )}
      {h.exposures.quotes.length > 0 && h.report && (
        <div>
          <h4 className="font-medium">{t(`What the ${h.report.fiscal_year} annual report says`, `Was der Geschäftsbericht ${h.report.fiscal_year} sagt`)}</h4>
          <ul className="mt-2 space-y-2">
            {h.exposures.quotes.slice(0, 5).map((qt) => (
              <li key={qt.chunk_id} className="rounded-md border p-3 text-sm">
                <blockquote className="italic">{qt.text}</blockquote>
                <p className="mt-1 text-xs text-muted-foreground">
                  <Link to="/filings/$id" params={{ id: qt.filing_id }} className="text-link hover:underline">{h.report!.title}</Link>
                  {qt.page != null && `, ${t('page', 'Seite')} ${qt.page}`} · {t('mentions', 'nennt')} {qt.factors.join(', ')}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
      {h.note && <p className="text-sm text-muted-foreground">{h.note}</p>}
    </section>
  )
}

function SentimentSection({ d }: { d: DecisionSupport }) {
  const t = useT()
  const s = d.data.sentiment
  return (
    <section aria-labelledby="dss-sent" className="space-y-3">
      <h3 id="dss-sent" className="font-display text-lg font-semibold">{t(`Sentiment, last ${s.window_days} days`, `Stimmung, letzte ${s.window_days} Tage`)}</h3>
      {s.combined.n === 0 ? (
        <p className="text-sm text-muted-foreground">{s.note} {t('Headlines come from the news feeds of this instance (titles only).', 'Die Schlagzeilen stammen aus den Nachrichten-Feeds dieser Instanz (nur Titel).')}</p>
      ) : (
        <>
          <SentimentStrip items={s.items} score={s.combined.score} />
          <ul className="space-y-1 text-sm">
            {s.items.slice(0, 8).map((it, i) => (
              <li key={i} className="flex gap-2"><span className="w-12 shrink-0 font-mono text-xs">{it.score >= 0 ? '+' : ''}{fixed(it.score, 2)}</span>
                {it.url ? <a href={it.url} rel="noopener noreferrer nofollow" target="_blank" className="hover:text-link">{it.title}</a> : it.title}
                <span className="shrink-0 text-xs text-muted-foreground">{it.source}</span></li>
            ))}
          </ul>
        </>
      )}
      <p className="text-xs text-muted-foreground">{t('Model', 'Modell')}: {s.provider === 'finbert' ? t('FinBERT (ProsusAI, CC BY-NC-SA 4.0, enabled by the operator)', 'FinBERT (ProsusAI, CC BY-NC-SA 4.0, vom Betreiber eingeschaltet)') : t('Open Company Facts headline lexicon', 'Schlagzeilen-Lexikon von Open Company Facts')}; {t('newer headlines weigh more (half-life 3 days).', 'neuere Schlagzeilen wiegen mehr (Halbwertszeit 3 Tage).')}{s.social_enabled ? t(' Includes Reddit post titles.', ' Einschließlich Titeln von Reddit-Beiträgen.') : ''}</p>
    </section>
  )
}

function MethodSection({ d }: { d: DecisionSupport }) {
  const t = useT()
  return (
    <section aria-labelledby="dss-method" className="space-y-2 text-sm">
      <h3 id="dss-method" className="font-display text-lg font-semibold">{t('Method and sources', 'Methode und Quellen')}</h3>
      <p>{t('Method', 'Methode')}: {d.method.citation} {t("The dissertation's four layers (input, data analysis, scoring, output) are rebuilt on open data: filings and standardised financials of this instance, World Bank commodity prices, ECB exchange rates and an optional price provider.",
        'Die vier Schichten der Dissertation (Eingabe, Datenanalyse, Bewertung, Ausgabe) sind mit offenen Daten nachgebaut: Berichte und standardisierte Finanzdaten dieser Instanz, Rohstoffpreise der Weltbank, EZB-Wechselkurse und ein optionaler Kursanbieter.')}</p>
      <div className="overflow-x-auto" role="region" aria-label={t('Category weights by profile', 'Kategoriegewichte nach Profil')} tabIndex={0}>
        <table className="w-full min-w-[520px] text-xs">
          <caption className="caption-top py-1 text-left text-muted-foreground">{t('Nominal category weights by profile (categories without data are left out and the rest rescaled)', 'Nominelle Kategoriegewichte nach Profil (Kategorien ohne Daten entfallen, die übrigen werden neu skaliert)')}</caption>
          <thead className="bg-muted"><tr><th scope="col" className="px-2 py-1 text-left">{t('Profile', 'Profil')}</th>{CATEGORIES.map((k) => <th key={k} scope="col" className="px-2 py-1 text-right">{categoryLabel(t)[k]}</th>)}</tr></thead>
          <tbody className="divide-y font-mono">
            {PROFILES.map((p) => <tr key={p} className={p === d.profile ? 'bg-accent' : ''}><td className="px-2 py-1 font-sans">{profileLabel(t)[p]}</td>{CATEGORIES.map((k) => <td key={k} className="px-2 py-1 text-right">{fixed(d.method.weights[p][k] * 100, 0)}%</td>)}</tr>)}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-muted-foreground">{t('Risk-free rate for Sharpe/Sortino', 'Risikoloser Zins für Sharpe/Sortino')}: {pct(d.method.risk_free.rate, 2)} ({d.method.risk_free.source ?? t('none', 'keine')}{d.method.risk_free.as_of ? `, ${d.method.risk_free.as_of}` : ''}). {d.disclaimer}</p>
    </section>
  )
}
