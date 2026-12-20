import { createFileRoute, Link } from '@tanstack/react-router'
import { KeyRound, LogOut } from 'lucide-react'
import { useEffect, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { StatTile } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { API_URL } from '#/lib/api'
import { numLocale, tr, useT, apiFetch } from '#/lib/i18n'

export const Route = createFileRoute('/account/')({
  head: () => ({ meta: [{ title: tr('Account · Open Company Facts', 'Konto · Open Company Facts') }, { name: 'robots', content: 'noindex' }] }),
  component: AccountPage,
})

type Me = { prefix: string; name: string; tier: string; scopes: string[]; rate_limit_per_min: number; daily_quota: number | null; used_today: number }
type Usage = { days: number; requests: number; errors: number; today: number; rows: { day: string; method: string; route: string; requests: number; errors: number; avg_ms: number }[] }

const KEY_SLOT = 'opencompanyfacts.apiKey'
function readKey(): string {
  try {
    return sessionStorage.getItem(KEY_SLOT) ?? ''
  } catch {
    return ''
  }
}
function writeKey(v: string | null) {
  try {
    if (v) sessionStorage.setItem(KEY_SLOT, v)
    else sessionStorage.removeItem(KEY_SLOT)
  } catch {
    /* not remembered */
  }
}

async function keyFetch<T>(key: string, path: string): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`, { headers: { 'X-API-Key': key } })
  if (!res.ok) {
    let detail = `${res.status}`
    try {
      const j = await res.json()
      if (typeof j.detail === 'string') detail = j.detail
    } catch {
      /* not json */
    }
    throw new Error(detail)
  }
  return res.json() as Promise<T>
}

function AccountPage() {
  const t = useT()
  const [key, setKey] = useState('')
  const [draft, setDraft] = useState('')
  const [me, setMe] = useState<Me | null>(null)
  const [usage, setUsage] = useState<Usage | null>(null)
  const [error, setError] = useState<string | null>(null)

  // hydrated: before that a click would submit the form natively, so the button stays disabled
  const [ready, setReady] = useState(false)
  useEffect(() => {
    setKey(readKey())
    setReady(true)
  }, [])
  useEffect(() => {
    if (!key) return
    Promise.all([keyFetch<Me>(key, '/v1/me'), keyFetch<Usage>(key, '/v1/me/usage?days=30')])
      .then(([m, u]) => {
        setMe(m)
        setUsage(u)
        setError(null)
      })
      .catch((e: Error) => {
        setError(e.message)
        setMe(null)
        writeKey(null)
        setKey('')
      })
  }, [key])

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const k = draft.trim()
    if (!k) return
    writeKey(k)
    setKey(k)
    setDraft('')
  }
  const forget = () => {
    writeKey(null)
    setKey('')
    setMe(null)
    setUsage(null)
  }

  const byRoute = new Map<string, number>()
  for (const r of usage?.rows ?? []) byRoute.set(`${r.method} ${r.route}`, (byRoute.get(`${r.method} ${r.route}`) ?? 0) + r.requests)
  const top = [...byRoute.entries()].sort((a, b) => b[1] - a[1]).slice(0, 10)

  return (
    <Page crumbs={[{ label: t('Home', 'Start'), to: '/' }, { label: t('Account', 'Konto') }]}>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-headline font-semibold">{t('Your API key', 'Ihr API-Schlüssel')}</h1>
          <p className="mt-2 max-w-[65ch] text-muted-foreground">
            {t(
              "The API is open without a key at a lower rate limit. With a key you get your tier's limit and can see your usage here. Keys are issued by the project admins (",
              'Die API ist ohne Schlüssel mit einem niedrigeren Ratenlimit offen. Mit einem Schlüssel gilt das Limit Ihrer Stufe, und Sie sehen hier Ihre Nutzung. Schlüssel vergeben die Administratoren des Projekts (',
            )}
            <Link to="/account/keys" className="text-link hover:underline">{t('key management', 'Schlüsselverwaltung')}</Link>
            {t('). With a key you can also keep ', '). Mit einem Schlüssel können Sie außerdem ')}
            <Link to="/account/searches" className="text-link hover:underline">{t('saved searches', 'Suchen speichern')}</Link>
            {t('.', '.')}
          </p>
        </div>
        {me && (
          <Button variant="outline" onClick={forget}>
            <LogOut aria-hidden="true" />{t('Forget key', 'Schlüssel vergessen')}
          </Button>
        )}
      </header>

      {!me ? (
        <Card className="mt-6 max-w-xl p-6">
          <form method="post" onSubmit={submit} className="grid gap-3" aria-label={t('Check an API key', 'API-Schlüssel prüfen')}>
            <Label htmlFor="api-key">{t('API key', 'API-Schlüssel')}</Label>
            <Input id="api-key" name="api-key" type="password" autoComplete="off" spellCheck={false} value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="of_live_…"
              aria-describedby="api-key-help" />
            <p id="api-key-help" className="text-sm text-muted-foreground">
              {t('Kept in this tab only and sent in the ', 'Wird nur in diesem Tab gehalten und im Header ')}
              <code className="font-mono">X-API-Key</code>
              {t(' header, never in a URL.', ' gesendet, nie in einer URL.')}
            </p>
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <Button type="submit" disabled={!ready} className="justify-self-start"><KeyRound aria-hidden="true" />{t('Show usage', 'Nutzung anzeigen')}</Button>
          </form>
        </Card>
      ) : (
        <>
          <section aria-label={t('Key summary', 'Übersicht zum Schlüssel')} className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <StatTile size="md" label={t('Key', 'Schlüssel')} value={`${me.prefix}…`} sub={me.name} />
            <StatTile size="md" label={t('Tier', 'Stufe')} value={me.tier} sub={me.scopes.join(', ')} mono={false} />
            <StatTile size="md" label={t('Rate limit', 'Ratenlimit')} value={me.rate_limit_per_min ? `${me.rate_limit_per_min.toLocaleString(numLocale())}/min` : t('unlimited', 'unbegrenzt')} />
            <StatTile size="md" label={t('Today', 'Heute')} value={me.used_today.toLocaleString(numLocale())} sub={me.daily_quota ? t(`of ${me.daily_quota.toLocaleString(numLocale())} per day`, `von ${me.daily_quota.toLocaleString(numLocale())} pro Tag`) : t('no daily quota', 'kein Tageskontingent')} />
          </section>
          <section aria-labelledby="usage-h" className="mt-8">
            <h2 id="usage-h" className="font-display text-title font-semibold">{t('Last 30 days', 'Letzte 30 Tage')}</h2>
            <p className="mt-1 text-sm text-muted-foreground">
              {usage
                ? t(`${usage.requests.toLocaleString(numLocale())} requests, ${usage.errors.toLocaleString(numLocale())} errors.`, `${usage.requests.toLocaleString(numLocale())} Anfragen, ${usage.errors.toLocaleString(numLocale())} Fehler.`)
                : t('Loading…', 'Wird geladen…')}
            </p>
            {top.length > 0 && (
              <Card className="mt-3 gap-0 overflow-x-auto p-0">
                <table className="w-full text-sm" aria-label={t('Requests by endpoint', 'Anfragen nach Endpunkt')}>
                  <thead className="text-left text-muted-foreground">
                    <tr className="border-b">
                      <th scope="col" className="px-4 py-2 font-medium">{t('Endpoint', 'Endpunkt')}</th>
                      <th scope="col" className="px-4 py-2 text-right font-medium">{t('Requests', 'Anfragen')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {top.map(([route, n]) => (
                      <tr key={route}>
                        <th scope="row" className="px-4 py-2 text-left font-mono text-xs font-normal">{route}</th>
                        <td className="px-4 py-2 text-right font-mono tabular-nums">{n.toLocaleString(numLocale())}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            )}
          </section>
        </>
      )}
    </Page>
  )
}
