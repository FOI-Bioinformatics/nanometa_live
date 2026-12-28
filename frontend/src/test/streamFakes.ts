// Fakes for the three browser APIs the shared event stream uses. Several
// openStream calls in one test behave as several tabs of one browser profile:
// they share one lock manager and one set of channels.

import { vi } from 'vitest'

type Grant = () => unknown

interface LockRequest {
  name: string
  callback: Grant
  resolve: (value: unknown) => void
  reject: (reason: unknown) => void
}

// One holder per lock name, a FIFO queue behind it, release when the holder's
// returned promise settles, and an AbortSignal that removes a request still
// waiting in the queue (it has no effect on a granted request, as in the spec).
export class FakeLockManager {
  private holders = new Map<string, LockRequest>()
  private queues = new Map<string, LockRequest[]>()

  request(name: string, optionsOrCallback: { signal?: AbortSignal } | Grant, maybeCallback?: Grant): Promise<unknown> {
    const callback = typeof optionsOrCallback === 'function' ? optionsOrCallback : maybeCallback
    const options = typeof optionsOrCallback === 'function' ? {} : optionsOrCallback
    if (!callback) throw new TypeError('a lock request needs a callback')
    return new Promise((resolve, reject) => {
      const req: LockRequest = { name, callback, resolve, reject }
      if (options.signal?.aborted) {
        reject(new DOMException('The request was aborted.', 'AbortError'))
        return
      }
      options.signal?.addEventListener('abort', () => {
        const queue = this.queues.get(name) ?? []
        const at = queue.indexOf(req)
        if (at >= 0) {
          queue.splice(at, 1)
          reject(new DOMException('The request was aborted.', 'AbortError'))
        }
      })
      if (this.holders.has(name)) {
        this.queues.set(name, [...(this.queues.get(name) ?? []), req])
      } else {
        this.grant(req)
      }
    })
  }

  /** The number of requests holding or waiting for the lock. */
  pending(name: string): number {
    return (this.holders.has(name) ? 1 : 0) + (this.queues.get(name)?.length ?? 0)
  }

  isHeld(name: string): boolean {
    return this.holders.has(name)
  }

  private grant(req: LockRequest) {
    this.holders.set(req.name, req)
    // The callback runs in a later task in a browser; a microtask is enough
    // to keep the grant asynchronous and is not affected by fake timers.
    void Promise.resolve().then(async () => {
      try {
        req.resolve(await req.callback())
      } catch (err) {
        req.reject(err)
      } finally {
        this.release(req.name)
      }
    })
  }

  private release(name: string) {
    this.holders.delete(name)
    const next = this.queues.get(name)?.shift()
    if (next) this.grant(next)
  }
}

// Delivers to every other open instance of the same name, never to the sender,
// asynchronously (a microtask), as a browser does.
export class FakeBroadcastChannel {
  static instances: FakeBroadcastChannel[] = []
  onmessage: ((e: MessageEvent) => void) | null = null
  closed = false
  readonly name: string

  constructor(name: string) {
    this.name = name
    FakeBroadcastChannel.instances.push(this)
  }

  postMessage(data: unknown) {
    if (this.closed) throw new DOMException('The channel is closed.', 'InvalidStateError')
    for (const other of FakeBroadcastChannel.instances) {
      if (other === this || other.closed || other.name !== this.name) continue
      void Promise.resolve().then(() => {
        if (!other.closed) other.onmessage?.(new MessageEvent('message', { data }))
      })
    }
  }

  close() {
    this.closed = true
  }
}

export class FakeEventSource {
  static readonly CONNECTING = 0
  static readonly OPEN = 1
  static readonly CLOSED = 2
  static instances: FakeEventSource[] = []
  /** The number of constructions still to fail, as a browser may throw on a bad URL. */
  static throwOnConstruct = 0
  readyState = FakeEventSource.CONNECTING
  private listeners = new Map<string, Array<(e: MessageEvent) => void>>()
  readonly url: string

  constructor(url: string) {
    if (FakeEventSource.throwOnConstruct > 0) {
      FakeEventSource.throwOnConstruct--
      throw new DOMException('The EventSource could not be created.', 'SyntaxError')
    }
    this.url = url
    FakeEventSource.instances.push(this)
  }

  addEventListener(type: string, fn: (e: MessageEvent) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), fn])
  }

  /** Deliver one server event of the given type. */
  emit(type: string, data = '{}') {
    if (this.readyState === FakeEventSource.CLOSED) throw new Error('emit on a closed EventSource')
    this.readyState = FakeEventSource.OPEN
    for (const fn of this.listeners.get(type) ?? []) fn(new MessageEvent(type, { data }))
  }

  /** An error; `forGood` is the browser giving up (readyState CLOSED). */
  fail(forGood: boolean) {
    this.readyState = forGood ? FakeEventSource.CLOSED : FakeEventSource.CONNECTING
    for (const fn of this.listeners.get('error') ?? []) fn(new MessageEvent('error'))
  }

  close() {
    this.readyState = FakeEventSource.CLOSED
  }

  static open(): FakeEventSource[] {
    return FakeEventSource.instances.filter((s) => s.readyState !== FakeEventSource.CLOSED)
  }
}

export interface StreamFakes {
  locks: FakeLockManager
  sources: typeof FakeEventSource
  channels: typeof FakeBroadcastChannel
}

/**
 * Install the fakes on the global scope. `sharing: false` leaves Web Locks
 * and BroadcastChannel out, as on a page served from a non-secure origin.
 * Undo with `uninstallStreamFakes()` (or `vi.unstubAllGlobals()`).
 */
export function installStreamFakes({ sharing = true }: { sharing?: boolean } = {}): StreamFakes {
  FakeEventSource.instances = []
  FakeEventSource.throwOnConstruct = 0
  FakeBroadcastChannel.instances = []
  const locks = new FakeLockManager()
  vi.stubGlobal('EventSource', FakeEventSource)
  vi.stubGlobal('BroadcastChannel', sharing ? FakeBroadcastChannel : undefined)
  Object.defineProperty(navigator, 'locks', { configurable: true, value: sharing ? locks : undefined })
  return { locks, sources: FakeEventSource, channels: FakeBroadcastChannel }
}

export function uninstallStreamFakes() {
  vi.unstubAllGlobals()
  Object.defineProperty(navigator, 'locks', { configurable: true, value: undefined })
}

/** Let pending microtasks (lock grants, channel deliveries) run. */
export async function flushMicrotasks(rounds = 5) {
  for (let i = 0; i < rounds; i++) await Promise.resolve()
}
