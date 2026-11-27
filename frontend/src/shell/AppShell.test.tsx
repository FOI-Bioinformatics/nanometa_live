import { act, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderApp, type Seed } from '../test/render'
import { flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'

const seed: Seed = {
  runStatus: fixture('run_status', 'running_realtime'),
  verdict: fixture('verdict', 'action_required'),
  samples: fixture('samples', 'two'),
  readiness: fixture('readiness', 'ready'),
}

describe('AppShell', () => {
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('renders the strip on every route', async () => {
    for (const url of ['/', '/catalogue']) {
      installStreamFakes()
      const { unmount } = await renderApp({ seed, url })
      expect(screen.getByRole('banner')).toBeInTheDocument()
      expect(screen.getByRole('navigation')).toBeInTheDocument()
      expect(screen.getByRole('main')).toBeInTheDocument()
      expect(screen.getByRole('link', { name: /verdict/i })).toHaveTextContent('ACTION REQUIRED')
      expect(screen.getByText(seed.runStatus?.header.details as string)).toBeInTheDocument()
      unmount()
      uninstallStreamFakes()
    }
  })

  it('links to the current interface with a normal page load', async () => {
    installStreamFakes()
    await renderApp({ seed })
    const link = screen.getByRole('link', { name: 'Current interface' })
    expect(link.getAttribute('href')).toBe('/')
  })

  it('marks server data stale while the connection is lost', async () => {
    installStreamFakes({ sharing: false })
    await renderApp({ seed, answers: {} })            // the health probe fails
    await act(async () => flushMicrotasks())
    expect(screen.getByText('Connection to the server lost')).toBeInTheDocument()
    // Each data component keeps its last answer and says it is not current.
    expect(screen.getAllByText('Not current').length).toBe(5)
    expect(screen.getByRole('link', { name: /verdict/i })).toHaveTextContent('ACTION REQUIRED')
  })

  it('announces the loss once: only the connection notice changes among the live regions', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes({ sharing: false })
    let healthy = true
    const ok = (body: unknown) => () => Response.json(body)
    const { container } = await renderApp({
      seed,
      answers: {
        '/health': () => (healthy ? Response.json({ status: 'ok' }) : new Response('no', { status: 503 })),
        '/run/status': ok(seed.runStatus), '/verdict': ok(seed.verdict),
        '/samples': ok(seed.samples), '/run/readiness': ok(seed.readiness),
      },
    })
    await act(async () => { await vi.advanceTimersByTimeAsync(0) })
    expect(screen.getByText('Refreshing every 10 s')).toBeInTheDocument()        // polling, five components mounted
    const liveRegions = () => [...container.ownerDocument.querySelectorAll<HTMLElement>(
      '[aria-live], [role="status"], [role="alert"], [role="log"]')]
    const before = new Map(liveRegions().map((el) => [el, el.textContent]))
    healthy = false
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    expect(screen.getByText('Connection to the server lost')).toBeInTheDocument()
    expect(screen.getAllByText('Not current').length).toBe(5)
    const changed = liveRegions().filter((el) => before.get(el) !== el.textContent)
    expect(changed).toHaveLength(1)
    expect(changed[0]).toHaveTextContent('Connection to the server lost')
  })
})
