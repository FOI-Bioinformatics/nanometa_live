import { act, fireEvent, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderApp, type Seed } from '../test/render'
import { flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'

const seed: Seed = {
  runStatus: fixture('run_status', 'running_realtime'),
  verdict: fixture('verdict', 'action_required'),
  samples: fixture('samples', 'two'),
  readiness: fixture('readiness', 'ready'),
  alerts: fixture('alerts', 'mixed_tiers'),
}

describe('AppShell', () => {
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  // /catalogue renders every catalogue entry (more than 400): 6 s alone, and 21 s beside the browser suite at load 17.
  it('renders the strip on every route', async () => {
    for (const url of ['/', '/catalogue']) {
      installStreamFakes()
      const { unmount } = await renderApp({ seed, url })
      // Within the banner: the catalogue's own entries contain strips and details lines too.
      const banner = screen.getByRole('banner')
      expect(screen.getByRole('navigation', { name: 'Pages' })).toBeInTheDocument()
      expect(screen.getByRole('main')).toBeInTheDocument()
      expect(within(banner).getByRole('link', { name: /verdict/i })).toHaveTextContent('ACTION REQUIRED')
      expect(within(banner).getByText(seed.runStatus?.header.details as string)).toBeInTheDocument()
      unmount()
      uninstallStreamFakes()
    }
  }, 90_000)

  // Drawn over the page (shell.css); in the header's flow a notice that
  // arrived moved the page under the pointer.
  it('holds every notice region in the one stack over the page, inside the banner', async () => {
    installStreamFakes()
    await renderApp({ seed })
    const banner = screen.getByRole('banner')
    const regions = [...banner.querySelectorAll('.nm-run-notices')]
    expect(regions.length).toBeGreaterThanOrEqual(4)
    for (const region of regions) expect(region.parentElement).toHaveClass('nm-notice-stack')
  })

  // The button is drawn in a narrow window only (shell.css): hidden here, so
  // it has no computed name and is found by its class.
  it('opens the navigation from a button that states it, and closes it on Escape and on a page', async () => {
    installStreamFakes()
    const { router } = await renderApp({ seed })
    const user = userEvent.setup()
    const button = document.querySelector('.nm-burger') as HTMLButtonElement
    expect(button).toHaveAttribute('aria-label', 'Pages menu')
    const nav = screen.getByRole('navigation', { name: 'Pages' })
    const body = nav.parentElement as HTMLElement
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(button).toHaveAttribute('aria-controls', nav.id)
    expect(body).not.toHaveAttribute('data-nav-open')

    fireEvent.click(button)
    expect(button).toHaveAttribute('aria-expanded', 'true')
    expect(body).toHaveAttribute('data-nav-open')
    expect(within(nav).getByRole('link', { name: 'Dashboard' })).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(button).toHaveFocus()

    fireEvent.click(button)
    await user.click(within(nav).getByRole('link', { name: 'Reports' }))
    expect(router.state.location.pathname).toMatch(/reports$/)
    expect(button).toHaveAttribute('aria-expanded', 'false')
    expect(body).not.toHaveAttribute('data-nav-open')
  })

  it('links to the current interface with a normal page load', async () => {
    installStreamFakes()
    await renderApp({ seed })
    const link = screen.getByRole('link', { name: 'Current interface' })
    expect(link.getAttribute('href')).toBe('/')
  })

  it('marks server data stale while the connection is lost, with one statement of the loss', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    vi.setSystemTime(new Date(2026, 10, 27, 16, 40, 2))
    installStreamFakes({ sharing: false })
    const { container } = await renderApp({ seed, answers: {} })            // the health probe fails
    await act(async () => flushMicrotasks())
    expect(screen.getAllByText(/Connection to the server lost/)).toHaveLength(1)
    // The notice sits directly above the strip.
    const notice = screen.getByText(/Connection to the server lost/).closest('[role="status"]') as HTMLElement
    const strip = screen.getByRole('link', { name: /verdict/i })
    expect(notice.nextElementSibling?.contains(strip)).toBe(true)
    // The strip leads with a "Not current" mark before its title, and keeps its verdict.
    const mark = strip.querySelector('[data-stale-mark]') as HTMLElement
    expect(mark).toHaveTextContent(/^Not current, received 16:40:02$/)
    expect(mark.compareDocumentPosition(screen.getByText('ACTION REQUIRED', { selector: '.nm-strip-title' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // Each top-bar item (run state, throughput, readiness, sample) has an
    // icon-only mark named with the same words, which are also its tooltip.
    const bar = container.querySelector('.nm-topbar') as HTMLElement
    const compact = within(bar).getAllByRole('img', { name: 'Not current, received 16:40:02' })
    expect(compact).toHaveLength(4)
    for (const m of compact) {
      expect(m.textContent).toBe('')
      expect(m.getAttribute('title')).toBe('Not current, received 16:40:02')
    }
    expect(within(bar).queryByText('Not current')).toBeNull()
    // The details line keeps its text and carries no mark.
    const details = container.querySelector('.nm-details') as HTMLElement
    expect(details).toHaveTextContent(seed.runStatus?.header.details as string)
    expect(details.querySelector('[data-stale-mark]')).toBeNull()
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
        '/alerts': ok(seed.alerts),
        '/dashboard': ok(fixture('dashboard', 'waiting_for_first_batch')),
        '/dashboard/samples': ok(fixture('dashboard_samples', 'every_status')),
        '/run/notices': ok(fixture('notices', 'running_with_backlog')),
      },
    })
    await act(async () => { await vi.advanceTimersByTimeAsync(0) })
    expect(screen.getByText('Refreshing every 10 s')).toBeInTheDocument()        // polling, five components mounted
    const liveRegions = () => [...container.ownerDocument.querySelectorAll<HTMLElement>(
      '[aria-live], [role="status"], [role="alert"], [role="log"]')]
    const before = new Map(liveRegions().map((el) => [el, el.textContent]))
    healthy = false
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
    expect(screen.getByText(/Connection to the server lost/)).toBeInTheDocument()
    // The strip and four bar items; the page below (the Dashboard) marks its own.
    const header = container.querySelector('.nm-banner') as HTMLElement
    expect(header.querySelectorAll('[data-stale-mark]')).toHaveLength(5)
    const changed = liveRegions().filter((el) => before.get(el) !== el.textContent)
    expect(changed).toHaveLength(1)
    expect(changed[0]).toHaveTextContent('Connection to the server lost')
  })

  it("the offline switch's notice sits in the banner's flow after the run details, never over the verdict strip", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes({ sharing: false })
    const ok = (body: unknown) => () => Response.json(body)
    const changed = structuredClone(fixture('configuration', 'offline'))
    changed.notice = { title: 'SENTINEL offline title', message: 'SENTINEL offline message', level: 'info' }
    const { container } = await renderApp({
      seed,
      answers: {
        '/health': ok({ status: 'ok' }),
        '/run/status': ok(seed.runStatus), '/verdict': ok(seed.verdict),
        '/samples': ok(seed.samples), '/run/readiness': ok(seed.readiness),
        '/alerts': ok(seed.alerts),
        '/dashboard': ok(fixture('dashboard', 'waiting_for_first_batch')),
        '/dashboard/samples': ok(fixture('dashboard_samples', 'every_status')),
        '/run/notices': ok(fixture('notices', 'running_with_backlog')),
        '/config/offline': ok(changed),
      },
    })
    await act(async () => { await vi.advanceTimersByTimeAsync(0) })
    act(() => { screen.getByRole('switch', { name: 'Offline' }).click() })
    const message = await screen.findByText('SENTINEL offline message')
    const banner = container.querySelector('.nm-banner') as HTMLElement
    const details = container.querySelector('.nm-details') as HTMLElement
    const strip = container.querySelector('.nm-strip') as HTMLElement
    const region = message.closest('[role="status"]') as HTMLElement
    // In the banner, not in the top bar, and after the run details (so after the strip).
    expect(banner.contains(region)).toBe(true)
    expect(region.closest('.nm-topbar')).toBeNull()
    expect(details.compareDocumentPosition(region) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(strip.compareDocumentPosition(region) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // No ancestor of the notice up to the banner is placed out of the flow.
    for (let el: HTMLElement | null = region; el !== null && el !== banner; el = el.parentElement) {
      expect(getComputedStyle(el).position).not.toBe('absolute')
    }
  })
})
