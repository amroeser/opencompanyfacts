/* "Explain this number" (fix:trust) and the beginner glossary hint (fix:beginners).
 * ExplainNumber wraps a displayed figure in a button; the popover shows the formula, every input with its value and
 * where it comes from (filing, XBRL concept or PDF page, link to the viewer). GlossaryHint is a small info button
 * that explains a metric in English or German. Both are popovers (not hover tooltips) so they work with keyboard
 * and touch. */
import { Link } from '@tanstack/react-router'
import { Info } from 'lucide-react'

import { Popover, PopoverContent, PopoverTrigger } from '#/components/ui/popover'
import type { SourceCell, SourceFiling } from '#/lib/api'
import type { ScoreOut } from '#/lib/scores-api'
import { glossary, type GlossaryLang } from '#/lib/glossary'
import { currentLang, numLocale, scale, type T, useLang, useT } from '#/lib/i18n'
import { methodCode } from '#/lib/methods-api'
import { cn } from '#/lib/utils'

/** The glossary speaks the site language (one setting, in the header). */
export function useGlossaryLang(): [GlossaryLang, (l: GlossaryLang) => void] {
  return useLang()
}

function LangSwitch({ lang, onChange }: { lang: GlossaryLang; onChange: (l: GlossaryLang) => void }) {
  const t = useT()
  return (
    <fieldset className="flex gap-1">
      <legend className="sr-only">{t('Glossary language', 'Sprache des Glossars')}</legend>
      {(['en', 'de'] as const).map((l) => (
        <button key={l} type="button" aria-pressed={lang === l} onClick={() => onChange(l)}
          className={cn('min-h-6 rounded-sm border px-1.5 font-mono text-xs uppercase focus-visible:outline-2 focus-visible:outline-ring',
            lang === l ? 'border-foreground text-foreground' : 'text-muted-foreground hover:text-foreground')}>
          {l}
        </button>
      ))}
    </fieldset>
  )
}

/** Small info button next to a metric label. Renders nothing for codes without a glossary entry. */
export function GlossaryHint({ code, className }: { code: string; className?: string }) {
  const [lang, setLang] = useGlossaryLang()
  const g = glossary(code, lang)
  if (!g) return null
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" data-testid={`glossary-${code}`} aria-label={lang === 'de' ? `Was ist ${g.term}?` : `What is ${g.term}?`}
          className={cn('inline-flex size-6 shrink-0 items-center justify-center rounded-sm align-middle text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring', className)}>
          <Info className="size-3.5" aria-hidden="true" />
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-80 max-w-[calc(100vw-2rem)] text-sm" align="start">
        <div className="flex items-start justify-between gap-3">
          <p className="font-medium">{g.term}</p>
          <LangSwitch lang={lang} onChange={setLang} />
        </div>
        <p className="mt-2 text-muted-foreground">{g.short}</p>
        {g.read && <p className="mt-2 text-xs text-muted-foreground">{g.read}</p>}
        <MethodLink code={code} lang={lang} />
      </PopoverContent>
    </Popover>
  )
}

/** Link to the metric's method page: definition, formula, sources, point in time and known limitations. */
export function MethodLink({ code, lang, className }: { code: string; lang: GlossaryLang; className?: string }) {
  return (
    <Link to="/methods/$code" params={{ code: methodCode(code) }} data-testid={`method-link-${code}`}
      className={cn('mt-3 inline-flex min-h-6 items-center text-xs text-link hover:underline', className)}>
      {lang === 'de' ? 'Methodik und bekannte Grenzen' : 'Method and known limitations'}
    </Link>
  )
}

const METHOD_LABEL = (t: T): Record<string, string> => ({ xbrl: 'XBRL', pdf_table: t('PDF table', 'PDF-Tabelle'), derived: t('derived', 'abgeleitet'), calc: t('calculated', 'berechnet') })

export function fmtInput(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—'
  const a = Math.abs(v)
  const loc = numLocale()
  const sc = (u: 'tn' | 'bn' | 'm') => `${currentLang() === 'de' ? '\u00a0' : ''}${scale(u)}`
  if (a >= 1e12) return `${(v / 1e12).toLocaleString(loc, { maximumFractionDigits: 2 })}${sc('tn')}`
  if (a >= 1e9) return `${(v / 1e9).toLocaleString(loc, { maximumFractionDigits: 2 })}${sc('bn')}`
  if (a >= 1e6) return `${(v / 1e6).toLocaleString(loc, { maximumFractionDigits: 1 })}${sc('m')}`
  if (a >= 1000) return v.toLocaleString(loc, { maximumFractionDigits: 0 })
  return v.toLocaleString(loc, { maximumFractionDigits: 4 })
}

