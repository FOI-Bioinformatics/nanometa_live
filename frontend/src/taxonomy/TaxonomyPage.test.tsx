import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { TaxonomyResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { tokens } from '../theme/tokens'
import { COLOR_OPTIONS, DOMAIN_OPTIONS, HEIGHT_OPTIONS, LEVEL_OPTIONS, MAX_TAXA_OPTIONS, OWN_WORDS, WORDS } from './words'

// The partial bundle is replaced by a recorder: jsdom cannot lay out a plot,
// and these tests are about what the page hands to plotly.
const plotly = vi.hoisted(() => ({
  react: vi.fn(async (el: HTMLElement & { on?: unknown }) => {
    el.on = () => {}
    return el
  }),
  purge: vi.fn(),
  Plots: { resize: vi.fn(async () => {}) },
}))
vi.mock('../charts/plotly', () => ({ default: plotly }))

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    ...extra,
  }
}

const sankey = fixture('taxonomy', 'sankey')
const main = () => screen.getByRole('main')
const count = (url: string) => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === url).length
const pending = () => new Promise<Response>(() => {})

/** A copy of `body` with these settings applied. */
function withSettings(body: TaxonomyResponse, settings: Partial<TaxonomyResponse['view']['settings']>): TaxonomyResponse {
  return { ...body, view: { ...body.view, settings: { ...body.view.settings, ...settings } } }
}

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

async function drawn() {
  await waitFor(() => expect(plotly.react).toHaveBeenCalled())
}

