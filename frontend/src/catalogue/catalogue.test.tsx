import { MantineProvider } from '@mantine/core'
import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderApp, type Seed } from '../test/render'
import { FakeBroadcastChannel, FakeEventSource, flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { colorSchemeManager, cssVariablesResolver, theme } from '../theme/theme'
import { CataloguePage } from './CataloguePage'
import { entries, fixtureId, groups } from './entries'

const ids = entries.map((e) => e.id)
const byId = (id: string) => {
  const entry = entries.find((e) => e.id === id)
  if (!entry) throw new Error(`no entry ${id}`)
  return entry
}

// Every component that reads one query, by the id its entries start with.
const DATA_COMPONENTS = ['verdict-banner', 'verdict-strip', 'alert-panel', 'alert-samples', 'sample-list',
  'header', 'readiness-badge', 'sample-select']

async function settle() {
  // The entries' routers resolve their location asynchronously.
  for (let i = 0; i < 3; i++) await act(async () => flushMicrotasks())
}

function inMantine(node: React.ReactNode, scheme: 'light' | 'dark' = 'light') {
  return (
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} forceColorScheme={scheme} env="test">
      {node}
    </MantineProvider>
  )
}

async function renderEntry(id: string, scheme: 'light' | 'dark' = 'light') {
  const view = render(inMantine(byId(id).render(), scheme))
  await settle()
  return view
}

describe('catalogue entries', () => {
  it('has a banner and a strip entry for every verdict fixture', () => {
    for (const name of index.verdict) {
      expect(ids).toContain(fixtureId('verdict-banner', name))
      expect(ids).toContain(fixtureId('verdict-strip', name))
    }
  })

  it('has an alert panel entry for every alerts fixture', () => {
    for (const name of index.alerts) expect(ids).toContain(fixtureId('alert-panel', name))
  })

  it('has a header entry for every run_status fixture, a readiness entry for every readiness fixture, a sample list entry for both samples fixtures', () => {
    for (const name of index.run_status) expect(ids).toContain(fixtureId('header', name))
    for (const name of index.readiness) expect(ids).toContain(fixtureId('readiness-badge', name))
    expect(index.samples).toHaveLength(2)
    for (const name of index.samples) {
      expect(ids).toContain(fixtureId('sample-list', name))
      expect(ids).toContain(fixtureId('sample-select', name))
    }
  })

  it('has loading, stale and error entries for every data component', () => {
    for (const component of DATA_COMPONENTS) {
      for (const state of ['loading', 'stale', 'error']) expect(ids).toContain(`${component}/${state}`)
    }
  })

  it('keeps a fixture named like a state apart from that state', () => {
    expect(index.run_status).toContain('error')
    expect(fixtureId('header', 'error')).toBe('header/fixture.error')
    expect(byId('header/fixture.error').source).toBe('Fixture run_status.error')
    expect(byId('header/error').source).toMatch(/^State: error/)
    expect(fixtureId('header', 'standby')).toBe('header/standby')
  })

  it('has an entry for each connection notice state', () => {
    for (const state of ['live', 'polling', 'lost', 'lost-before-data']) expect(ids).toContain(`connection-notice/${state}`)
  })

  it('gives every entry a unique id under a known group, and names what it is drawn from', () => {
    expect(new Set(ids).size).toBe(ids.length)
    expect(new Set(entries.map((e) => e.title)).size).toBe(entries.length)
    const known = new Set(groups.map((g) => g.id))
    for (const e of entries) {
      expect(known.has(e.group), e.id).toBe(true)
      expect(e.id.startsWith(`${e.group}/`), e.id).toBe(true)
      expect(e.source, e.id).not.toBe('')
    }
    for (const name of index.verdict) expect(byId(fixtureId('verdict-banner', name)).source).toContain(`verdict.${name}`)
  })

  it.each(['light', 'dark'] as const)('renders every entry without throwing, in the %s theme', async (scheme) => {
    installStreamFakes()
    try {
      for (const entry of entries) {
        const { container, unmount } = render(inMantine(entry.render(), scheme))
        await settle()
        expect(container.querySelector('[data-entry-error]'), entry.id).toBeNull()
        const drawn = (container.textContent ?? '').trim() !== '' || container.querySelector('[data-skeleton]') !== null
        // Only an entry whose caption says so may be blank.
        expect(drawn || entry.caption !== undefined, entry.id).toBe(true)
        unmount()
      }
    } finally {
      uninstallStreamFakes()
    }
  }, 60_000)
})