export interface ExplainInput { code: string; label?: string; value: number | null | undefined; year?: string | number }

function SourceLine({ cell, filings }: { cell?: SourceCell; filings?: Record<string, SourceFiling> }) {
  const t = useT()
  if (!cell || !cell.filing_id) return <span className="text-muted-foreground">{t('no source value', 'kein Quellwert')}</span>
  const f = filings?.[cell.filing_id]
  const methods = METHOD_LABEL(t)
  const where = cell.method === 'pdf_table' ? (cell.page ? t(`PDF p. ${cell.page}`, `PDF S. ${cell.page}`) : t('PDF table', 'PDF-Tabelle')) : cell.concept ? cell.concept : methods[cell.method ?? ''] ?? cell.method
  return (
    <Link to="/filings/$id" params={{ id: cell.filing_id }} className="text-link hover:underline">
      {f ? `${f.title}${f.released ? ` (${f.released})` : ''}`  : t('source filing', 'Quelldokument')}
      <span className="block font-mono text-xs break-all text-muted-foreground">{methods[cell.method ?? ''] ?? cell.method} · {where}</span>
    </Link>
  )
}

/**
 * A figure that explains itself. `display` is the formatted value shown in place; the popover lists the formula and
 * each input with its value and source cell. `sources` maps input codes to provenance (from the API); inputs without
 * a source cell are shown as derived or missing.
 */
