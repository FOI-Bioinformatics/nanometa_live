// A stubbed fetch that answers by method and path, and the requests it saw:
// for the pages whose writes are told apart by method (the Configuration
// page, the header's offline switch).

import { vi } from 'vitest'

export type Handler = (url: URL, init: RequestInit) => Response | Promise<Response>
export type Routes = Record<string, Handler>

/** An answer of `body` with HTTP `code`. */
export const json = (body: unknown, code = 200): Handler => () => Response.json(body, { status: code })

/**
 * Replace fetch: `routes` by "METHOD /path" under /api/v1, the path decoded
 * ("/config/presets/Field kit") and its query string apart; any other
 * request rejects.
 */
export function serve(routes: Routes) {
  const fn = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(String(input), 'http://127.0.0.1')
    const route = routes[`${init.method ?? 'GET'} ${decodeURIComponent(url.pathname).replace(/^\/api\/v1/, '')}`]
    if (!route) throw new TypeError(`no answer for ${init.method ?? 'GET'} ${String(input)}`)
    return route(url, init)
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

/** The requests made to "METHOD /path", with their URL and body. */
export function requests(fn: ReturnType<typeof serve>, key: string): { url: URL; body: unknown }[] {
  return fn.mock.calls
    .map(([input, init]) => ({ url: new URL(String(input), 'http://127.0.0.1'), init: (init ?? {}) as RequestInit }))
    .filter(({ url, init }) => `${init.method ?? 'GET'} ${decodeURIComponent(url.pathname).replace(/^\/api\/v1/, '')}` === key)
    .map(({ url, init }) => ({ url, body: typeof init.body === 'string' ? JSON.parse(init.body) : undefined }))
}

/** An answer that waits until `release` is called: a request still in flight. */
export function held(answer: () => Response): { handler: Handler; release: () => void } {
  let release = () => {}
  const waiting = new Promise<void>((resolve) => { release = resolve })
  return { handler: async () => { await waiting; return answer() }, release: () => release() }
}
