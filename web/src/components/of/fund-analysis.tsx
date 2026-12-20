/** The fund over time (GET /v1/funds/{id}/analysis) and the PDF fund report. Server: app/funds/analysis.py, app/report_pdf/fund.py */
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useSearch } from '@tanstack/react-router'
import { useState } from 'react'

import { CompositionChart } from '#/components/of/composition-chart'
import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { num, usd } from '#/lib/market-api'
import { type FundAnalysis, type FundAssessment, frac, pct, qf, startFundReport, writeAssessment } from '#/lib/funds-api'
import { qv, useOwnAiKey } from '#/lib/valuation-api'
import { ReportList, trackReport, useReports } from '#/lib/background-reports'
import { fixed } from '#/lib/format'
import { useLang, useT, type T } from '#/lib/i18n'
import { Popover, PopoverContent, PopoverTrigger } from '#/components/ui/popover'

const FUNDAMENTALS = (t: T): Record<string, [string, 'x' | '%' | 'n']> => ({
  pe: [t('Price / earnings', 'Kurs-Gewinn-Verhältnis'), 'x'], pb: [t('Price / book', 'Kurs-Buchwert-Verhältnis'), 'x'], ev_ebitda: ['EV / EBITDA', 'x'], dividend_yield: [t('Dividend yield', 'Dividendenrendite'), '%'], fcf_yield: [t('Free cash flow yield', 'Free-Cashflow-Rendite'), '%'],
  roe: [t('Return on equity', 'Eigenkapitalrendite'), '%'], operating_margin: [t('Operating margin', 'Operative Marge'), '%'], net_margin: [t('Net margin', 'Nettomarge'), '%'], revenue_growth: [t('Revenue growth', 'Umsatzwachstum'), '%'],
  eps_growth: [t('EPS growth', 'Wachstum Ergebnis je Aktie'), '%'], net_debt_to_ebitda: [t('Net debt / EBITDA', 'Nettoverschuldung / EBITDA'), 'x'], equity_ratio: [t('Equity ratio', 'Eigenkapitalquote'), '%'], quality: [t('Quality score', 'Qualitätsscore'), 'n'],
  piotroski: [t('Piotroski score', 'Piotroski-Score'), 'n'], altman: ['Altman Z', 'n'],
})

/** At most n items, evenly spread, first and last included. */
function spread<T>(xs: T[], n = 8): T[] {
  if (xs.length <= n) return xs
  return [...new Set(Array.from({ length: n }, (_, i) => Math.round((i * (xs.length - 1)) / (n - 1))))].map((i) => xs[i])
}

type Lang = 'de' | 'en'

