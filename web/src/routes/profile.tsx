import { useQuery } from '@tanstack/react-query'
import { createFileRoute, Link, useNavigate } from '@tanstack/react-router'
import { GraduationCap, RotateCcw } from 'lucide-react'
import { useEffect, useMemo } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Skeleton } from '#/components/ui/skeleton'
import { EmptyState } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { tr, useT } from '#/lib/i18n'
import { computeProfile, loadAnswers, profileLabel, qd, type Question, saveAnswers, saveProfile, TAU1, TAU2 } from '#/lib/dss-api'

/* Answers are encoded as two five-letter codes in the URL, l/m/h = 1/3/5 points, x = unanswered: ?t=hmlhx&w=mmmxx.
   Letters, not digits, so the router keeps them as plain strings in the address. */
type Search = { t?: string; w?: string }
const CODE: Record<string, number> = { l: 1, m: 3, h: 5 }
const LETTER: Record<number, string> = { 1: 'l', 3: 'm', 5: 'h' }
const valid = (s: unknown) => (typeof s === 'string' && /^[lmhx]{5}$/.test(s) ? s : undefined)
const decode = (s?: string) => Array.from({ length: 5 }, (_, i) => CODE[s?.[i] ?? 'x'])
const encode = (a: (number | undefined)[]) => a.map((x) => (x ? LETTER[x] : 'x')).join('')

export const Route = createFileRoute('/profile')({
  validateSearch: (s: Record<string, unknown>): Search => ({ t: valid(s.t), w: valid(s.w) }),
  head: () => ({ meta: [{ title: tr('Risk profile · Open Company Facts', 'Risikoprofil · Open Company Facts') }] }),
  component: ProfilePage,
})