describe('TaxonomyPage', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    localStorage.clear()
    plotly.react.mockClear()
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it('draws the figure the API sends and its caption, legend and notes verbatim', async () => {
    const body = fixture('taxonomy', 'unreadable_report')
    await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(body) }) })
    await drawn()
    const [, data, layout] = plotly.react.mock.calls[0] as unknown as [HTMLElement, unknown[], Record<string, unknown>]
    const figure = body.view.figure as { data: unknown[]; layout: Record<string, unknown> }
    expect(data).toEqual(figure.data)
    expect(layout.height).toBe(figure.layout.height)
    const chart = within(main()).getByRole('figure', { name: WORDS.chartTitle })
    expect(chart).toBeInTheDocument()
    expect(within(main()).getByRole('heading', { name: WORDS.chartTitle })).toBeInTheDocument()
    expect(within(main()).getByText(body.view.caption)).toBeInTheDocument()
    const legend = within(main()).getByRole('list', { name: body.view.legend_title })
    expect(within(legend).getAllByRole('listitem').map((li) => li.textContent)).toEqual(body.view.legend.map((i) => i.label))
    const note = within(main()).getByText(body.view.notes[0])
    const box = note.closest('[data-tone]') as HTMLElement
    expect(box.getAttribute('data-tone')).toBe('caution')
    // The page's parts in the order of the current interface; Export follows
    // the controls, as Dash ends its controls row with it (plan 4c).
    const order = [...main().querySelectorAll('[data-tax-part]')].map((el) => el.getAttribute('data-tax-part'))
    expect(order).toEqual(['heading', 'controls', 'export', 'chart', 'help'])
  })

  it("shows the applied settings, not the URL's", async () => {
    // The URL asks for other values than the server applied, valid ones and
    // malformed ones; none of the applied values is a select's first option,
    // which a browser would show for a value that matches no option.
    const applied = withSettings(sankey, {
      view: 'sunburst', color: 'tableau', height: '800', preset: 'clinical', levels: ['F', 'G', 'S'],
      max_taxa: 30, min_reads: 42, domains: ['Archaea', 'Viruses'],
    })
    for (const [url, path] of [
      ['/taxonomy?view=sankey&max_taxa=5&min_reads=7&color=dark&height=1500&preset=overview&domains=Bacteria',
        '/taxonomy?view=sankey&preset=overview&domains=Bacteria&min_reads=7&max_taxa=5&color=dark&height=1500'],
      ['/taxonomy?view=pie&max_taxa=7&min_reads=-3&color=pink&height=9&preset=nope&domains=Mars',
        '/taxonomy?view=pie&preset=nope&domains=Mars&min_reads=-3&max_taxa=7&color=pink&height=9'],
    ]) {
      plotly.react.mockClear()
      const { unmount } = await renderApp({ url, answers: answers({ [path]: () => Response.json(applied) }) })
      await drawn()
      const s = applied.view.settings
      expect(within(main()).getByRole('radio', { name: WORDS.viewSunburst }), url).toBeChecked()
      expect(within(main()).getByRole('combobox', { name: WORDS.colorBy }), url).toHaveValue(s.color)
      expect(within(main()).getByRole('combobox', { name: WORDS.maxTaxa }), url).toHaveValue(String(s.max_taxa))
      expect(within(main()).getByRole('combobox', { name: WORDS.height }), url).toHaveValue(s.height)
      expect(within(main()).getByRole('textbox', { name: WORDS.minReads }), url).toHaveValue(String(s.min_reads))
      expect(within(main()).getByRole('textbox', { name: WORDS.minReads })).toHaveAttribute('placeholder', applied.view.min_reads_hint)
      await userEvent.click(within(main()).getByRole('button', { name: WORDS.advanced }))
      expect(within(main()).getByRole('combobox', { name: WORDS.presetViews }), url).toHaveValue(s.preset)
      const domains = within(main()).getByRole('group', { name: WORDS.domains })
      expect(within(domains).getAllByRole('checkbox').filter((b) => (b as HTMLInputElement).checked)
        .map((b) => (b as HTMLInputElement).value), url).toEqual(s.domains)
      expect(within(within(main()).getByRole('list', { name: WORDS.individualLevels })).getAllByRole('listitem')
        .map((li) => li.textContent), url).toEqual(s.levels.map((c) => LEVEL_OPTIONS.find((o) => o.value === c)!.label))
      unmount()
    }
  })

  it('a second checkbox click while the first is requested keeps both', async () => {
    // Every answer after the first is pending: the controls show the first answer meanwhile.
    const custom = withSettings(sankey, { preset: 'custom', levels: ['P', 'G', 'S'] })
    const base = answers({ '/taxonomy?preset=custom&levels=P%2CG%2CS': () => Response.json(custom) })
    const any = new Proxy(base, {
      get: (target, path: string) => target[path] ?? (path.startsWith('/taxonomy') ? pending : undefined),
    })
    const { router } = await renderApp({ url: '/taxonomy?preset=custom&levels=P%2CG%2CS', answers: any })
    await drawn()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.advanced }))
    const label = (code: string) => LEVEL_OPTIONS.find((o) => o.value === code)!.label
    const levels = within(main()).getByRole('group', { name: WORDS.individualLevels })
    await userEvent.click(within(levels).getByRole('checkbox', { name: label('C') }))
    expect(router.state.location.search).toMatchObject({ levels: 'P,C,G,S' })
    await userEvent.click(within(levels).getByRole('checkbox', { name: label('O') }))
    expect(router.state.location.search).toMatchObject({ levels: 'P,C,O,G,S' })
    // The boxes show the clicks while the chart is requested.
    for (const c of ['P', 'C', 'O', 'G', 'S']) expect(within(levels).getByRole('checkbox', { name: label(c) })).toBeChecked()
    const domains = within(main()).getByRole('group', { name: WORDS.domains })
    await userEvent.click(within(domains).getByRole('checkbox', { name: WORDS.domainViruses }))
    await userEvent.click(within(domains).getByRole('checkbox', { name: WORDS.domainArchaea }))
    expect(router.state.location.search).toMatchObject({ domains: 'Bacteria,Eukaryota', levels: 'P,C,O,G,S' })
    expect(within(main()).getByRole('status')).toHaveTextContent(OWN_WORDS.updating)
  })

  it('an answer that applies another list than the one requested shows the applied list', async () => {
    // F1 (a): the server applies Bacteria alone whatever is asked; once its
    // answer arrives the boxes show what it applied, not the click (C6).
    const bacteria = withSettings(sankey, { domains: ['Bacteria'] })
    const base = answers({})
    const any = new Proxy(base, {
      get: (target, path: string) => target[path] ?? (path.startsWith('/taxonomy') ? () => Response.json(bacteria) : undefined),
    })
    const { router } = await renderApp({ url: '/taxonomy?domains=Bacteria', answers: any })
    await drawn()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.advanced }))
    const domains = within(main()).getByRole('group', { name: WORDS.domains })
    await userEvent.click(within(domains).getByRole('checkbox', { name: WORDS.domainViruses }))
    expect(router.state.location.search).toMatchObject({ domains: 'Bacteria,Viruses' })
    await waitFor(() => expect(count('/api/v1/taxonomy?domains=Bacteria%2CViruses')).toBe(1))
    await waitFor(() => expect(within(main()).queryByRole('status')).not.toHaveTextContent(OWN_WORDS.updating))
    const checked = () => within(domains).getAllByRole('checkbox').filter((b) => (b as HTMLInputElement).checked)
      .map((b) => (b as HTMLInputElement).value)
    await waitFor(() => expect(checked()).toEqual(['Bacteria']))
  })

  it('going back to an earlier answer shows the list that answer applied', async () => {
    // F1 (b): each settings change is a history entry; Back shows the cached
    // earlier answer at once, and the boxes must show its list, not the list
    // requested from it.
    const base = answers({})
    const any = new Proxy(base, {
      get: (target, path: string) => target[path] ?? (path.startsWith('/taxonomy') ? () => {
        const asked = new URLSearchParams(path.split('?')[1] ?? '').get('domains')
        return Response.json(withSettings(sankey, { domains: (asked ?? 'Bacteria').split(',') as never }))
      } : undefined),
    })
    const { router } = await renderApp({ url: '/taxonomy?domains=Bacteria', answers: any })
    await drawn()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.advanced }))
    const domains = within(main()).getByRole('group', { name: WORDS.domains })
    const checked = () => within(domains).getAllByRole('checkbox').filter((b) => (b as HTMLInputElement).checked)
      .map((b) => (b as HTMLInputElement).value)
    await userEvent.click(within(domains).getByRole('checkbox', { name: WORDS.domainViruses }))
    await waitFor(() => expect(count('/api/v1/taxonomy?domains=Bacteria%2CViruses')).toBe(1))
    await waitFor(() => expect(checked()).toEqual(['Bacteria', 'Viruses']))
    await act(async () => {
      router.history.back()
      await vi.advanceTimersByTimeAsync(0)
    })
    await waitFor(() => expect(router.state.location.search).toMatchObject({ domains: 'Bacteria' }))
    await waitFor(() => expect(checked()).toEqual(['Bacteria']))
  })

  it('a watched legend item is marked by its glyph and word, not colour alone', async () => {
    const body = fixture('taxonomy', 'watched')
    await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(body) }) })
    await drawn()
    const legend = within(main()).getByRole('list', { name: body.view.legend_title })
    const items = within(legend).getAllByRole('listitem')
    const watched = items.filter((li) => li.getAttribute('data-watched') === 'true')
    expect(watched).toHaveLength(1)
    expect(watched[0].textContent).toBe('⚠ on the watchlist')
    for (const li of items) expect(li.querySelector('[data-swatch]')).not.toBeNull()
    const swatch = watched[0].querySelector('[data-swatch]') as HTMLElement
    expect(swatch.style.background).not.toBe('')
    for (const li of items.filter((li) => li !== watched[0])) expect(li.textContent).not.toMatch(/watchlist|⚠/)
  })

  it('each state shows its title and message', async () => {
    // A view that is not "ok" carries one sentence, its message, which is
    // shown in the tone of its state; it draws no chart and no legend.
    for (const name of ['no_results', 'no_output', 'not_measured', 'error', 'response_failed']) {
      const body = fixture('taxonomy', name)
      const { unmount } = await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(body) }) })
      const notice = await within(main()).findByText(body.view.message)
      const box = notice.closest('[data-view-state]') as HTMLElement
      expect(box.getAttribute('data-view-state'), name).toBe(body.view.state)
      expect(box.getAttribute('role'), name).toBe(body.view.state === 'error' ? 'alert' : null)
      expect(['neutral', 'caution']).toContain(box.getAttribute('data-tone'))
      expect(within(main()).queryByRole('figure'), name).toBeNull()
      for (const n of body.view.notes) expect(within(main()).getByText(n)).toBeInTheDocument()
      // The controls stay, so a setting can still be changed.
      expect(within(main()).getByRole('combobox', { name: WORDS.colorBy })).toBeInTheDocument()
      unmount()
      vi.mocked(fetch).mockClear()
    }
    expect(plotly.react).not.toHaveBeenCalled()
  })

  it("a filter that leaves nothing shows the API's sentence and no chart", async () => {
    for (const name of ['filtered_to_nothing', 'unclassified']) {
      const body = fixture('taxonomy', name)
      const { unmount } = await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(body) }) })
      expect(await within(main()).findByText(body.view.empty_text as string)).toBeInTheDocument()
      expect(within(main()).queryByRole('figure')).toBeNull()
      expect(within(main()).getByRole('textbox', { name: WORDS.minReads })).toHaveValue(String(body.view.settings.min_reads))
      unmount()
    }
    expect(plotly.react).not.toHaveBeenCalled()
  })

  it("a new sample starts from loading, not from the previous sample's chart", async () => {
    const { router } = await renderApp({
      url: '/taxonomy?sample=barcode01',
      answers: answers({
        '/samples/barcode01/taxonomy': () => Response.json(sankey),
        '/samples/barcode02/taxonomy': pending,
      }),
    })
    await drawn()
    expect(within(main()).getByRole('figure', { name: WORDS.chartTitle })).toBeInTheDocument()
    await act(async () => {
      await router.navigate({ to: '/taxonomy', search: { sample: 'barcode02' } })
    })
    expect(main().querySelector('[data-skeleton]')).not.toBeNull()
    expect(within(main()).queryByRole('figure')).toBeNull()
    expect(within(main()).queryByText(sankey.view.caption)).toBeNull()
    expect(within(main()).queryByText(OWN_WORDS.updating)).toBeNull()
  })

  it('a settings change keeps the previous chart under an Updating mark', async () => {
    const { router } = await renderApp({
      url: '/taxonomy?sample=barcode01',
      answers: answers({
        '/samples/barcode01/taxonomy': () => Response.json(sankey),
        '/samples/barcode01/taxonomy?view=sunburst': pending,
      }),
    })
    await drawn()
    await userEvent.click(within(main()).getByRole('radio', { name: WORDS.viewSunburst }))
    expect(router.state.location.search).toMatchObject({ sample: 'barcode01', view: 'sunburst' })
    await waitFor(() => expect(count('/api/v1/samples/barcode01/taxonomy?view=sunburst')).toBe(1))
    expect(within(main()).getByRole('figure', { name: WORDS.chartTitle })).toBeInTheDocument()
    expect(within(main()).getByText(sankey.view.caption)).toBeInTheDocument()
    expect(within(main()).getByRole('status')).toHaveTextContent(OWN_WORDS.updating)
    expect(main().querySelector('[data-skeleton]')).toBeNull()
    // F4: assistive technology holds back a live region's changes inside a
    // busy element, so the status is in none.
    expect(within(main()).getByRole('status').closest('[aria-busy="true"]')).toBeNull()
  })

  it('the controls offer the options of the current interface and write the URL at once', async () => {
    // Every settings text is answered with the same chart: this test is about the URL.
    const base = answers({})
    const any = new Proxy(base, {
      get: (target, path: string) => target[path] ?? (path.startsWith('/taxonomy') ? () => Response.json(sankey) : undefined),
    })
    const { router } = await renderApp({ url: '/taxonomy', answers: any })
    await drawn()
    const options = (name: string) =>
      [...(within(main()).getByRole('combobox', { name }) as HTMLSelectElement).options].map((o) => [o.value, o.textContent])
    expect(options(WORDS.colorBy)).toEqual(COLOR_OPTIONS.map((o) => [o.value, o.label]))
    expect(options(WORDS.maxTaxa)).toEqual(MAX_TAXA_OPTIONS.map((o) => [String(o.value), o.label]))
    expect(options(WORDS.height)).toEqual(HEIGHT_OPTIONS.map((o) => [o.value, o.label]))
    for (const hint of [WORDS.minReadsHint, WORDS.maxTaxaHint, WORDS.heightHint]) {
      expect(within(main()).getByText(hint)).toBeInTheDocument()
    }
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.colorBy }), 'viridis')
    expect(router.state.location.search).toMatchObject({ color: 'viridis' })
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.maxTaxa }), '0')
    expect(router.state.location.search).toMatchObject({ color: 'viridis', max_taxa: '0' })
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.height }), '800')
    expect(router.state.location.search).toMatchObject({ height: '800' })
    // The advanced settings are closed at first and hold nothing until opened.
    expect(within(main()).queryByRole('group', { name: WORDS.domains })).toBeNull()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.advanced }))
    const domains = within(main()).getByRole('group', { name: WORDS.domains })
    expect(within(domains).getAllByRole('checkbox').map((b) => (b as HTMLInputElement).value))
      .toEqual(DOMAIN_OPTIONS.map((o) => o.value))
    expect(within(domains).getByText(WORDS.domainsHint)).toBeInTheDocument()
    await userEvent.click(within(domains).getByRole('checkbox', { name: WORDS.domainViruses }))
    expect(router.state.location.search).toMatchObject({ domains: 'Bacteria,Archaea,Eukaryota' })
    // The minimum waits for Apply: typing writes nothing.
    await userEvent.type(within(main()).getByRole('textbox', { name: WORDS.minReads }), '5')
    expect(router.state.location.search).not.toHaveProperty('min_reads')
    expect(within(main()).getByRole('radio', { name: WORDS.viewSankey })).toBeChecked()
  })

  it('Apply refuses a minimum that is not a positive integer and says why', async () => {
    const { router } = await renderApp({
      url: '/taxonomy',
      answers: answers({
        '/taxonomy': () => Response.json(sankey),
        '/taxonomy?min_reads=25': () => Response.json(withSettings(sankey, { min_reads: 25 })),
      }),
    })
    await drawn()
    const input = within(main()).getByRole('textbox', { name: WORDS.minReads })
    const apply = within(main()).getByRole('button', { name: WORDS.apply })
    for (const [text, why] of [
      ['abc', OWN_WORDS.minReadsNotWhole], ['0', OWN_WORDS.minReadsNotWhole], ['-3', OWN_WORDS.minReadsNotWhole],
      ['2.5', OWN_WORDS.minReadsNotWhole], ['', OWN_WORDS.minReadsNotWhole], ['1234567890', OWN_WORDS.minReadsTooLong],
    ] as const) {
      await userEvent.clear(input)
      if (text) await userEvent.type(input, text)
      await userEvent.click(apply)
      expect(input).toHaveAccessibleDescription(expect.stringContaining(why))
      expect(input).toHaveAttribute('aria-invalid', 'true')
      expect(router.state.location.search).not.toHaveProperty('min_reads')
    }
    await userEvent.clear(input)
    await userEvent.type(input, '25')
    await userEvent.click(apply)
    expect(router.state.location.search).toMatchObject({ min_reads: '25' })
    await waitFor(() => expect(count('/api/v1/taxonomy?min_reads=25')).toBe(1))
    await waitFor(() => expect(input).not.toHaveAttribute('aria-invalid', 'true'))
    expect(input).toHaveValue('25')
  })

  it('the preset sets the levels the API returns; custom shows the level choices', async () => {
    const overview = withSettings(sankey, { preset: 'overview', levels: ['D', 'K', 'P', 'C'] })
    const custom = withSettings(sankey, { preset: 'custom', levels: ['D', 'K', 'P', 'C'] })
    const customS = withSettings(sankey, { preset: 'custom', levels: ['D', 'K', 'P', 'C', 'S'] })
    const { router } = await renderApp({
      url: '/taxonomy',
      answers: answers({
        '/taxonomy': () => Response.json(sankey),
        '/taxonomy?preset=overview': () => Response.json(overview),
        '/taxonomy?preset=custom&levels=D%2CK%2CP%2CC': () => Response.json(custom),
        '/taxonomy?preset=custom&levels=D%2CK%2CP%2CC%2CS': () => Response.json(customS),
      }),
    })
    await drawn()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.advanced }))
    expect(within(main()).getByRole('heading', { name: WORDS.levelsHeading })).toBeInTheDocument()
    const label = (code: string) => LEVEL_OPTIONS.find((o) => o.value === code)!.label
    // Under a preset the levels it applied are stated, not offered.
    const applied = within(main()).getByRole('list', { name: WORDS.individualLevels })
    expect(within(applied).getAllByRole('listitem').map((li) => li.textContent)).toEqual(
      sankey.view.settings.levels.map(label))
    expect(within(main()).queryByRole('group', { name: WORDS.individualLevels })).toBeNull()
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.presetViews }), 'overview')
    expect(router.state.location.search).toMatchObject({ preset: 'overview' })
    await waitFor(() => expect(within(main()).getByRole('combobox', { name: WORDS.presetViews })).toHaveValue('overview'))
    expect(within(within(main()).getByRole('list', { name: WORDS.individualLevels })).getAllByRole('listitem')
      .map((li) => li.textContent)).toEqual(['D', 'K', 'P', 'C'].map(label))
    // Custom keeps the levels drawn and offers each level.
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.presetViews }), 'custom')
    expect(router.state.location.search).toMatchObject({ preset: 'custom', levels: 'D,K,P,C' })
    const group = await within(main()).findByRole('group', { name: WORDS.individualLevels })
    const boxes = within(group).getAllByRole('checkbox')
    expect(boxes.map((b) => (b as HTMLInputElement).value)).toEqual(LEVEL_OPTIONS.map((o) => o.value))
    expect(boxes.filter((b) => (b as HTMLInputElement).checked).map((b) => (b as HTMLInputElement).value))
      .toEqual(['D', 'K', 'P', 'C'])
    await userEvent.click(within(group).getByRole('checkbox', { name: label('S') }))
    expect(router.state.location.search).toMatchObject({ preset: 'custom', levels: 'D,K,P,C,S' })
    await waitFor(() => expect(within(group).getByRole('checkbox', { name: label('S') })).toBeChecked())
  })

  it('config.changed and results.changed refetch the chart; run.status does not', async () => {
    await renderApp({ url: '/taxonomy?sample=barcode01', answers: answers({ '/samples/barcode01/taxonomy': () => Response.json(sankey) }) })
    await drawn()
    const url = '/api/v1/samples/barcode01/taxonomy'
    expect(count(url)).toBe(1)
    await emit('run.status')
    expect(count(url)).toBe(1)
    await emit('config.changed')
    expect(count(url)).toBe(2)
    await emit('results.changed')
    expect(count(url)).toBe(3)
    await emit('samples.changed')
    expect(count(url)).toBe(4)
  })

  it('the help section renders only when opened and shows the cited Dash words for the selected view', async () => {
    const sunburst = fixture('taxonomy', 'sunburst')
    const { unmount } = await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(sankey) }) })
    await drawn()
    expect(within(main()).queryByText(WORDS.helpSankey)).toBeNull()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.helpTitle }))
    const help = within(main()).getByRole('region', { name: WORDS.helpTitle })
    for (const w of [WORDS.helpSankey, WORDS.helpLeft, WORDS.helpRight, WORDS.helpFlow, WORDS.helpPaths,
      WORDS.helpSankeyBest, WORDS.helpTips, WORDS.helpTipMinimum, WORDS.helpTipViews]) {
      expect(within(help).getByText(w)).toBeInTheDocument()
    }
    expect(within(help).queryByText(WORDS.helpSunburst)).toBeNull()
    unmount()
    await renderApp({ url: '/taxonomy?view=sunburst', answers: answers({ '/taxonomy?view=sunburst': () => Response.json(sunburst) }) })
    await userEvent.click(await within(main()).findByRole('button', { name: WORDS.helpTitle }))
    const ring = within(main()).getByRole('region', { name: WORDS.helpTitle })
    for (const w of [WORDS.helpSunburst, WORDS.helpCenter, WORDS.helpRings, WORDS.helpSlice, WORDS.helpClick,
      WORDS.helpSunburstBest]) {
      expect(within(ring).getByText(w)).toBeInTheDocument()
    }
    expect(within(ring).queryByText(WORDS.helpSankey)).toBeNull()
  })

  it('the help lists the Export tip', async () => {
    // Dash's third tip, left out while the page had no Export (Phase 3d); plan 4c adds the link.
    await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(sankey) }) })
    await drawn()
    await userEvent.click(within(main()).getByRole('button', { name: WORDS.helpTitle }))
    const tips = within(within(main()).getByRole('region', { name: WORDS.helpTitle })).getAllByRole('listitem').slice(-3)
    expect(tips.map((li) => li.textContent)).toEqual([WORDS.helpTipMinimum, WORDS.helpTipViews, WORDS.helpTipExport])
  })

  it("the Taxonomy Export link carries the applied settings, not the URL's", async () => {
    const applied = withSettings(sankey, {
      view: 'sunburst', color: 'tableau', height: '800', preset: 'custom', levels: ['F', 'G', 'S'],
      max_taxa: 30, min_reads: 42, domains: ['Archaea', 'Viruses'],
    })
    const url = '/taxonomy?view=pie&max_taxa=7&min_reads=-3&color=pink&height=9&preset=nope&domains=Mars'
    const path = '/taxonomy?view=pie&preset=nope&domains=Mars&min_reads=-3&max_taxa=7&color=pink&height=9'
    const { unmount } = await renderApp({ url, answers: answers({ [path]: () => Response.json(applied) }) })
    await drawn()
    const link = within(main()).getByRole('link', { name: WORDS.export })
    const href = link.getAttribute('href') as string
    expect(href.split('?')[0]).toBe('/api/v1/taxonomy/export.html')
    const q = new URLSearchParams(href.split('?')[1])
    expect(q.get('view')).toBe('sunburst')
    expect(q.get('preset')).toBe('custom')
    expect(q.getAll('levels')).toEqual(['F', 'G', 'S'])
    expect(q.getAll('domains')).toEqual(['Archaea', 'Viruses'])
    expect(q.get('min_reads')).toBe('42')
    expect(q.get('max_taxa')).toBe('30')
    expect(q.get('color')).toBe('tableau')
    expect(q.get('height')).toBe('800')
    expect(link).toHaveAttribute('download')
    unmount()
    // A sample's chart is the sample's route.
    await renderApp({ url: '/taxonomy?sample=barcode01', answers: answers({ '/samples/barcode01/taxonomy': () => Response.json(sankey) }) })
    await drawn()
    const sampleHref = within(main()).getByRole('link', { name: WORDS.export }).getAttribute('href') as string
    expect(sampleHref.split('?')[0]).toBe('/api/v1/samples/barcode01/taxonomy/export.html')
    expect(new URLSearchParams(sampleHref.split('?')[1]).get('min_reads')).toBe(String(sankey.view.settings.min_reads))
  })

  it('the Export link is offered only for a drawn chart, and not while the chart is not current', async () => {
    const empty = fixture('taxonomy', 'filtered_to_nothing')
    const { unmount } = await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(empty) }) })
    await within(main()).findByText(empty.view.empty_text as string)
    expect(within(main()).queryByRole('link', { name: WORDS.export })).toBeNull()
    expect(within(main()).queryByRole('button', { name: WORDS.export })).toBeNull()
    unmount()
    // While new settings are requested the shown chart is the previous one: the export waits.
    await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(sankey), '/taxonomy?max_taxa=5': pending }) })
    await drawn()
    expect(within(main()).getByRole('link', { name: WORDS.export })).toBeInTheDocument()
    await userEvent.selectOptions(within(main()).getByRole('combobox', { name: WORDS.maxTaxa }), '5')
    const off = await within(main()).findByRole('button', { name: WORDS.export })
    expect(off).toHaveAttribute('aria-disabled', 'true')
    expect(within(main()).queryByRole('link', { name: WORDS.export })).toBeNull()
  })

  it("uses the theme's text colour for the figure's font", async () => {
    for (const scheme of ['light', 'dark'] as const) {
      localStorage.setItem('nanometa-color-scheme', scheme)
      plotly.react.mockClear()
      const { unmount } = await renderApp({ url: '/taxonomy', answers: answers({ '/taxonomy': () => Response.json(sankey) }) })
      await drawn()
      const layout = plotly.react.mock.calls.at(-1)![2 as 0] as unknown as { font: { color: string }; paper_bgcolor: string }
      expect(layout.font.color, scheme).toBe(tokens.color[scheme].text)
      expect(layout.paper_bgcolor).toBe('rgba(0,0,0,0)')
      unmount()
    }
  })

  it("an unknown sample is the server's sentence with the way back", async () => {
    const detail = 'No sample named "x" in the current results.'
    await renderApp({
      url: '/taxonomy?sample=x',
      answers: answers({ '/samples/x/taxonomy': () => Response.json({ detail }, { status: 404 }) }),
    })
    expect(await within(main()).findByText(detail)).toBeInTheDocument()
    const back = within(main()).getByRole('link', { name: OWN_WORDS.showAllSamples })
    expect(back.getAttribute('href')).toBe('/v2/taxonomy')
    expect(count('/api/v1/samples/x/taxonomy')).toBe(1)
  })

  it('the navigation links the Taxonomy page, which loads at /v2/taxonomy', async () => {
    await renderApp({ url: '/taxonomy?sample=barcode01', answers: answers({ '/samples/barcode01/taxonomy': () => Response.json(sankey) }) })
    const link = within(screen.getByRole('navigation')).getByRole('link', { name: WORDS.page })
    expect(link.getAttribute('href')).toBe('/v2/taxonomy?sample=barcode01')
    expect(link).toHaveAttribute('aria-current', 'page')
    expect(await within(main()).findByRole('heading', { level: 1, name: WORDS.page })).toBeInTheDocument()
    expect(within(main()).getByRole('heading', { name: WORDS.heading })).toBeInTheDocument()
    expect(within(main()).getByText(WORDS.subtitle)).toBeInTheDocument()
  })
})