function ReportButton({ id, name, lang, setLang, hasAi }: { id: string; name: string; lang: Lang; setLang: (l: Lang) => void; hasAi: boolean }) {
  const t = useT()
  const [withAi, setWithAi] = useState(true)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const { running } = useReports(id)
  const start = async () => {
    setErr(null)
    setBusy(true)
    try {
      const j = await startFundReport(id, lang, hasAi && withAi)
      trackReport({ id: j.id, label: t(`Fund report ${name} (${lang === 'de' ? 'Deutsch' : 'English'})`, `Fondsbericht ${name} (${lang === 'de' ? 'Deutsch' : 'English'})`), subject: id })
    } catch {
      setErr(t('The report could not be started. Try again in a minute; if it keeps failing, the report service may be down.', 'Der Bericht konnte nicht gestartet werden. Bitte in einer Minute erneut versuchen; schlägt es weiter fehl, ist der Berichtsdienst möglicherweise nicht erreichbar.'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <label className="sr-only" htmlFor="fr-lang">{t('Report language', 'Berichtssprache')}</label>
      <select id="fr-lang" value={lang} onChange={(e) => setLang(e.target.value as Lang)} className="h-9 rounded-md border bg-background px-2 text-foreground">
        <option value="de">Deutsch</option><option value="en">English</option>
      </select>
      <label className="flex h-9 items-center gap-2">
        <input type="checkbox" className="size-4 accent-primary" checked={hasAi && withAi} disabled={!hasAi} onChange={(e) => setWithAi(e.target.checked)} aria-describedby="fr-ai-why" />
        {t('with AI assessment', 'mit KI-Einschätzung')}
      </label>
      <button type="button" onClick={start} disabled={busy} className="h-9 rounded-md bg-primary px-3 font-medium text-primary-foreground transition-colors hover:bg-primary/90 disabled:opacity-60">
        {busy ? t('Starting…', 'Wird gestartet …') : running.length ? t('Make another report', 'Weiteren Bericht erstellen') : t('Fund report (PDF)', 'Fondsbericht (PDF)')}
      </button>
      {/* the hint changes once the assessment query answers: two lines held on a phone, where the longer one wraps */}
      <span id="fr-ai-why" className="min-h-[2lh] basis-full text-xs text-muted-foreground sm:min-h-0 sm:basis-auto">
        {hasAi ? t('Adds the AI assessment below as a marked chapter.', 'Fügt die KI-Einschätzung unten als gekennzeichnetes Kapitel hinzu.') : t('To add an AI chapter, write the AI assessment below first.', 'Für ein KI-Kapitel zuerst unten die KI-Einschätzung erstellen.')}
      </span>
      {err ? <span role="alert" className="basis-full text-destructive">{err}</span> : null}
      <div className="basis-full"><ReportList subject={id} /></div>
    </div>
  )
}

/** Pieces of a fixed text with a key each (the text is never reordered). */
const withKeys = (xs: string[]) => xs.map((v, n) => ({ v, k: `${n}:${v.slice(0, 24)}` }))

/** The model's text: '## ' lines as headings, [F3] as a mark that shows the fact it rests on. */
function AiText({ t }: { t: FundAssessment }) {
  const tx = useT()
  const fact = (n: number) => t.facts[n - 1]
  const inline = (line: string) => withKeys(line.split(/(\[F\d+(?:\s*,\s*F\d+)*\]|\*\*[^*]+\*\*)/)).map(({ v: part, k }) => {
    const ids = part.match(/^\[(F\d+(?:\s*,\s*F\d+)*)\]$/)
    if (ids) return ids[1].split(/\s*,\s*/).map((f) => {
      const x = fact(Number(f.slice(1)))
      return (
        <Popover key={`${k}-${f}`}>
          <PopoverTrigger asChild>
            <button type="button" className="ml-0.5 inline-flex min-h-6 min-w-6 items-start justify-center rounded-sm align-super font-mono text-[10px] text-link hover:underline focus-visible:outline-2 focus-visible:outline-ring">
              {f}<span className="sr-only">{tx(': show the fact', ': Fakt anzeigen')}</span>
            </button>
          </PopoverTrigger>
          <PopoverContent className="w-80 max-w-[calc(100vw-2rem)] text-sm">
            {x ? <><p className="font-medium">{x.label}</p><p className="mt-1 text-muted-foreground">{x.text}</p></> : <p>{tx(`Fact ${f} is not in the list.`, `Fakt ${f} ist nicht in der Liste.`)}</p>}
          </PopoverContent>
        </Popover>
      )
    })
    if (part.startsWith('**')) return <b key={k}>{part.slice(2, -2)}</b>
    return part
  })
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {withKeys(t.text.split('\n').map((l) => l.trim()).filter(Boolean)).map(({ v: l, k }) => {
        const h = l.match(/^#{1,4}\s*(.+)$/)
        return h ? <h3 key={k} className="pt-2 font-semibold first:pt-0">{h[1]}</h3> : <p key={k}>{inline(l.replace(/^[-*]\s+/, ''))}</p>
      })}
    </div>
  )
}

function Assessment({ id, lang, t }: { id: string; lang: Lang; t: FundAssessment | null | undefined }) {
  const tx = useT()
  const qc = useQueryClient()
  const status = useQuery(qv.aiStatus())
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const own = useOwnAiKey()      // the reader's own key (local storage): false on the server and in the first paint
  const on = own || !!(status.data?.enabled && status.data.features?.fund_assessment !== false)
  const write = async () => {
    setBusy(true); setErr(null)
    try { qc.setQueryData(qf.assessment(id, lang).queryKey, await writeAssessment(id, lang)) } catch (e) { setErr((e as Error).message) } finally { setBusy(false) }
  }
  const removed = t?.check.removed_sentences?.length ?? 0
  return (
    <section aria-labelledby="h-ai" className="mt-8 space-y-3">
      <div className="flex flex-wrap items-baseline gap-3">
        <h2 id="h-ai" className="text-lg font-semibold">{tx('AI assessment', 'KI-Einschätzung')}</h2>
        <Button type="button" variant="outline" size="sm" onClick={write} disabled={!on || busy}>
          {busy ? tx('The model is writing…', 'Das Modell schreibt …') : t ? tx('Write again', 'Neu schreiben') : tx(`Write AI assessment (${lang === 'de' ? 'German' : 'English'})`, `KI-Einschätzung schreiben (${lang === 'de' ? 'Deutsch' : 'Englisch'})`)}
        </Button>
      </div>
      {!on ? (
        <p className="text-sm text-muted-foreground">
          {t ? tx('To write it again, AI is needed: add', 'Zum Neuschreiben wird KI benötigt: Hinterlegen Sie') : tx('AI is off on this instance. Add', 'KI ist auf dieser Instanz ausgeschaltet. Hinterlegen Sie')} {tx('your own key under', 'Ihren eigenen Schlüssel unter')} <Link to="/settings/ai" className="text-link hover:underline">{tx('Settings › AI', 'Einstellungen › KI')}</Link>{tx(', or ask the administrator to connect a model.', ' oder bitten Sie den Administrator, ein Modell anzubinden.')}{t ? '' : tx(' Everything else on this page works without AI.', ' Alles andere auf dieser Seite funktioniert ohne KI.')}
        </p>
      ) : !t && !busy ? (
        <p className="text-sm text-muted-foreground">{tx('A language model reads the figures on this page as numbered facts and writes what stands out, what the fund costs, its risks and what to check. Every statement cites a fact; sentences with numbers that are in no fact are removed. No buy or sell advice.', 'Ein Sprachmodell liest die Zahlen dieser Seite als nummerierte Fakten und beschreibt, was auffällt, was der Fonds kostet, seine Risiken und was zu prüfen ist. Jede Aussage belegt einen Fakt; Sätze mit Zahlen, die in keinem Fakt stehen, werden entfernt. Keine Kauf- oder Verkaufsempfehlung.')}</p>
      ) : null}
      {err ? <p role="alert" className="text-sm text-destructive">{err}</p> : null}
      {t ? (
        <Card className="space-y-3 p-4 shadow-none">
          <p className="text-xs text-muted-foreground">
            {tx('AI text by', 'KI-Text von')} {t.ai.model}{t.ai.byok ? tx(' (your key)', ' (Ihr Schlüssel)') : ''}, {t.created_at.slice(0, 10)}, {tx(`from the report dated ${t.as_of}.`, `auf Basis des Berichts vom ${t.as_of}.`)} {tx('Click a mark like', 'Ein Klick auf eine Marke wie')} <span className="font-mono text-link">F3</span> {tx('to see the fact it rests on.', 'zeigt den zugrunde liegenden Fakt.')}
            {removed ? tx(` ${removed} sentence${removed > 1 ? 's' : ''} with numbers not in the facts ${removed > 1 ? 'were' : 'was'} removed.`, ` ${removed} ${removed > 1 ? 'Sätze' : 'Satz'} mit Zahlen, die in keinem Fakt stehen, ${removed > 1 ? 'wurden' : 'wurde'} entfernt.`) : tx(' Every number was found in the facts.', ' Jede Zahl findet sich in den Fakten.')} {tx('Not investment advice.', 'Keine Anlageberatung.')}
          </p>
          <AiText t={t} />
          <details className="text-xs text-muted-foreground">
            <summary className="cursor-pointer">{tx(`The ${t.facts.length} facts the model saw`, `Die ${t.facts.length} Fakten, die das Modell sah`)}</summary>
            <ol className="mt-2 space-y-1">{t.facts.map((f, n) => ({ ...f, id: `F${n + 1}` })).map((f) => <li key={f.id}><span className="font-mono">{f.id}</span> <b>{f.label}:</b> {f.text}</li>)}</ol>
          </details>
        </Card>
      ) : null}
    </section>
  )
}

function Performance({ a }: { a: FundAnalysis }) {
  const t = useT()
  const main = a.classes.find((c) => c.class_id === a.main_class)
  if (!main) return null
  const s = main.stats
  const short3 = s.r_3y_ann == null && (s.months ?? 0) < 36
  const short5 = s.r_5y_ann == null && (s.months ?? 0) < 60
  // the third element: the value is a "months so far" note, shown smaller
  const rows: [string, string, boolean][] = [
    [t('3 months', '3 Monate'), frac(s.r_3m), false], [t('12 months', '12 Monate'), frac(s.r_1y), false], [t('3 years p.a.', '3 Jahre p. a.'), short3 ? t(`${s.months} of 36 months`, `${s.months} von 36 Monaten`) : frac(s.r_3y_ann), short3],
    [t('5 years p.a.', '5 Jahre p. a.'), short5 ? t(`${s.months} of 60 months`, `${s.months} von 60 Monaten`) : frac(s.r_5y_ann), short5],
    [t('Volatility p.a.', 'Volatilität p. a.'), frac(s.vol_ann), false], [t('Largest fall', 'Größter Rückgang'), frac(s.max_drawdown), false], [t('Sharpe ratio', 'Sharpe-Ratio'), s.sharpe == null ? '—' : fixed(s.sharpe, 2), false],
    [t('Beta to US market', 'Beta zum US-Markt'), s.beta == null ? '—' : fixed(s.beta, 2), false],
  ]
  return (
    <section aria-labelledby="h-perf" className="mt-8 space-y-3">
      <h2 id="h-perf" className="text-lg font-semibold">{t('Returns after costs', 'Rendite nach Kosten')}</h2>
      <p className="text-sm text-muted-foreground">
        {t('Share class', 'Anteilsklasse')} {main.name ?? main.class_id}{main.ticker ? <> · <span className="font-mono">{main.ticker}</span></> : null}, {t(`${s.months} months from ${s.first} to ${s.last}, as the fund reports them.`, `${s.months} Monate von ${s.first} bis ${s.last}, wie vom Fonds gemeldet.`)}
      </p>
      <Card className="grid grid-cols-2 gap-px overflow-hidden bg-border p-0 shadow-none sm:grid-cols-4 [&>*]:bg-card">
        {rows.map(([k, v, note]) => <div key={k} className="p-3"><div className={`font-mono tabular-nums ${note ? 'text-sm text-muted-foreground' : 'text-lg'}`}>{v}</div><div className="text-xs text-muted-foreground">{k}</div></div>)}
      </Card>
      <Card className="gap-0 overflow-x-auto p-0 shadow-none">
        <table className="w-full min-w-[560px] text-sm">
          <caption className="sr-only">{t('Share classes with costs and returns', 'Anteilsklassen mit Kosten und Renditen')}</caption>
          <thead className="bg-muted"><tr>{[t('Share class', 'Anteilsklasse'), t('Ongoing costs', 'Laufende Kosten'), t('Max. sales charge', 'Max. Ausgabeaufschlag'), t('12 months', '12 Monate'), t('3 years p.a.', '3 Jahre p. a.')].map((c, i) => <th key={c} scope="col" className={`caps px-4 py-2.5 font-medium ${i ? 'text-right' : 'text-left'}`}>{c}</th>)}</tr></thead>
          <tbody className="divide-y">
            {a.classes.map((c) => (
              <tr key={c.class_id}>
                <th scope="row" className="px-4 py-2 text-left font-normal">{c.name ?? c.class_id}{c.ticker ? <span className="ml-2 font-mono text-xs text-subtle">{c.ticker}</span> : null}
                  {/* a class whose reported months end earlier: its returns cover another window, so say which */}
                  {c.stats.last && s.last && c.stats.last < s.last ? <span className="block text-xs text-muted-foreground">{t(`returns to ${c.stats.last.slice(0, 7)}`, `Renditen bis ${c.stats.last.slice(0, 7)}`)}</span> : null}</th>
                <td className="px-4 py-2 text-right font-mono">{pct(c.expense_ratio, 2)}</td>
                <td className="px-4 py-2 text-right font-mono">{c.max_sales_load ? pct(c.max_sales_load, 2) : '—'}</td>
                <td className="px-4 py-2 text-right font-mono">{frac(c.stats.r_1y)}</td>
                <td className="px-4 py-2 text-right font-mono">{frac(c.stats.r_3y_ann)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
      {a.calendar_years.length ? (
        <>
          <Card className="gap-0 overflow-x-auto p-0 shadow-none">
            <table className="w-full text-sm">
              <caption className="sr-only">{t('Return after costs per calendar year, share class', 'Rendite nach Kosten je Kalenderjahr, Anteilsklasse')} {main.name ?? main.class_id}</caption>
              <thead className="bg-muted">
                <tr>
                  <th scope="col" className="caps px-4 py-2.5 text-left font-medium">{t('Calendar year', 'Kalenderjahr')}</th>
                  {a.calendar_years.map((y) => <th key={y.year} scope="col" className="caps px-3 py-2.5 text-right font-medium whitespace-nowrap tabular-nums">{y.year}{y.partial ? '*' : ''}</th>)}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th scope="row" className="px-4 py-2 text-left font-normal">{t('Return', 'Rendite')}</th>
                  {a.calendar_years.map((y) => <td key={y.year} className="px-3 py-2 text-right font-mono whitespace-nowrap tabular-nums">{frac(y.return)}</td>)}
                </tr>
              </tbody>
            </table>
          </Card>
          {a.calendar_years.some((y) => y.partial) ? <p className="text-xs text-muted-foreground">{t('* part year', '* Rumpfjahr')}</p> : null}
        </>
      ) : null}
    </section>
  )
}

function OverTime({ a, assetLabel }: { a: FundAnalysis; assetLabel: Record<string, string> }) {
  // the chart's view (split and picked part) lives in the URL, so a shared link opens on the same picture
  const t = useT()
  const { comp, part } = useSearch({ from: '/funds/$id' })
  const navigate = useNavigate({ from: '/funds/$id' })
  const view = (p: { comp?: string; part?: string }) => navigate({ search: (prev) => ({ ...prev, ...p }), replace: true, resetScroll: false })
  const h = spread(a.history)
  if (h.length < 2) return null
  const last = h[h.length - 1]
  const keys = Object.entries(last.asset_mix).filter(([k]) => k !== 'other').sort((x, y) => Math.abs(y[1]) - Math.abs(x[1])).slice(0, 6).map(([k]) => k)
  const sectors = Object.entries(last.sectors).sort((x, y) => y[1] - x[1]).slice(0, 8).map(([k]) => k)
  const row = (label: string, f: (p: (typeof h)[number]) => string) => (
    <tr key={label}><th scope="row" className="px-4 py-2 text-left font-normal">{label}</th>{h.map((p) => <td key={p.date} className="px-3 py-2 text-right font-mono whitespace-nowrap tabular-nums">{f(p)}</td>)}</tr>
  )
  return (
    <section aria-labelledby="h-time" className="mt-8 space-y-3">
      <h2 id="h-time" className="text-lg font-semibold">{t('Composition over time', 'Zusammensetzung im Zeitverlauf')}</h2>
      <p className="text-sm text-muted-foreground">{t(`${a.history.length} quarterly reports from ${a.history[0].date} to ${last.date}. “Exchanged”: the part of the portfolio that changed against the previous report.`, `${a.history.length} Quartalsberichte von ${a.history[0].date} bis ${last.date}. „Umgeschichtet“: der Teil des Portfolios, der sich gegenüber dem vorigen Bericht verändert hat.`)}</p>
      <Card className="p-4 shadow-none">
        <CompositionChart dimensions={[
          { key: 'asset', label: t('Asset classes', 'Anlageklassen'), points: a.history.map((p) => ({ date: p.date, parts: p.asset_mix })), names: a.words?.ASSET_CATEGORY_TYPE ?? assetLabel },
          { key: 'sector', label: t('Sectors', 'Sektoren'), points: a.history.map((p) => ({ date: p.date, parts: p.sectors })), names: {}, note: t('Sectors only for shares of companies covered here.', 'Sektoren nur für Aktien hier erfasster Unternehmen.') },
          { key: 'country', label: t('Countries', 'Länder'), points: a.history.map((p) => ({ date: p.date, parts: p.country_mix })), names: a.words?.COUNTRY ?? {} },
          { key: 'issuer', label: t('Issuer types', 'Emittententypen'), points: a.history.map((p) => ({ date: p.date, parts: p.issuer_mix })), names: a.words?.ISSUER_CATEGORY_TYPE ?? {} },
        ]}
          dim={comp} onDimChange={(k) => view({ comp: k, part: undefined })}
          part={part ?? null} onPartChange={(k) => view({ part: k ?? undefined })} />
      </Card>
      <Card className="gap-0 overflow-x-auto p-0 shadow-none">
        <table className="w-full min-w-[720px] text-sm">
          <caption className="sr-only">{t('Composition of the fund over time, in % of net assets', 'Zusammensetzung des Fonds im Zeitverlauf, in % des Nettovermögens')}</caption>
          <thead className="bg-muted"><tr><th scope="col" className="caps px-4 py-2.5 text-left font-medium">{t('% of net assets', '% des Nettovermögens')}</th>{h.map((p) => <th key={p.date} scope="col" className="caps px-3 py-2.5 text-right font-medium whitespace-nowrap">{p.date.slice(0, 7)}</th>)}</tr></thead>
          <tbody className="divide-y">
            {row(t('Net assets', 'Nettovermögen'), (p) => usd(p.net_assets))}
            {keys.map((k) => row(assetLabel[k] ?? k, (p) => pct(p.asset_mix[k] ?? null)))}
            {sectors.map((k) => row(t(`Sector: ${k}`, `Sektor: ${k}`), (p) => pct(p.sectors[k] ?? null)))}
            {row(t('Top 10 issuers', 'Top-10-Emittenten'), (p) => pct(p.top10_pct))}
            {row(t('Positions', 'Positionen'), (p) => num(p.positions))}
            {row(t('Exchanged', 'Umgeschichtet'), (p) => pct(p.change_pct, 0))}
          </tbody>
        </table>
      </Card>
      {a.flows.net_12m !== null ? (
        <p className="text-sm">{t('Net flows over the last twelve reported months:', 'Nettomittelzuflüsse in den letzten zwölf gemeldeten Monaten:')} <strong className="font-mono">{usd(a.flows.net_12m)}</strong> ({pct(a.flows.net_12m_pct)} {t('of net assets', 'des Nettovermögens')}).</p>
      ) : null}
    </section>
  )
}

function Fundamentals({ a }: { a: FundAnalysis }) {
  const t = useT()
  const fundamentals = FUNDAMENTALS(t)
  const rows = Object.entries(a.fundamentals.rows).filter(([k]) => fundamentals[k])
  if (!rows.length) return null
  return (
    <section aria-labelledby="h-fund" className="mt-8 space-y-3">
      <h2 id="h-fund" className="text-lg font-semibold">{t('What the companies held earn and cost', 'Was die gehaltenen Unternehmen verdienen und kosten')}</h2>
      <p className="text-sm text-muted-foreground">{t(`From the reports of ${num(a.fundamentals.companies)} companies covered here; P/E-type multiples as weighted harmonic means, ratios as weighted medians. “Covered”: the part of net assets the figure rests on.`, `Aus den Berichten von ${num(a.fundamentals.companies)} hier erfassten Unternehmen; KGV-artige Multiplikatoren als gewichtete harmonische Mittel, Quoten als gewichtete Mediane. „Abgedeckt“: der Teil des Nettovermögens, auf dem die Zahl beruht.`)}</p>
      <Card className="gap-0 overflow-x-auto p-0 shadow-none">
        <table className="w-full min-w-[480px] text-sm">
          <caption className="sr-only">{t('Weighted figures of the companies held', 'Gewichtete Kennzahlen der gehaltenen Unternehmen')}</caption>
          <thead className="bg-muted"><tr>{[t('Measure', 'Kennzahl'), t('Value', 'Wert'), t('Covered', 'Abgedeckt')].map((c, i) => <th key={c} scope="col" className={`caps px-4 py-2.5 font-medium ${i ? 'text-right' : 'text-left'}`}>{c}</th>)}</tr></thead>
          <tbody className="divide-y">
            {rows.map(([k, v]) => (
              <tr key={k}>
                <th scope="row" className="px-4 py-2 text-left font-normal">{fundamentals[k][0]}</th>
                <td className="px-4 py-2 text-right font-mono">{fundamentals[k][1] === '%' ? frac(v.value) : fixed(v.value, 1)}</td>
                <td className="px-4 py-2 text-right font-mono">{pct(v.covered_pct, 0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </section>
  )
}

function Peers({ a }: { a: FundAnalysis }) {
  const t = useT()
  if (!a.peers.length) return null
  return (
    <section aria-labelledby="h-peers" className="mt-8 space-y-3">
      <h2 id="h-peers" className="text-lg font-semibold">{t('Funds that hold the same', 'Fonds mit ähnlichen Beständen')}</h2>
      <p className="text-sm text-muted-foreground">{t('By overlap of holdings (the smaller weight of each common issuer, summed), among the latest report of every US fund. No category list.', 'Nach Überschneidung der Bestände (das jeweils kleinere Gewicht jedes gemeinsamen Emittenten, aufsummiert), über den jüngsten Bericht jedes US-Fonds. Keine Kategorienliste.')}</p>
      <Card className="gap-0 overflow-x-auto p-0 shadow-none">
        <table className="w-full min-w-[640px] text-sm">
          <caption className="sr-only">{t('Comparable funds by overlap', 'Vergleichbare Fonds nach Überschneidung')}</caption>
          <thead className="bg-muted"><tr>{[t('Fund', 'Fonds'), t('Overlap', 'Überschneidung'), t('Net assets', 'Nettovermögen'), t('12 months', '12 Monate'), t('3 years p.a.', '3 Jahre p. a.'), t('Volatility', 'Volatilität')].map((c, i) => <th key={c} scope="col" className={`caps px-4 py-2.5 font-medium ${i ? 'text-right' : 'text-left'}`}>{c}</th>)}</tr></thead>
          <tbody className="divide-y">
            {a.peers.map((p) => (
              <tr key={p.id}>
                <th scope="row" className="px-4 py-2 text-left font-normal"><Link to="/funds/$id" params={{ id: p.id }} className="text-link hover:underline">{p.name}</Link>{p.is_etf ? <span className="ml-2 font-mono text-xs text-subtle">ETF</span> : null}</th>
                <td className="px-4 py-2 text-right font-mono">{pct(p.overlap_pct, 0)}</td>
                <td className="px-4 py-2 text-right font-mono">{usd(p.total_net_assets)}</td>
                <td className="px-4 py-2 text-right font-mono">{frac(p.r_1y)}</td>
                <td className="px-4 py-2 text-right font-mono">{frac(p.r_3y_ann)}</td>
                <td className="px-4 py-2 text-right font-mono">{frac(p.vol_ann)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </section>
  )
}

export function FundAnalysisSections({ id, assetLabel }: { id: string; assetLabel: Record<string, string> }) {
  const tx = useT()
  const a = useQuery(qf.analysis(id))
  const [siteLang] = useLang()
  const [lang, setLang] = useState<'de' | 'en'>(siteLang)   // the report's language: the site language unless picked here (picking does not switch the site)
  const t = useQuery(qf.assessment(id, lang))
  return (
    <>
      <div className="mt-4"><ReportButton key={id} id={id} name={a.data?.fund.name ?? tx('fund', 'Fonds')} lang={lang} setLang={setLang} hasAi={!!t.data} /></div>
      {a.isPending ? (
        // the page no longer waits for the analysis: its first sections keep a place while it loads
        <div role="status" aria-label={tx("Loading the fund over time", "Fondsverlauf wird geladen")} className="mt-8 space-y-3">
          <Skeleton className="h-7 w-48" /><Skeleton className="h-16 w-full" />
          <Skeleton className="mt-8 h-7 w-56" /><Skeleton className="h-5 w-2/3" /><Skeleton className="h-36 w-full" />
        </div>
      ) : a.data?.history?.length ? (
        <>
          <Assessment id={id} lang={lang} t={t.data} />
          <Performance a={a.data} />
          <OverTime a={a.data} assetLabel={assetLabel} />
          <Fundamentals a={a.data} />
          <Peers a={a.data} />
        </>
      ) : null}
    </>
  )
}
