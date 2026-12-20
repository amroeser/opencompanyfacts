/** Saved searches: stored per API key owner at /v1/me/saved-searches. The key comes from the account page
 *  (sessionStorage slot 'opencompanyfacts.apiKey', this tab only) and is sent in the X-API-Key header, never in a URL. */
import { API_URL } from '#/lib/api'
import { apiFetch } from '#/lib/i18n'

export const KEY_SLOT = 'opencompanyfacts.apiKey'

export type SavedKind = 'passages' | 'filings' | 'companies' | 'screener'
export interface SavedSearch {
  id: string; name: string; kind: SavedKind; params: Record<string, string | number | boolean | string[]>
  saved_at: string; api_version: string | null; api_path: string; web_path: string
}

export function readKey(): string {
  try {
    return sessionStorage.getItem(KEY_SLOT) ?? ''
  } catch {
    return ''
  }
}

async function call<T>(key: string, path: string, init: RequestInit = {}): Promise<T> {
  const res = await apiFetch(`${API_URL}${path}`, { ...init, headers: { 'X-API-Key': key, 'Content-Type': 'application/json', ...(init.headers ?? {}) } })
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
  return (res.status === 204 ? undefined : await res.json()) as T
}

export const listSaved = (key: string) => call<SavedSearch[]>(key, '/v1/me/saved-searches')
export const createSaved = (key: string, body: { name: string; kind: SavedKind; params: SavedSearch['params'] }) =>
  call<SavedSearch>(key, '/v1/me/saved-searches', { method: 'POST', body: JSON.stringify(body) })
/** keepalive: the request still goes out when it is sent while the page is being left */
export const deleteSaved = (key: string, id: string) => call<void>(key, `/v1/me/saved-searches/${id}`, { method: 'DELETE', keepalive: true })
