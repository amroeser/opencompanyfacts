import { createFileRoute, Link } from '@tanstack/react-router'
import { Check, Copy, KeyRound, LogOut, RotateCw, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'

import { Button } from '#/components/ui/button'
import { Card } from '#/components/ui/card'
import { Input } from '#/components/ui/input'
import { Label } from '#/components/ui/label'
import { EmptyState, StatusPill } from '#/components/of/data'
import { Page } from '#/components/of/shell'
import { API_URL } from '#/lib/api'
import { numLocale, tr, useT, apiFetch } from '#/lib/i18n'

export const Route = createFileRoute('/account/keys')({
  head: () => ({ meta: [{ title: tr('API keys · Open Company Facts', 'API-Schlüssel · Open Company Facts') }, { name: 'robots', content: 'noindex' }] }),
  component: KeysPage,
})

type ApiKey = {
  id: string
  prefix: string
  name: string
  owner_email: string | null
  tier: string
  scopes: string[]
  effective_rate_limit_per_min: number
  daily_quota: number | null
  created_at: string
  expires_at: string | null
  last_used_at: string | null
  status: 'active' | 'revoked' | 'expired'
}
type Created = ApiKey & { key: string }

const TOKEN_SLOT = 'opencompanyfacts.adminToken'

// sessionStorage can throw (private mode, blocked storage): the page still works, the token just is not remembered.
function readToken(): string {
  try {
    return sessionStorage.getItem(TOKEN_SLOT) ?? ''
  } catch {
    return ''
  }
}
function writeToken(v: string | null) {
  try {
    if (v) sessionStorage.setItem(TOKEN_SLOT, v)
    else sessionStorage.removeItem(TOKEN_SLOT)
  } catch {
    /* not remembered */
  }
}

async function adminFetch<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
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

const fmtDate = (v: string | null) => (v ? v.slice(0, 10) : '—')
const pill = (s: ApiKey['status']) => (s === 'active' ? 'listed' : s === 'expired' ? 'suspended' : 'delisted') as 'listed' | 'suspended' | 'delisted'

function KeysPage() {
  const tt = useT()
  const [token, setToken] = useState('')
  const [draft, setDraft] = useState('')
  const [keys, setKeys] = useState<ApiKey[] | null>(null)
  const [status, setStatus] = useState<'active' | 'all'>('active')
  const [error, setError] = useState<string | null>(null)
  const [created, setCreated] = useState<Created | null>(null)

  // hydrated: before that a click would submit the form natively, so the button stays disabled
  const [ready, setReady] = useState(false)
  useEffect(() => {
    setToken(readToken())
    setReady(true)
  }, [])

  const load = useCallback(async () => {
    if (!token) return
    try {
      const r = await adminFetch<{ items: ApiKey[] }>(token, `/v1/admin/keys?status=${status}`)
      setKeys(r.items)
      setError(null)
    } catch (e) {
      setKeys(null)
      setError((e as Error).message)
      if ((e as Error).message.includes('Admin')) {
        writeToken(null)
        setToken('')
      }
    }
  }, [token, status])

  useEffect(() => {
    void load()
  }, [load])

  const signIn = (e: React.FormEvent) => {
    e.preventDefault()
    const t = draft.trim()
    if (!t) return
    writeToken(t)
    setToken(t)
    setDraft('')
  }
  const signOut = () => {
    writeToken(null)
    setToken('')
    setKeys(null)
    setCreated(null)
  }

  const act = async (k: ApiKey, what: 'revoke' | 'rotate') => {
    if (what === 'revoke' && !window.confirm(tt(`Revoke key ${k.prefix}… (${k.name})? Clients using it stop working at once.`, `Schlüssel ${k.prefix}… (${k.name}) widerrufen? Clients, die ihn nutzen, funktionieren sofort nicht mehr.`))) return
    try {
      const r = await adminFetch<ApiKey | Created>(token, `/v1/admin/keys/${k.id}/${what}`, { method: 'POST' })
      if (what === 'rotate') setCreated(r as Created)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <Page crumbs={[{ label: tt('Home', 'Start'), to: '/' }, { label: tt('Account', 'Konto'), to: '/account' }, { label: tt('API keys', 'API-Schlüssel') }]}>
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-headline font-semibold">{tt('API keys', 'API-Schlüssel')}</h1>
          <p className="mt-2 max-w-[65ch] text-muted-foreground">
            {tt(
              'Issue keys for courses, theses and partners. Anonymous reads stay open; a key raises the rate limit by tier and adds usage metering. Only a hash of each key is stored, so a secret is shown once. See the',
              'Schlüssel für Kurse, Abschlussarbeiten und Partner ausgeben. Anonyme Lesezugriffe bleiben offen; ein Schlüssel hebt das Ratenlimit je nach Stufe an und erfasst die Nutzung. Gespeichert wird nur ein Hash jedes Schlüssels, das Geheimnis wird daher nur einmal angezeigt. Siehe den',
            )}{' '}
            <Link to="/developers" className="text-link hover:underline">{tt('developer guide', 'Entwicklerleitfaden')}</Link>.
          </p>
        </div>
        {token && (
          <Button variant="outline" onClick={signOut}>
            <LogOut aria-hidden="true" />{tt('Forget admin token', 'Admin-Token vergessen')}
          </Button>
        )}
      </header>

      {!token ? (
        <Card className="mt-6 max-w-xl p-6">
          <form method="post" onSubmit={signIn} className="grid gap-3" aria-label={tt('Admin sign-in', 'Admin-Anmeldung')}>
            <Label htmlFor="admin-token">{tt('Admin token', 'Admin-Token')}</Label>
            <Input id="admin-token" name="admin-token" type="password" autoComplete="current-password" spellCheck={false} value={draft} onChange={(e) => setDraft(e.target.value)}
              aria-describedby="admin-token-help" />
            <p id="admin-token-help" className="text-sm text-muted-foreground">
              {tt(
                'The admin token chosen when this instance was set up. It stays in this tab only and is sent with each request to manage keys.',
                'Das bei der Einrichtung dieser Instanz gewählte Admin-Token. Es bleibt nur in diesem Tab und wird mit jeder Anfrage zur Schlüsselverwaltung gesendet.',
              )}
            </p>
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <Button type="submit" disabled={!ready} className="justify-self-start">{tt('Continue', 'Weiter')}</Button>
          </form>
        </Card>
      ) : (
        <>
          {error && <p role="alert" className="mt-4 text-sm text-danger">{error}</p>}
          {created && <SecretOnce created={created} onDone={() => setCreated(null)} />}
          <CreateKey token={token} onCreated={async (c) => { setCreated(c); await load() }} onError={setError} />

          <section aria-labelledby="keys-h" className="mt-8">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 id="keys-h" className="font-display text-title font-semibold">{tt('Keys', 'Schlüssel')}</h2>
              <div className="flex items-center gap-2">
                <Label htmlFor="key-status" className="text-sm">{tt('Show', 'Anzeigen')}</Label>
                <select id="key-status" className="h-9 rounded-md border bg-background px-2 text-sm" value={status}
                  onChange={(e) => setStatus(e.target.value as 'active' | 'all')}>
                  <option value="active">{tt('Active', 'Aktive')}</option>
                  <option value="all">{tt('All, including revoked', 'Alle, auch widerrufene')}</option>
                </select>
              </div>
            </div>
            <Card className="mt-3 gap-0 overflow-x-auto p-0">
              {keys === null ? (
                <p className="p-4 text-sm text-muted-foreground" role="status">{tt('Loading keys…', 'Schlüssel werden geladen …')}</p>
              ) : keys.length === 0 ? (
                <EmptyState icon={<KeyRound className="size-5" aria-hidden="true" />} title={tt('No keys yet', 'Noch keine Schlüssel')} body={tt('Create the first key above.', 'Den ersten Schlüssel oben anlegen.')} />
              ) : (
                <table className="w-full text-sm" aria-label={tt('API keys', 'API-Schlüssel')}>
                  <thead className="text-left text-muted-foreground">
                    <tr className="border-b">
                      <th scope="col" className="px-4 py-2 font-medium">{tt('Key', 'Schlüssel')}</th>
                      <th scope="col" className="px-4 py-2 font-medium">{tt('Owner', 'Inhaber')}</th>
                      <th scope="col" className="px-4 py-2 font-medium">{tt('Tier', 'Stufe')}</th>
                      <th scope="col" className="px-4 py-2 text-right font-medium">{tt('Limit / min', 'Limit / Min.')}</th>
                      <th scope="col" className="px-4 py-2 font-medium">{tt('Last used', 'Zuletzt genutzt')}</th>
                      <th scope="col" className="px-4 py-2 font-medium">{tt('Expires', 'Läuft ab')}</th>
                      <th scope="col" className="px-4 py-2 font-medium">{tt('Status', 'Status')}</th>
                      <th scope="col" className="px-4 py-2"><span className="sr-only">{tt('Actions', 'Aktionen')}</span></th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {keys.map((k) => (
                      <tr key={k.id}>
                        <th scope="row" className="px-4 py-2 text-left font-normal">
                          <span className="block font-medium">{k.name}</span>
                          <span className="font-mono text-xs text-subtle">{k.prefix}… · {k.scopes.join(', ')}</span>
                        </th>
                        <td className="px-4 py-2">{k.owner_email}</td>
                        <td className="px-4 py-2">{k.tier}</td>
                        <td className="px-4 py-2 text-right font-mono tabular-nums">{k.effective_rate_limit_per_min ? k.effective_rate_limit_per_min.toLocaleString(numLocale()) : tt('unlimited', 'unbegrenzt')}</td>
                        <td className="px-4 py-2 font-mono text-xs">{fmtDate(k.last_used_at)}</td>
                        <td className="px-4 py-2 font-mono text-xs">{fmtDate(k.expires_at)}</td>
                        <td className="px-4 py-2"><StatusPill kind={pill(k.status)}>{k.status === 'active' ? tt('active', 'aktiv') : k.status === 'revoked' ? tt('revoked', 'widerrufen') : tt('expired', 'abgelaufen')}</StatusPill></td>
                        <td className="whitespace-nowrap px-4 py-2 text-right">
                          {k.status === 'active' && (
                            <>
                              <Button variant="ghost" size="icon" onClick={() => act(k, 'rotate')} aria-label={tt(`Rotate key ${k.name}`, `Schlüssel ${k.name} erneuern`)}>
                                <RotateCw aria-hidden="true" />
                              </Button>
                              <Button variant="ghost" size="icon" onClick={() => act(k, 'revoke')} aria-label={tt(`Revoke key ${k.name}`, `Schlüssel ${k.name} widerrufen`)}>
                                <Trash2 aria-hidden="true" />
                              </Button>
                            </>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
          </section>
        </>
      )}
    </Page>
  )
}

function CreateKey({ token, onCreated, onError }: { token: string; onCreated: (c: Created) => void; onError: (m: string) => void }) {
  const t = useT()
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [tier, setTier] = useState('standard')
  const [quota, setQuota] = useState('')
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      const c = await adminFetch<Created>(token, '/v1/admin/keys', {
        method: 'POST',
        body: JSON.stringify({ name, owner_email: email, tier, daily_quota: quota ? Number(quota) : null }),
      })
      setName('')
      setEmail('')
      setQuota('')
      onCreated(c)
    } catch (err) {
      onError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="create-h" className="mt-6">
      <h2 id="create-h" className="font-display text-title font-semibold">{t('Create a key', 'Schlüssel anlegen')}</h2>
      <Card className="mt-3 p-4">
        <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5 lg:items-end">
          <div className="grid gap-1.5 lg:col-span-2">
            <Label htmlFor="k-name">{t('Name', 'Name')}</Label>
            <Input id="k-name" name="key-name" autoComplete="off" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} placeholder={t('e.g. Course FIN 301, winter term…', 'z. B. Kurs FIN 301, Wintersemester …')} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="k-email">{t('Owner e-mail', 'E-Mail des Inhabers')}</Label>
            <Input id="k-email" name="email" type="email" autoComplete="email" spellCheck={false} required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="k-tier">{t('Tier', 'Stufe')}</Label>
            <select id="k-tier" className="h-9 rounded-md border bg-background px-2 text-sm" value={tier} onChange={(e) => setTier(e.target.value)}>
              <option value="standard">Standard · 1,200/min</option>
              <option value="research">{t('Research', 'Forschung')} · 3,000/min</option>
              <option value="enterprise">Enterprise · 6,000/min</option>
            </select>
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="k-quota">{t('Daily quota (optional)', 'Tageskontingent (optional)')}</Label>
            <Input id="k-quota" name="quota" autoComplete="off" type="number" min={1} inputMode="numeric" value={quota} onChange={(e) => setQuota(e.target.value)} />
          </div>
          <Button type="submit" disabled={busy} className="justify-self-start lg:col-span-5">
            <KeyRound aria-hidden="true" />{busy ? t('Creating…', 'Wird angelegt …') : t('Create key', 'Schlüssel anlegen')}
          </Button>
        </form>
      </Card>
    </section>
  )
}

function SecretOnce({ created, onDone }: { created: Created; onDone: () => void }) {
  const t = useT()
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(created.key)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <Card className="mt-6 border-success/50 p-4" role="region" aria-label={t('New API key', 'Neuer API-Schlüssel')}>
      <h2 className="font-semibold">{t(`Key for ${created.name} created`, `Schlüssel für ${created.name} angelegt`)}</h2>
      <p className="mt-1 text-sm text-muted-foreground">{t('Copy it now. It is not stored and cannot be shown again. Keep it in an environment variable, never in code.', 'Jetzt kopieren. Er wird nicht gespeichert und kann nicht erneut angezeigt werden. In einer Umgebungsvariablen aufbewahren, nie im Code.')}</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <code className="break-all rounded bg-muted px-2 py-1 font-mono text-sm" data-testid="new-key">{created.key}</code>
        <Button variant="outline" size="sm" onClick={copy}>
          {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}{copied ? t('Copied', 'Kopiert') : t('Copy', 'Kopieren')}
        </Button>
        <Button variant="ghost" size="sm" onClick={onDone}>{t('Done', 'Fertig')}</Button>
      </div>
    </Card>
  )
}
