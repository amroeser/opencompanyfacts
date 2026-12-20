/**
 * The agent files of the API on the web app's own origin: /llms.txt, /llms-full.txt, /.well-known/mcp and the
 * Markdown twin of a company page (/companies/<slug>.md, answered by the server handler of routes/companies.$slug.index.tsx).
 * The API generates them (app/routers/agent_discovery.py); the web server only passes them through, so an agent that
 * starts at the web address finds the same files.
 */
import { API_URL } from '#/lib/api'

/** API base for requests from the web server: OCF_API_INTERNAL_URL when the server reaches the API on another
 *  address than browsers do (a container network; then set OPENCOMPANYFACTS_PUBLIC_API on the API so its links
 *  stay public), else the public VITE_API_URL. */
function apiBase(): string {
  const internal = typeof process !== 'undefined' ? process.env.OCF_API_INTERNAL_URL : undefined
  return (internal || API_URL).replace(/\/+$/, '')
}

const PASS = ['content-type', 'cache-control', 'link'] as const

export async function proxyAgentFile(path: string, request: Request): Promise<Response> {
  try {
    const res = await fetch(`${apiBase()}${path}`, {
      headers: { Accept: request.headers.get('accept') ?? '*/*', 'Accept-Language': request.headers.get('accept-language') ?? 'en' },
      signal: AbortSignal.timeout(20_000),
    })
    const headers = new Headers()
    for (const h of PASS) {
      const v = res.headers.get(h)
      if (v) headers.set(h, v)
    }
    return new Response(res.body, { status: res.status, headers })
  } catch {
    return new Response('The API is not reachable right now. Try again in a minute.\n', {
      status: 502,
      headers: { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' },
    })
  }
}