describe('catalogue states', () => {
  it('shows each verdict fixture verbatim in its banner entry', async () => {
    for (const name of index.verdict) {
      const { unmount } = await renderEntry(fixtureId('verdict-banner', name))
      const body = fixture('verdict', name)
      expect(screen.getByRole('heading', { name: body.verdict.title })).toBeInTheDocument()
      unmount()
    }
  })

  it('marks the stale entries as not current and the error entries as failed, with no data', async () => {
    let view = await renderEntry('verdict-banner/stale')
    expect(view.container.querySelector('[data-stale-mark]')).not.toBeNull()
    expect(screen.getByRole('heading', { name: fixture('verdict', 'action_required').verdict.title })).toBeInTheDocument()
    view.unmount()
    view = await renderEntry('verdict-banner/error')
    expect(screen.getByRole('alert')).toHaveTextContent('The verdict could not be loaded')
    view.unmount()
    view = await renderEntry('verdict-banner/loading')
    expect(view.container.querySelector('[data-skeleton]')).not.toBeNull()
    view.unmount()
  })

  it('shows the samples behind "+N more" opened, with the full list and display names', async () => {
    const card = fixture('alerts', 'capped_129').panel.cards[0]
    await renderEntry('alert-samples/opened')
    const more = screen.getByRole('button', { name: `+${card.sample_count - card.samples.length} more` })
    expect(more).toHaveAttribute('aria-expanded', 'true')
    const region = screen.getByRole('region', { name: `All ${card.sample_count} samples (sorted by read count)` })
    const rows = within(region).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(card.sample_count)
    expect(rows[0]).toHaveTextContent(card.samples[0].display_name)
  })

  it('shows the full list as no longer available', async () => {
    await renderEntry('alert-samples/gone')
    expect(screen.getByRole('alert')).toHaveTextContent('This list is no longer available')
  })

  it('says in a caption, outside the frame, that the empty alert panel shows nothing', async () => {
    const entry = byId('alert-panel/empty')
    expect(entry.caption).toMatch(/shows nothing/)
    render(inMantine(<CataloguePage />))
    await settle()
    const article = document.getElementById('alert-panel/empty') as HTMLElement
    const frame = article.querySelector('[data-entry-frame]') as HTMLElement
    expect(frame.textContent).toBe('')
    const caption = within(article).getByText(entry.caption as string, { exact: false })
    expect(frame.contains(caption)).toBe(false)
  })
})

describe('catalogue page', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('opens no event stream, takes no lock and makes no request, also when Retry is pressed', async () => {
    const request = vi.spyOn(navigator.locks, 'request')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    render(inMantine(<CataloguePage />))
    await settle()
    for (const retry of screen.getAllByRole('button', { name: 'Retry' })) await userEvent.click(retry)
    await settle()
    expect(FakeEventSource.instances).toHaveLength(0)
    expect(FakeBroadcastChannel.instances).toHaveLength(0)
    expect(request).not.toHaveBeenCalled()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('lists every group in its contents and gives every entry its id as an anchor and as text', async () => {
    render(inMantine(<CataloguePage />))
    await settle()
    expect(screen.getByRole('heading', { level: 1, name: 'Component catalogue' })).toBeInTheDocument()
    const contents = screen.getByRole('navigation', { name: 'Catalogue contents' })
    for (const g of groups) {
      expect(within(contents).getByRole('link', { name: g.title }).getAttribute('href')).toBe(`#${g.id}`)
      expect(screen.getByRole('heading', { level: 2, name: g.title })).toBeInTheDocument()
    }
    for (const e of entries) {
      const article = document.getElementById(e.id) as HTMLElement
      expect(article, e.id).not.toBeNull()
      expect(within(article).getByRole('link', { name: e.id }).getAttribute('href')).toBe(`#${e.id}`)
      expect(within(article).getByRole('heading', { level: 3, name: e.title })).toBeInTheDocument()
    }
  })

  it('switches the whole page between the light and the dark theme', async () => {
    render(
      <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} colorSchemeManager={colorSchemeManager}
        defaultColorScheme="light" env="test">
        <CataloguePage />
      </MantineProvider>,
    )
    await settle()
    const scheme = () => document.documentElement.getAttribute('data-mantine-color-scheme')
    expect(scheme()).toBe('light')
    await userEvent.click(screen.getByRole('button', { name: 'Show the dark theme' }))
    expect(scheme()).toBe('dark')
    await userEvent.click(screen.getByRole('button', { name: 'Show the light theme' }))
    expect(scheme()).toBe('light')
  })
})

describe('catalogue route', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('is served at /catalogue inside the shell and is marked as the current page', async () => {
    const seed: Seed = { runStatus: fixture('run_status', 'standby'), verdict: fixture('verdict', 'standby'),
      samples: fixture('samples', 'two'), readiness: fixture('readiness', 'ready'), alerts: fixture('alerts', 'empty') }
    await renderApp({ seed, url: '/catalogue' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Component catalogue' })).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Pages' })
    expect(within(nav).getByRole('link', { name: 'Component catalogue' })).toHaveAttribute('aria-current', 'page')
  })
})