function ProfilePage() {
  const tx = useT()
  const search = Route.useSearch()
  const navigate = useNavigate({ from: '/profile' })
  const qs = useQuery(qd.questionnaire())
  // restore the last answers from this browser when the URL carries none
  useEffect(() => {
    if (search.t || search.w) return
    const saved = loadAnswers()
    if (saved && /^[lmhx]{5}-[lmhx]{5}$/.test(saved)) {
      const [st, sw] = saved.split('-')
      navigate({ search: { t: st, w: sw }, replace: true })
    }
  }, [])
  const t = decode(search.t)
  const w = decode(search.w)
  const result = useMemo(() => computeProfile(t, w), [search.t, search.w])
  useEffect(() => {
    if (search.t || search.w) saveAnswers(`${encode(t)}-${encode(w)}`)
    saveProfile(result?.profile ?? null)
  }, [search.t, search.w, result?.profile])

  const answer = (dim: 't' | 'w', i: number, v: number) => {
    const arr = dim === 't' ? [...t] : [...w]
    arr[i] = v
    navigate({ search: (s: Search) => ({ ...s, [dim]: encode(arr) }), replace: true, resetScroll: false })
  }
  const reset = () => { saveAnswers(null); saveProfile(null); navigate({ search: {}, replace: true }) }
  const answered = [...t, ...w].filter(Boolean).length

  return (
    <Page>
      <header className="max-w-[70ch]">
        <p className="caps">{tx('Decision support · input layer', 'Entscheidungsunterstützung · Eingabe')}</p>
        <h1 className="mt-1 font-display text-headline font-semibold">{tx('Your risk profile', 'Ihr Risikoprofil')}</h1>
        <p className="mt-2 text-muted-foreground">
          {tx('Ten questions in two parts: how much risk you', 'Zehn Fragen in zwei Teilen: wie viel Risiko Sie tragen')} <em>{tx('can', 'können')}</em>{' '}
          {tx('carry (risk tolerance) and how much you', '(Risikotragfähigkeit) und wie viel Sie tragen')} <em>{tx('want', 'wollen')}</em>{' '}
          {tx('to carry (risk willingness). Each answer counts 1, 3 or 5 points. The lower of the two categories becomes your profile, which the decision-support tab on every company page then uses.',
            '(Risikobereitschaft). Jede Antwort zählt 1, 3 oder 5 Punkte. Die niedrigere der beiden Kategorien wird Ihr Profil, das der Reiter Entscheidungsunterstützung auf jeder Unternehmensseite verwendet.')}
        </p>
        <p className="mt-3 rounded-md border border-warning/40 bg-warning-soft px-3 py-2 text-sm">
          {tx('Teaching tool after Röser (2026). It is not investment advice and not a MiFID II suitability assessment. Your answers stay in this browser and in the page address; nothing is sent to the server.',
            'Lehrwerkzeug nach Röser (2026). Keine Anlageberatung und keine Geeignetheitsprüfung nach MiFID II. Ihre Antworten bleiben in diesem Browser und in der Seitenadresse; an den Server wird nichts gesendet.')}
        </p>
      </header>

      {qs.isPending ? (
        <div className="mt-8 space-y-3" role="status" aria-label={tx('Loading questions', 'Fragen werden geladen')}>{Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-24 w-full" />)}</div>
      ) : qs.isError ? (
        <Card className="mt-8 p-0"><EmptyState icon={<GraduationCap className="size-5" aria-hidden="true" />} title={tx('The questions could not be loaded', 'Die Fragen konnten nicht geladen werden')} body={tx('The API did not answer. Try again in a moment.', 'Die API hat nicht geantwortet. Bitte gleich erneut versuchen.')} /></Card>
      ) : (
        <div className="mt-8 grid gap-8 lg:grid-cols-[1fr_20rem] lg:items-start">
          <div className="space-y-10">
            <QuestionBlock title={tx('Part 1 · Risk tolerance', 'Teil 1 · Risikotragfähigkeit')} hint={tx('Your financial capacity to absorb losses.', 'Ihre finanzielle Fähigkeit, Verluste zu verkraften.')} items={qs.data.tolerance} values={t} onAnswer={(i, v) => answer('t', i, v)} prefix="t" />
            <QuestionBlock title={tx('Part 2 · Risk willingness', 'Teil 2 · Risikobereitschaft')} hint={tx('Your attitude to losses and swings.', 'Ihre Haltung zu Verlusten und Schwankungen.')} items={qs.data.willingness} values={w} onAnswer={(i, v) => answer('w', i, v)} prefix="w" />
          </div>
          <aside className="lg:sticky lg:top-24">
            <Card className="gap-3 p-5" aria-live="polite">
              <p className="caps">{tx('Result', 'Ergebnis')}</p>
              {result ? (
                <>
                  <p className="font-display text-2xl font-semibold" data-testid="profile-result">{profileLabel(tx)[result.profile]}</p>
                  <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
                    <dt className="text-muted-foreground">{tx('Risk tolerance', 'Risikotragfähigkeit')}</dt><dd className="font-mono">{result.tolerance.score} · {result.tolerance.category}</dd>
                    <dt className="text-muted-foreground">{tx('Risk willingness', 'Risikobereitschaft')}</dt><dd className="font-mono">{result.willingness.score} · {result.willingness.category}</dd>
                  </dl>
                  <p className="text-xs text-muted-foreground">{tx(`Scores run from 5 to 25: up to ${TAU1} averse, up to ${TAU2} neutral, above that seeking. The profile is the lower of the two.`, `Punkte von 5 bis 25: bis ${TAU1} risikoscheu, bis ${TAU2} neutral, darüber risikofreudig. Das Profil ist der niedrigere der beiden Werte.`)}</p>
                  <Link to="/companies" className="text-sm text-link hover:underline">{tx('Open a company and its decision-support tab', 'Ein Unternehmen und seinen Reiter Entscheidungsunterstützung öffnen')}</Link>
                </>
              ) : (
                <p className="text-sm text-muted-foreground">{tx(`${answered} of 10 questions answered.`, `${answered} von 10 Fragen beantwortet.`)}</p>
              )}
              {answered > 0 && <Button variant="ghost" size="sm" onClick={reset} className="justify-self-start"><RotateCcw aria-hidden="true" />{tx('Start over', 'Neu beginnen')}</Button>}
            </Card>
          </aside>
        </div>
      )}
    </Page>
  )
}

function QuestionBlock({ title, hint, items, values, onAnswer, prefix }: {
  title: string; hint: string; items: Question[]; values: (number | undefined)[]; onAnswer: (i: number, v: number) => void; prefix: string
}) {
  return (
    <section aria-labelledby={`${prefix}-h`}>
      <h2 id={`${prefix}-h`} className="font-display text-lg font-semibold">{title}</h2>
      <p className="text-sm text-muted-foreground">{hint}</p>
      <ol className="mt-4 space-y-5">
        {items.map((q, i) => (
          <li key={q.id}>
            <fieldset>
              <legend className="font-medium">{i + 1}. {q.question}</legend>
              <div className="mt-2 grid gap-2 sm:grid-cols-3">
                {q.answers.map((a) => {
                  const id = `${prefix}-${q.id}-${a.value}`
                  const checked = values[i] === a.value
                  return (
                    <label key={a.value} htmlFor={id}
                      className={`flex min-h-11 cursor-pointer items-center gap-2 rounded-md border px-3 py-2 text-sm has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring ${checked ? 'border-primary bg-accent' : 'hover:bg-muted/50'}`}>
                      <input id={id} type="radio" name={`${prefix}-${q.id}`} value={a.value} checked={checked} onChange={() => onAnswer(i, a.value)} className="accent-primary" />
                      <span>{a.label}</span>
                    </label>
                  )
                })}
              </div>
            </fieldset>
          </li>
        ))}
      </ol>
    </section>
  )
}