export function ExplainNumber({
  code, label, display, formula, inputs, sources, filings, year, note, nullReason, sourceFiling, className,
}: {
  code: string
  label: string
  display: React.ReactNode
  formula?: React.ReactNode
  inputs: ExplainInput[]
  sources?: Record<string, Record<string, SourceCell>>
  filings?: Record<string, SourceFiling>
  year?: string | number | null
  note?: React.ReactNode
  nullReason?: string | null
  /** The filing a whole score or tile was computed from, when inputs have no cell-level source. */
  sourceFiling?: { id: string; title?: string | null; released?: string | null } | null
  className?: string
}) {
  const [lang] = useGlossaryLang()
  const t = useT()
  const g = glossary(code, lang)
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button type="button" data-testid={`explain-${code}${year ? `-${year}` : ''}`}
          className={cn(
            /* calm at rest (a page holds ~20 of these and they must not read as links): the dotted underline appears on
               hover and focus; touch screens without hover keep a faint one so the affordance stays discoverable */
            'cursor-help rounded-sm underline decoration-dotted decoration-1 underline-offset-4 decoration-transparent transition-[text-decoration-color,background-color] hover:bg-muted hover:decoration-foreground focus-visible:decoration-foreground focus-visible:outline-2 focus-visible:outline-ring [@media(hover:none)]:decoration-subtle/60',
            className,
          )}>
          {display}
          {/* visible value first, then the context: the accessible name contains the visible text (WCAG 2.5.3) */}
          <span className="sr-only">, {label}{year ? ` FY${year}` : ''}, {t('explain this number', 'Zahl erklären')}</span>
        </button>
      </PopoverTrigger>
      <PopoverContent className="w-96 max-w-[calc(100vw-2rem)] text-sm" align="end">
        <p className="font-medium">{label}{year ? <span className="ml-1 font-mono text-xs font-normal text-muted-foreground">FY{year}</span> : null}</p>
        {g && <p className="mt-1 text-xs text-muted-foreground">{g.short}</p>}
        {formula && (
          <p className="mt-3"><span className="caps text-xs text-muted-foreground">{t('Formula', 'Formel')}</span>
            <code className="mt-0.5 block rounded-sm bg-muted px-2 py-1 font-mono text-xs break-words">{formula}</code></p>
        )}
        {nullReason && <p className="mt-2 text-xs text-muted-foreground" role="note">{t('Not computed:', 'Nicht berechnet:')} {nullReason.replace(/_/g, ' ')}</p>}
        {inputs.length > 0 && (
          <table className="mt-3 w-full text-xs">
            <caption className="caps mb-1 text-left text-muted-foreground">{t('Inputs', 'Eingangswerte')}</caption>
            <thead className="sr-only"><tr><th scope="col">{t('Input', 'Eingangswert')}</th><th scope="col">{t('Value', 'Wert')}</th>{sources && <th scope="col">{t('Source', 'Quelle')}</th>}</tr></thead>
            <tbody className="divide-y">
              {inputs.map((i) => {
                const y = String(i.year ?? year ?? '')
                const cell = sources?.[y]?.[i.code]
                return (
                  <tr key={`${i.code}-${y}`} className="align-top">
                    <th scope="row" className="py-1.5 pr-2 text-left font-normal">
                      {i.label ?? cell?.label ?? i.code.replace(/_/g, ' ')}
                      {i.year != null && String(i.year) !== String(year) && <span className="ml-1 font-mono text-muted-foreground">FY{i.year}</span>}
                    </th>
                    <td className="py-1.5 pr-2 text-right font-mono whitespace-nowrap">{fmtInput(i.value ?? cell?.value)}</td>
                    {sources && <td className="py-1.5 break-words"><SourceLine cell={cell} filings={filings} /></td>}
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
        {sourceFiling && (
          <p className="mt-3 text-xs"><span className="caps text-muted-foreground">{t('Computed from', 'Berechnet aus')} </span>
            <Link to="/filings/$id" params={{ id: sourceFiling.id }} className="text-link hover:underline">
              {sourceFiling.title ?? t('source filing', 'Quelldokument')}{sourceFiling.released ? ` (${sourceFiling.released})` : ''}
            </Link></p>
        )}
        {note && <p className="mt-2 text-xs text-muted-foreground">{note}</p>}
        <MethodLink code={code} lang={lang} />
      </PopoverContent>
    </Popover>
  )
}

/* ───────────── scores ───────────── */

const SCORE_FORMULA = (t: T): Record<string, string> => ({
  piotroski: t('one point for each of 9 tests passed (profitability, leverage and liquidity, operating efficiency)',
    'ein Punkt je bestandenem der 9 Tests (Rentabilität, Verschuldung und Liquidität, operative Effizienz)'),
  altman: t('Z = Σ weight × variable (book-value variant, weights below); safe above, distress below the thresholds',
    'Z = Σ Gewicht × Variable (Buchwertvariante, Gewichte unten); oberhalb der Schwellen sicher, unterhalb gefährdet'),
  beneish: 'M = −4.84 + 0.92 DSRI + 0.528 GMI + 0.404 AQI + 0.892 SGI + 0.115 DEPI − 0.172 SGAI + 4.679 TATA − 0.327 LVGI',
  quality: t('sum of four pillars of 0–25 points: profitability, stability, balance sheet, cash conversion',
    'Summe aus vier Säulen zu je 0–25 Punkten: Rentabilität, Stabilität, Bilanz, Cash-Conversion'),
})

/** Score formula and note in the site language (scoreExplain is a plain function; these render inside the popover). */
function ScoreFormula({ score }: { score: string }) {
  const t = useT()
  return <>{SCORE_FORMULA(t)[score]}</>
}
function ScoreNote({ model, note, missing }: { model: string | null; note: string | null; missing: string | null }) {
  const t = useT()
  return <>{[model ? t(`Model: ${model}`, `Modell: ${model}`) : null, note, missing ? t(`Missing input: ${missing}`, `Fehlender Eingangswert: ${missing}`) : null].filter(Boolean).join('. ')}</>
}

/** Inputs and source filing of a score for the explain popover. */
export function scoreExplain(sc: ScoreOut, filings?: Record<string, { title: string; released: string | null }>) {
  const d = sc.details as Record<string, unknown>
  const num = (o: unknown) => Object.entries((o ?? {}) as Record<string, unknown>).map(([k, v]) => ({ code: k, value: typeof v === 'number' ? v : null }))
  let inputs: ExplainInput[] = []
  if (sc.score === 'piotroski') {
    inputs = ((d.signals ?? []) as { code: string; label: string; pass: boolean | null }[])
      .map((g) => ({ code: g.code, label: `${g.pass === null ? '○' : g.pass ? '✓' : '✗'} ${g.label}`, value: g.pass === null ? null : g.pass ? 1 : 0 }))
  } else if (sc.score === 'quality') {
    inputs = num(d.pillars)
  } else {
    inputs = num(d.variables)
  }
  const fid = typeof d.source_filing_id === 'string' ? d.source_filing_id : null
  const f = fid ? filings?.[fid] : undefined
  const model = sc.model ? sc.model.replace(/_/g, ' ') : null
  const dNote = typeof d.note === 'string' && d.note ? d.note : null
  const missing = typeof d.missing === 'string' && d.missing ? d.missing : null
  const note = model || dNote || missing ? <ScoreNote model={model} note={dNote} missing={missing} /> : null
  const formula = sc.score in SCORE_FORMULA((en) => en) ? <ScoreFormula score={sc.score} /> : undefined
  return { formula, inputs, note, sourceFiling: fid ? { id: fid, title: f?.title, released: f?.released } : null }
}
