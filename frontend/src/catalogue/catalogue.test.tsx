import { MantineProvider } from '@mantine/core'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { Context, ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderApp, type Seed } from '../test/render'
import { FakeBroadcastChannel, FakeEventSource, flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { colorSchemeManager, cssVariablesResolver, theme } from '../theme/theme'
import { AcknowledgeContext } from '../dashboard/acknowledge'
import { ReportOpener } from '../report/opener'
import catalogueCss from './catalogue.css?raw'
import { CataloguePage } from './CataloguePage'
import { entries, fixtureId, groups } from './entries'
import { Fixed } from './fixed'

// The partial plotly.js bundle is replaced by a recorder: jsdom cannot lay
// out a plot, and drawing the catalogue's figures there took minutes. The
// figures are drawn in Chromium by tests/e2e/test_v2_taxonomy.py and
// scripts/capture_catalogue.py.
const plotly = vi.hoisted(() => ({
  react: vi.fn(async (el: HTMLElement & { on?: unknown }) => {
    el.on = () => {}
    return el
  }),
  purge: vi.fn(),
  Plots: { resize: vi.fn(async () => {}) },
}))
vi.mock('../charts/plotly', () => ({ default: plotly }))

const ids = entries.map((e) => e.id)

/**
 * The buttons whose text is `text`, found without the accessible-name
 * computation of getByRole. Over the whole catalogue (about 430 buttons and
 * 27,000 elements) jsdom computes each button's labels by walking the tree
 * once for every label with a `for` attribute, and a role query by name took
 * minutes (169 s for the Retry buttons once the Taxonomy entries were added).
 */
const buttonsByText = (text: string) => [...document.querySelectorAll('button')].filter((b) => b.textContent === text)

const NOTICE = 'Examples only. Everything below this line is built from fixed example data to show how the '
  + 'interface looks. Nothing here comes from the current run. The run\'s own state is in the bar above.'
const TITLE = 'Component catalogue (examples) - Nanometa Live'
// On paper the live bar is not printed, so the print copies leave out the sentence that points to it.
const PRINT_NOTICE = 'Examples only. Everything below this line is built from fixed example data to show how the '
  + 'interface looks. Nothing here comes from the current run.'

/** The body of the first `@media print { ... }` block of a style sheet. */
function printBlock(css: string): string {
  const start = css.indexOf('@media print')
  expect(start).toBeGreaterThanOrEqual(0)
  let depth = 0
  const open = css.indexOf('{', start)
  for (let i = open; i < css.length; i++) {
    if (css[i] === '{') depth++
    else if (css[i] === '}' && --depth === 0) return css.slice(open + 1, i)
  }
  throw new Error('unbalanced @media print block')
}

/** The declarations of the rule whose selector list contains `selector`, in `css`. */
function declarationsFor(css: string, selector: string): string {
  for (const m of css.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const selectors = m[1].replace(/\/\*[\s\S]*?\*\//g, '').split(',').map((x) => x.trim())
    if (selectors.includes(selector)) return m[2]
  }
  return ''
}
const byId = (id: string) => {
  const entry = entries.find((e) => e.id === id)
  if (!entry) throw new Error(`no entry ${id}`)
  return entry
}

// Every component that reads one query, by the id its entries start with.
const DATA_COMPONENTS = ['verdict-banner', 'verdict-strip', 'alert-panel', 'alert-samples', 'sample-list',
  'header', 'readiness-badge', 'sample-select']

// The Organisms page and each of its components, by the id their entries start with.
const ORGANISMS_COMPONENTS = ['organisms-page', 'organisms-summary', 'organisms-watched-banner', 'organisms-freshness',
  'organisms-export', 'organisms-watched', 'organisms-top', 'organisms-filters', 'organisms-table']

// The Dashboard remainder, the throughput tile and the Reports page, with
// each part of the Reports page: every one in loading, empty, stale and error.
const FOUR_STATE_COMPONENTS = ['dashboard-tiles', 'waiting-banner', 'freshness-badge', 'run-time-tile', 'sample-table',
  'notice-list', 'throughput-tile', 'reports-page', 'reports-performance', 'reports-taxpasta', 'reports-assembly',
  'reports-pipeline', 'reports-multiqc']

// The Quality Control page and each of its components: every one in loading, empty, stale and error.
const QC_COMPONENTS = ['qc-page', 'qc-stage-strip', 'qc-guidance', 'qc-cards', 'qc-technical', 'qc-export',
  'qc-sample-breakdown', 'qc-charts']

// The Taxonomy page and each of its components: every one in loading, empty, stale and error.
const TAXONOMY_COMPONENTS = ['taxonomy-page', 'taxonomy-controls', 'taxonomy-chart']

// The Validation page and each of its components: every one in loading, empty, stale and error.
const VALIDATION_COMPONENTS = ['validation-page', 'validation-banner', 'validation-batch', 'validation-summary',
  'validation-cards', 'validation-chart', 'validation-table', 'validation-reads']

// The Genome Coverage and Consensus sub-tabs and the coverage detail: every one in loading, empty, stale and error.
const COVERAGE_COMPONENTS = ['validation-coverage', 'validation-coverage-detail', 'validation-consensus']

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

  it('has an entry for every organisms fixture and for each component in loading, empty, stale and error', () => {
    for (const name of index.organisms) expect(ids).toContain(fixtureId('organisms-page', name))
    for (const component of ORGANISMS_COMPONENTS) {
      expect(groups.map((g) => g.id), component).toContain(component)
      for (const state of ['loading', 'empty', 'stale', 'error']) expect(ids, `${component}/${state}`).toContain(`${component}/${state}`)
    }
    expect(ids).toContain('organisms-page/unknown-sample')
    // Every one is drawn in the catalogue's frame, which tags it as example data
    // (the page-wide test below checks the tag on every entry).
    for (const e of entries.filter((x) => x.group.startsWith('organisms-'))) expect(e.source, e.id).not.toBe('')
  })

  it('has an entry for every fixture of the Dashboard remainder, the general alerts, the Pathogen Report and Reports', () => {
    for (const name of index.dashboard) expect(ids).toContain(fixtureId('dashboard-tiles', name))
    for (const name of index.dashboard_samples) expect(ids).toContain(fixtureId('sample-table', name))
    for (const name of index.notices) expect(ids).toContain(fixtureId('notice-list', name))
    for (const name of index.pathogen_report) expect(ids).toContain(fixtureId('pathogen-report', name))
    for (const name of index.reports) expect(ids).toContain(fixtureId('reports-page', name))
    // The run status fixtures are each in the header group; these two show the ones that differ for them.
    for (const name of ['throughput_normal', 'throughput_stalled', 'running_realtime']) {
      expect(ids).toContain(fixtureId('throughput-tile', name))
    }
    for (const name of ['running_realtime', 'running_batch', 'starting', 'stopped_operator', 'complete_with_skipped_tasks']) {
      expect(ids).toContain(fixtureId('run-time-tile', name))
    }
    for (const id of ['waiting-banner/waiting_for_first_batch', 'freshness-badge/all_samples', 'help-dialog/closed']) {
      expect(ids).toContain(id)
    }
  })

  it('has loading, empty, stale and error entries for each new component, and the report its four', () => {
    for (const component of FOUR_STATE_COMPONENTS) {
      expect(groups.map((g) => g.id), component).toContain(component)
      for (const state of ['loading', 'empty', 'stale', 'error']) expect(ids, `${component}/${state}`).toContain(`${component}/${state}`)
    }
    // A report is never empty: the view that no longer shows the organism (HTTP 404) is its fourth state.
    for (const state of ['loading', 'stale', 'error', 'gone']) expect(ids).toContain(`pathogen-report/${state}`)
  })

  it('has an entry for every QC fixture and for each QC component in loading, empty, stale and error', () => {
    for (const name of index.qc) expect(ids).toContain(fixtureId('qc-page', name))
    for (const name of index.qc_samples) expect(ids).toContain(fixtureId('qc-sample-breakdown', name))
    for (const name of index.qc_charts) expect(ids).toContain(fixtureId('qc-charts', name))
    for (const component of QC_COMPONENTS) {
      expect(groups.map((g) => g.id), component).toContain(component)
      for (const state of ['loading', 'empty', 'stale', 'error']) expect(ids, `${component}/${state}`).toContain(`${component}/${state}`)
    }
    expect(ids).toContain('qc-page/unknown-sample')
    expect(ids).toContain('qc-help/closed')
  })

  it('has an entry for every taxonomy fixture and for each taxonomy component in its states', () => {
    for (const name of index.taxonomy) expect(ids).toContain(fixtureId('taxonomy-chart', name))
    for (const name of ['sankey', 'sunburst']) expect(ids).toContain(fixtureId('taxonomy-page', name))
    for (const component of TAXONOMY_COMPONENTS) {
      expect(groups.map((g) => g.id), component).toContain(component)
      for (const state of ['loading', 'empty', 'stale', 'error']) expect(ids, `${component}/${state}`).toContain(`${component}/${state}`)
    }
    for (const id of ['taxonomy-page/unknown-sample', 'taxonomy-controls/advanced-open', 'taxonomy-chart/updating',
      'taxonomy-help/closed', 'taxonomy-help/sankey', 'taxonomy-help/sunburst']) expect(ids).toContain(id)
    for (const e of entries.filter((x) => x.group.startsWith('taxonomy-'))) expect(e.source, e.id).not.toBe('')
  })

  it('has an entry for every validation and validation_reads fixture and for each validation component in its states', () => {
    for (const name of index.validation) expect(ids).toContain(fixtureId('validation-page', name))
    for (const name of index.validation_reads) expect(ids).toContain(fixtureId('validation-reads', name))
    for (const component of VALIDATION_COMPONENTS) {
      expect(groups.map((g) => g.id), component).toContain(component)
      for (const state of ['loading', 'empty', 'stale', 'error']) expect(ids, `${component}/${state}`).toContain(`${component}/${state}`)
    }
    for (const id of ['validation-page/unknown-sample', 'validation-batch/batch', 'validation-cards/failed-filter',
      'validation-cards/capped', 'validation-help/closed']) expect(ids).toContain(id)
    for (const e of entries.filter((x) => x.group.startsWith('validation-'))) expect(e.source, e.id).not.toBe('')
  })

  it('has an entry for every coverage, coverage detail and consensus fixture and for each of their components in its states', () => {
    for (const name of index.validation_coverage) expect(ids).toContain(fixtureId('validation-coverage', name))
    for (const name of index.validation_coverage_detail) expect(ids).toContain(fixtureId('validation-coverage-detail', name))
    for (const name of index.validation_consensus) expect(ids).toContain(fixtureId('validation-consensus', name))
    for (const component of COVERAGE_COMPONENTS) {
      expect(groups.map((g) => g.id), component).toContain(component)
      for (const state of ['loading', 'empty', 'stale', 'error']) expect(ids, `${component}/${state}`).toContain(`${component}/${state}`)
    }
    for (const id of ['validation-coverage/unknown-sample', 'validation-coverage/capped', 'validation-coverage/gone',
      'validation-coverage-detail/updating', 'validation-consensus/unknown-sample', 'validation-consensus/gone']) expect(ids).toContain(id)
    for (const e of entries.filter((x) => COVERAGE_COMPONENTS.includes(x.group))) expect(e.source, e.id).not.toBe('')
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

  it('marks every stale entry as not current, with the time its example answer was received', async () => {
    const stale = [...DATA_COMPONENTS.map((c) => `${c}/stale`), 'alert-samples/refetch-failed']
    for (const id of stale) {
      const { container, unmount } = await renderEntry(id)
      const marks = [...container.querySelectorAll('[data-stale-mark]')]
      expect(marks.length, id).toBeGreaterThan(0)
      for (const mark of marks) {
        const words = mark.getAttribute('data-size') === 'compact' ? mark.getAttribute('aria-label') : mark.textContent
        expect(words, id).toBe('Not current, received 14:32:05')
      }
      unmount()
    }
  })

  it('marks the new components\' stale entries as not current, with the time their example answer was received', async () => {
    // The QC export link is not a frame of its own: its stale state is the disabled link (tested below).
    const qcFramed = QC_COMPONENTS.filter((c) => c !== 'qc-export')
    for (const id of [...FOUR_STATE_COMPONENTS, ...qcFramed].map((c) => `${c}/stale`).concat('pathogen-report/stale')) {
      const { container, unmount } = await renderEntry(id)
      const marks = [...container.querySelectorAll('[data-stale-mark]')]
      expect(marks.length, id).toBeGreaterThan(0)
      for (const mark of marks) {
        const words = mark.getAttribute('data-size') === 'compact' ? mark.getAttribute('aria-label') : mark.textContent
        expect(words, id).toBe('Not current, received 14:32:05')
      }
      unmount()
    }
  })

  it('shows ages and durations of the fixture, not of the day the catalogue is opened', async () => {
    const shown = async () => {
      const texts: string[] = []
      for (const id of ['run-time-tile/running_realtime', 'throughput-tile/throughput_stalled', 'freshness-badge/all_samples']) {
        const { container, unmount } = await renderEntry(id)
        texts.push(container.textContent ?? '')
        unmount()
      }
      return texts
    }
    const today = await shown()
    const now = Date.now()
    const later = vi.spyOn(Date, 'now').mockReturnValue(now + 3 * 24 * 3600 * 1000)
    try {
      expect(await shown()).toEqual(today)
    } finally {
      later.mockRestore()
    }
  })

  it('shows the Pathogen Report of each fixture, its organism named, and the 404 sentence when it is gone', async () => {
    for (const name of index.pathogen_report) {
      const { container, unmount } = await renderEntry(fixtureId('pathogen-report', name))
      expect(container.querySelector('.nm-report-name')?.textContent, name).toBe(fixture('pathogen_report', name).report.name)
      unmount()
    }
    await renderEntry('pathogen-report/gone')
    expect(screen.getByRole('alert')).toHaveTextContent('No organism with taxid 9999 is shown.')
  })

  it('marks the stale banner entry and keeps its verdict; the error entries as failed, with no data', async () => {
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

  it('disables the QC export link of the stale entry with the time its example answer was received, and links no API', async () => {
    let view = await renderEntry('qc-export/stale')
    const off = view.container.querySelector('.nm-qc-export button') as HTMLElement
    expect(off).toHaveAttribute('aria-disabled', 'true')
    expect(off).toHaveAttribute('title', 'Not current, received 14:32:05')
    view.unmount()
    view = await renderEntry('qc-export/empty')
    expect(view.container.querySelector('.nm-qc-export a')).toHaveAttribute('href', 'about:blank')
    view.unmount()
  })

  it('offers no PNG export of the QC charts: an example is never saved as an unmarked run file', async () => {
    // Export Plots saves the drawn charts as PNG files named like a run's;
    // the catalogue's charts are example data, so neither entry draws it.
    for (const id of ['qc-charts/seqkit', 'qc-charts/kraken2_only', 'qc-page/all_samples']) {
      const view = await renderEntry(id)
      // The charts entries are drawn open; the page draws the section's title row, where the button sat.
      if (id.startsWith('qc-charts')) await waitFor(() => expect(view.container.querySelectorAll('[data-qc-chart]')).toHaveLength(4))
      else expect(within(view.container).getByRole('button', { name: 'Detailed Processing Charts (Advanced)' })).toBeInTheDocument()
      expect(within(view.container).queryByRole('button', { name: 'Export Plots' }), id).toBeNull()
      expect(within(view.container).queryByText('Export Plots'), id).toBeNull()
      view.unmount()
    }
  })

  it('draws the QC charts and the technical statistics open, from the fixture held', async () => {
    let view = await renderEntry('qc-charts/seqkit')
    expect(view.container.querySelectorAll('[data-qc-chart]')).toHaveLength(4)
    view.unmount()
    view = await renderEntry('qc-technical/stale')
    const lines = [...view.container.querySelectorAll('[data-qc-line]')].map((l) => l.textContent)
    expect(lines).toEqual(fixture('qc', 'all_samples').view.technical.map((l) => l.text))
    view.unmount()
    view = await renderEntry('qc-sample-breakdown/ninety_six')
    expect(view.container.querySelectorAll('.nm-qc-st-table tbody tr')).toHaveLength(25)
    view.unmount()
    view = await renderEntry('qc-page/unknown-sample')
    expect(screen.getByText('No sample named "nope" in the current results.')).toBeInTheDocument()
    view.unmount()
  })

  it('draws the taxonomy entries from the fixture held: the chart, its caption and legend, the state, the opened parts', async () => {
    const sankey = fixture('taxonomy', 'sankey').view
    let view = await renderEntry('taxonomy-page/sankey')
    expect(view.container.querySelector('.nm-tax-caption')).toHaveTextContent(sankey.caption)
    expect([...view.container.querySelectorAll('.nm-tax-legend li')].map((li) => li.textContent))
      .toEqual(sankey.legend.map((item) => item.label))
    expect(view.container.querySelector('figure.nm-tax-figure')).not.toBeNull()
    view.unmount()
    for (const name of ['error', 'no_output', 'no_results', 'not_measured']) {
      view = await renderEntry(fixtureId('taxonomy-chart', name))
      expect(view.container.querySelector('[data-view-state]'), name)
        .toHaveTextContent(fixture('taxonomy', name).view.message)
      view.unmount()
    }
    view = await renderEntry('taxonomy-chart/empty')
    expect(view.container.querySelector('.nm-tax-empty')).toHaveTextContent(
      fixture('taxonomy', 'filtered_to_nothing').view.empty_text as string)
    view.unmount()
    view = await renderEntry('taxonomy-chart/updating')
    expect(screen.getByRole('status')).toHaveTextContent('Updating')
    view.unmount()
    view = await renderEntry('taxonomy-controls/advanced-open')
    expect(screen.getByRole('group', { name: 'Show Life Domains:' })).toBeInTheDocument()
    view.unmount()
    view = await renderEntry('taxonomy-help/sunburst')
    expect(screen.getByRole('heading', { name: 'Reading the Sunburst Chart' })).toBeInTheDocument()
    view.unmount()
    view = await renderEntry('taxonomy-page/unknown-sample')
    expect(screen.getByText('No sample named "nope" in the current results.')).toBeInTheDocument()
    view.unmount()
    for (const id of TAXONOMY_COMPONENTS.map((c) => `${c}/stale`)) {
      view = await renderEntry(id)
      const marks = [...view.container.querySelectorAll('[data-stale-mark]')]
      expect(marks.length, id).toBeGreaterThan(0)
      view.unmount()
    }
  })

  it('draws the validation entries from the fixture held: the summary, the diagnoses, the cards, the opened sections, the reads', async () => {
    const populated = fixture('validation', 'populated').view
    let view = await renderEntry('validation-page/populated')
    expect(view.container.querySelector('.nm-val-summary')).toHaveTextContent(populated.blast.checks_text)
    expect(view.container.querySelectorAll('article.nm-val-card')).toHaveLength(populated.rows.length)
    // The three Advanced sections are closed, as on opening the page.
    expect(view.container.querySelectorAll('[role="region"].nm-val-advanced-body')).toHaveLength(0)
    view.unmount()
    for (const name of index.validation) {
      const v = fixture('validation', name).view
      if (v.diagnosis === null) continue
      view = await renderEntry(fixtureId('validation-page', name))
      expect(view.container.querySelector('[data-diagnosis]')?.getAttribute('data-diagnosis'), name).toBe(v.diagnosis.code)
      view.unmount()
    }
    view = await renderEntry('validation-cards/failed-filter')
    const failed = [...view.container.querySelectorAll('article.nm-val-card')].map((a) => a.getAttribute('data-status'))
    expect(failed.length).toBeGreaterThan(0)
    expect(new Set(failed)).toEqual(new Set(['failed']))
    view.unmount()
    view = await renderEntry('validation-cards/capped')
    expect(view.container.querySelectorAll('article.nm-val-card')).toHaveLength(30)
    expect(buttonsByText('Show all 35')).toHaveLength(1)
    view.unmount()
    view = await renderEntry('validation-chart/stale')
    expect(view.container.querySelectorAll('[data-bar]').length).toBeGreaterThan(0)
    view.unmount()
    view = await renderEntry('validation-table/stale')
    expect(view.container.querySelectorAll('.nm-val-table tbody tr')).toHaveLength(populated.rows.length)
    view.unmount()
    view = await renderEntry('validation-batch/batch')
    expect(view.container.querySelector('.nm-val-view select')).not.toBeNull()
    view.unmount()
    for (const name of index.validation_reads) {
      const reads = fixture('validation_reads', name).reads
      view = await renderEntry(fixtureId('validation-reads', name))
      expect(view.container.querySelector('[data-reads-key]')?.getAttribute('data-reads-key'), name).toBe(reads.key)
      view.unmount()
    }
    view = await renderEntry('validation-page/unknown-sample')
    expect(screen.getByText('No sample named "nope" in the current results.')).toBeInTheDocument()
    view.unmount()
    for (const id of VALIDATION_COMPONENTS.map((c) => `${c}/stale`)) {
      view = await renderEntry(id)
      const marks = [...view.container.querySelectorAll('[data-stale-mark]')]
      expect(marks.length, id).toBeGreaterThan(0)
      view.unmount()
    }
  })

  it('draws the coverage, coverage detail and consensus entries from the fixture held, each FASTA link blank', async () => {
    const populated = fixture('validation_coverage', 'populated').section
    let view = await renderEntry('validation-coverage/populated')
    expect(view.container.querySelector('.nm-val-summary')).toHaveTextContent(populated.summary.checks_text)
    expect(view.container.querySelectorAll('article.nm-val-card')).toHaveLength(Math.min(30, populated.cards.length))
    // The first result is chosen, its plots drawn from the detail fixture that holds it.
    const whole = fixture('validation_coverage_detail', 'whole_genome').detail
    const region = view.container.querySelector('[data-val-part="coverage-detail"]')
    expect(region?.getAttribute('data-coverage-key')).toBe(populated.entries[0].key)
    expect(region?.querySelector(`[data-cov-detail-key="${whole.key}"]`)).not.toBeNull()
    for (const plot of ['depth', 'cumulative', 'histogram']) expect(region?.querySelector(`[data-cov-plot="${plot}"] svg`), plot).not.toBeNull()
    expect(view.container.querySelector('a[href="about:blank"]')).not.toBeNull()
    view.unmount()
    for (const name of index.validation_coverage) {
      const s = fixture('validation_coverage', name).section
      view = await renderEntry(fixtureId('validation-coverage', name))
      if (s.state === 'diagnostic' && s.diagnosis !== null) {
        expect(view.container.querySelector('[data-diagnosis]')?.getAttribute('data-diagnosis'), name).toBe(s.diagnosis.code)
      } else if (s.state === 'ok' && s.coverage_state !== 'results') {
        expect(view.container.querySelector('[data-coverage-state]')?.getAttribute('data-coverage-state'), name).toBe(s.coverage_state)
      } else if (s.state === 'ok') {
        expect(view.container.querySelectorAll('article.nm-val-card').length, name).toBe(Math.min(30, s.cards.length))
      }
      view.unmount()
    }
    view = await renderEntry('validation-coverage/capped')
    expect(view.container.querySelectorAll('article.nm-val-card')).toHaveLength(30)
    expect(buttonsByText('Show all 35')).toHaveLength(1)
    view.unmount()
    view = await renderEntry('validation-coverage/gone')
    expect(view.container.querySelector('[data-coverage-gone]')).not.toBeNull()
    expect(view.container.querySelector('[data-val-part="coverage-detail"]')).toBeNull()
    view.unmount()
    view = await renderEntry('validation-coverage/unknown-sample')
    expect(screen.getByText('No sample named "nope" in the current results.')).toBeInTheDocument()
    view.unmount()
    for (const name of index.validation_coverage_detail) {
      const d = fixture('validation_coverage_detail', name).detail
      view = await renderEntry(fixtureId('validation-coverage-detail', name))
      expect(view.container.querySelector('[data-cov-detail-key]')?.getAttribute('data-cov-detail-key'), name).toBe(d.key)
      if (d.state === 'ok') {
        expect(view.container.querySelectorAll('[data-cov-plot] svg').length, name).toBe(3)
      } else {
        expect(view.container.querySelector('[data-cov-state]')?.getAttribute('data-cov-state'), name).toBe(d.state)
        expect(view.container.querySelector('[data-cov-state]'), name).toHaveTextContent(d.message)
      }
      view.unmount()
    }
    view = await renderEntry('validation-coverage-detail/updating')
    // The second query is asked for after the first drawing (a timer).
    await waitFor(() => expect(view.container.querySelector('.nm-val-updating')).not.toBeNull())
    expect(view.container.querySelectorAll('[data-cov-plot] svg')).toHaveLength(3)
    view.unmount()
    const consensus = fixture('validation_consensus', 'populated').consensus
    view = await renderEntry('validation-consensus/populated')
    const row = consensus.rows.find((r) => r.key === consensus.default_key)
    expect(row).toBeDefined()
    expect(view.container.querySelector(`[data-consensus-key="${consensus.default_key}"]`)).not.toBeNull()
    expect(view.container.querySelectorAll('[data-consensus-badge]')).toHaveLength(row?.badges.length ?? -1)
    const fasta = [...view.container.querySelectorAll('a')].filter((a) => (a.textContent ?? '').startsWith('Download FASTA'))
    expect(fasta).toHaveLength(1)
    expect(fasta[0].getAttribute('href')).toBe('about:blank')
    view.unmount()
    for (const name of index.validation_consensus) {
      const c = fixture('validation_consensus', name).consensus
      view = await renderEntry(fixtureId('validation-consensus', name))
      if (c.state === 'diagnostic' && c.diagnosis !== null) {
        expect(view.container.querySelector('[data-diagnosis]')?.getAttribute('data-diagnosis'), name).toBe(c.diagnosis.code)
      } else if (c.state === 'ok' && c.consensus_state !== 'results') {
        expect(view.container.querySelector('[data-consensus-state]')?.getAttribute('data-consensus-state'), name).toBe(c.consensus_state)
      } else if (c.state === 'ok') {
        expect(view.container.querySelector(`[data-consensus-key="${c.default_key}"]`), name).not.toBeNull()
      }
      view.unmount()
    }
    view = await renderEntry('validation-consensus/gone')
    expect(view.container.querySelector('[data-consensus-gone]')).not.toBeNull()
    view.unmount()
    for (const id of COVERAGE_COMPONENTS.map((c) => `${c}/stale`)) {
      view = await renderEntry(id)
      expect(view.container.querySelectorAll('[data-stale-mark]').length, id).toBeGreaterThan(0)
      view.unmount()
    }
    for (const id of COVERAGE_COMPONENTS.map((c) => `${c}/error`)) {
      view = await renderEntry(id)
      expect(view.container.querySelector('[role="alert"]'), id).not.toBeNull()
      view.unmount()
    }
  })

  it('shows the full list as no longer available', async () => {
    await renderEntry('alert-samples/gone')
    expect(screen.getByRole('alert')).toHaveTextContent('This list is no longer available')
  })

  // Renders every entry of the catalogue: 3.4 s alone and 11.2 s in the full parallel suite at load 13
  // (2026-12-01, 441 entries); see the note above 'catalogue marked as examples'.
  it('says in a caption, outside the frame, that the empty alert panel shows nothing', async () => {
    const entry = byId('alert-panel/empty')
    expect(entry.caption).toMatch(/shows nothing/)
    render(inMantine(<CataloguePage />))
    await settle()
    const article = document.getElementById('alert-panel/empty') as HTMLElement
    const frame = article.querySelector('[data-entry-frame]') as HTMLElement
    expect((frame.querySelector('[data-entry-content]') as HTMLElement).textContent).toBe('')
    const caption = within(article).getByText(entry.caption as string, { exact: false })
    expect(frame.contains(caption)).toBe(false)
  }, 90_000)
})

describe('catalogue page', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  // Renders every entry of the catalogue (313 since plan 3c; 259 when timed): measured 14.1 s on this machine at load 21 (3.4 to 3.8 s for 143 entries at load 6 to 8); 30 s is too close.
  it('opens no event stream, takes no lock and makes no request, also when Retry is pressed', async () => {
    const request = vi.spyOn(navigator.locks, 'request')
    const fetchMock = vi.fn()
    vi.stubGlobal('fetch', fetchMock)
    render(inMantine(<CataloguePage />))
    await settle()
    const retries = buttonsByText('Retry')
    expect(retries.length).toBeGreaterThan(0)
    for (const retry of retries) await userEvent.click(retry)
    await settle()
    expect(FakeEventSource.instances).toHaveLength(0)
    expect(FakeBroadcastChannel.instances).toHaveLength(0)
    expect(request).not.toHaveBeenCalled()
    expect(fetchMock).not.toHaveBeenCalled()
  }, 90_000)

  // Renders every entry of the catalogue (401 since plan 3e): 33.2 s on this machine at load 13 with the
  // article found by role and name, 22.6 s for the 346 entries before plan 3e (11.4 s for 313 at load 21);
  // with the article's name read from its aria-labelledby (see below), 8.4 s at load 13. 30 s is too close.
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
      // The entry is named by its title, which is not a heading: the framed
      // component's own headings follow the group's h2 without a skipped level.
      // The name is read from aria-labelledby: a role query by name over the
      // whole catalogue computes every article's name for each entry, and the
      // labelled selects of the Validation entries made that 10 s slower.
      expect(article.tagName, e.id).toBe('ARTICLE')
      expect(document.getElementById(article.getAttribute('aria-labelledby') ?? '')?.textContent, e.id).toBe(e.title)
      expect(within(article).queryByRole('heading', { name: e.title })).toBeNull()
    }  }, 90_000)

  it('keeps the heading outline: no skipped level, and no framed heading above the heading its entry sits under', async () => {
    render(inMantine(<CataloguePage />))
    await settle()
    const headings = [...document.querySelectorAll('h1, h2, h3, h4, h5, h6')]
    const level = (h: Element) => Number(h.tagName[1])
    expect(level(headings[0])).toBe(1)
    const skips = headings.flatMap((h, i) => (i > 0 && level(h) > level(headings[i - 1]) + 1
      ? [`h${level(headings[i - 1])} -> h${level(h)}`] : []))
    expect(skips).toEqual([])
    const above: string[] = []
    for (const e of entries) {
      const content = (document.getElementById(e.id) as HTMLElement).querySelector('[data-entry-content]') as HTMLElement
      // The last page heading (not one drawn by an entry) before this entry's content.
      const outer = headings.filter((h) => h.closest('[data-entry-content]') === null
        && (h.compareDocumentPosition(content) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0).at(-1) as Element
      for (const h of content.querySelectorAll('h1, h2, h3, h4, h5, h6')) {
        if (level(h) < level(outer)) above.push(`${e.id}: h${level(h)} under h${level(outer)}`)
      }
    }
    expect(above).toEqual([])
  }, 90_000)

  // Renders every entry of the catalogue (313 since plan 3c; 259 when timed): measured 27.0 s (every entry is re-rendered on the toggle) on this machine at load 21, and 31 s once (6.9 to 8.4 s for 143 entries at load 6 to 8); 30 s is too close.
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
    const toggle = (text: string) => {
      const found = buttonsByText(text)
      expect(found).toHaveLength(1)
      return found[0]
    }
    await userEvent.click(toggle('Show the dark theme'))
    expect(scheme()).toBe('dark')
    await userEvent.click(toggle('Show the light theme'))
    expect(scheme()).toBe('light')
  }, 90_000)
})

// The tests below render every entry of the catalogue (441 since plan 3f, 401
// before it): 5.5 to 8.9 s each on this machine at load 9 (2026-12-01), past
// vitest's default of 5 s; one of them (the reports and links) took 29.9 s
// against its 30 s. 90 s, as the other whole-catalogue tests.
describe('catalogue marked as examples', { timeout: 90_000 }, () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('opens with the examples notice, once on screen, in the info tone with its icon, and sticky', async () => {
    const { container } = render(inMantine(<CataloguePage />))
    await settle()
    const page = container.querySelector('.nm-catalogue') as HTMLElement
    const shown = [...page.querySelectorAll('[data-catalogue-notice]')].filter((n) => !n.closest('[aria-hidden="true"]'))
    expect(shown).toHaveLength(1)
    const notice = shown[0] as HTMLElement
    expect(page.firstElementChild).toBe(notice)
    expect(notice).toHaveTextContent(NOTICE)
    expect(notice.querySelector('svg')).not.toBeNull()
    expect(notice.getAttribute('style') ?? '').toContain('--nm-tone-info')
    expect(declarationsFor(catalogueCss, '.nm-cat-notice')).toMatch(/position:\s*sticky/)
  })

  it('repeats the notice for print at the start of every group, hidden on screen', async () => {
    render(inMantine(<CataloguePage />))
    await settle()
    for (const g of groups) {
      const section = document.getElementById(g.id) as HTMLElement
      const copy = section.querySelector('[data-catalogue-notice="print"]') as HTMLElement
      expect(copy, g.id).not.toBeNull()
      expect(copy.textContent).toBe(PRINT_NOTICE)
      expect(copy).toHaveAttribute('aria-hidden', 'true')
    }
    expect(declarationsFor(catalogueCss, '.nm-cat-notice-print')).toMatch(/display:\s*none/)
    expect(declarationsFor(printBlock(catalogueCss), '.nm-cat-notice-print')).toMatch(/display:\s*flex/)
  })

  it('heads every printed page with the notice while the catalogue is shown, and only then', async () => {
    expect(catalogueCss).not.toContain('@page')   // a loaded chunk's CSS would stay for every later page
    const { unmount } = render(inMantine(<CataloguePage />))
    await settle()
    const pageRules = [...document.querySelectorAll('style')].filter((st) => (st.textContent ?? '').includes('@page'))
    expect(pageRules).toHaveLength(1)
    const css = pageRules[0].textContent ?? ''
    expect(css).toMatch(/@media print/)
    expect(css).toMatch(/@top-left\s*\{[^}]*content:\s*"[^"]*EXAMPLES ONLY[^"]*Nothing here comes from the current run\./)
    unmount()
    expect([...document.querySelectorAll('style')].some((st) => (st.textContent ?? '').includes('@page'))).toBe(false)
  })

  it('tags every entry frame "Example", inside the frame', async () => {
    render(inMantine(<CataloguePage />))
    await settle()
    for (const e of entries) {
      const frame = (document.getElementById(e.id) as HTMLElement).querySelector('[data-entry-frame]') as HTMLElement
      const tag = frame.querySelector('.nm-cat-tag') as HTMLElement
      expect(tag, e.id).not.toBeNull()
      expect(tag.textContent, e.id).toBe('Example')
      expect(tag.closest('[data-entry-content]'), e.id).toBeNull()
    }
  })

  it('embeds and links no report of the current run, and draws no report inside the dialog\'s print rule', async () => {
    render(inMantine(<CataloguePage />))
    await settle()
    const frames = [...document.querySelectorAll('iframe')]
    expect(frames.length).toBeGreaterThan(0)
    for (const f of frames) expect(f.getAttribute('src')).toBe('about:blank')
    for (const a of document.querySelectorAll('.nm-catalogue a[href]')) {
      expect(a.getAttribute('href') ?? '', a.textContent ?? '').not.toMatch(/\/api\//)
    }
    // report.css prints the dialog alone while an element of this class is in the
    // document; the catalogue draws the report in the page, so it prints with its marks.
    expect(document.querySelector('.nm-report-print')).toBeNull()
    for (const e of entries.filter((x) => x.group === 'pathogen-report')) {
      const frame = (document.getElementById(e.id) as HTMLElement).querySelector('[data-entry-frame]') as HTMLElement
      expect(frame.querySelector('.nm-cat-tag')?.textContent, e.id).toBe('Example')
    }
  }, 90_000)

  it('sets the document title while the catalogue is shown, and restores it after', async () => {
    document.title = 'Nanometa Live'
    const { unmount } = render(inMantine(<CataloguePage />))
    await settle()
    expect(document.title).toBe(TITLE)
    unmount()
    expect(document.title).toBe('Nanometa Live')
  })

  it('hides the live shell (banner and navigation) in print on the catalogue route, and prints the copies instead of the top notice', () => {
    const print = printBlock(catalogueCss)
    for (const selector of ['.nm-shell:has(.nm-catalogue) > .nm-banner', '.nm-shell:has(.nm-catalogue) .nm-nav']) {
      expect(declarationsFor(print, selector), selector).toMatch(/display:\s*none/)
    }
    expect(declarationsFor(print, '.nm-cat-notice:not(.nm-cat-notice-print)')).toMatch(/display:\s*none/)
  })
})

// Renders every entry of the catalogue; see the note above 'catalogue marked as examples'.
describe('catalogue route', { timeout: 90_000 }, () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('shows no working Acknowledge', async () => {
    // The catalogue holds the write cookie and stands inside the shell's
    // AcknowledgeProvider; its example alerts must reach neither.
    const send = vi.fn()
    const actions = { pending: false, notice: null, send, inReport: false, dismiss: vi.fn() }
    const withButtons = index.alerts.filter((name) => fixture('alerts', name).panel.cards.some((c) => c.acknowledgement?.can))
    expect(withButtons.length).toBeGreaterThan(0)
    for (const id of [fixtureId('alert-panel', 'more_reads_since'), fixtureId('alert-panel', 'mixed_tiers'),
      fixtureId('pathogen-report', 'alert_one_sample')]) {
      const { unmount } = render(inMantine(
        <AcknowledgeContext.Provider value={actions}>{byId(id).render()}</AcknowledgeContext.Provider>))
      await settle()
      expect(screen.getAllByText(/Francisella tularensis/).length, id).toBeGreaterThan(0)
      expect(buttonsByText('Acknowledge'), id).toEqual([])
      expect(buttonsByText('Acknowledge again'), id).toEqual([])
      unmount()
    }
    // What an alert states of its acknowledgement is shown as an example.
    await renderEntry(fixtureId('alert-panel', 'more_reads_since'))
    expect(screen.getByText('Acknowledged 14:32 at 640 reads; now 800')).toBeInTheDocument()
    expect(send).not.toHaveBeenCalled()
  })

  it('hands no example a context of the live shell', async () => {
    // Every context the source exports, found by itself, so that one a later
    // page adds to the shell is asked for here without being named.
    const modules = import.meta.glob<Record<string, unknown>>(
      ['../**/*.{ts,tsx}', '!../**/*.test.{ts,tsx}', '!../test/**', '!../main.tsx'], { eager: true })
    const contexts = Object.entries(modules).flatMap(([file, module]) => Object.entries(module)
      .filter(([, value]) => (value as { $$typeof?: symbol } | null)?.$$typeof === Symbol.for('react.context'))
      .map(([name, value]) => ({ name: `${file} ${name}`, context: value as Context<unknown> })))
    const names = contexts.map((c) => c.name.split(' ')[1])
    for (const known of ['ReportOpener', 'AcknowledgeContext', 'RunContext', 'OfflineContext']) expect(names).toContain(known)

    const live = Symbol('live')
    const reached: string[] = []
    const probe = contexts.map(({ name, context: Read }) => (
      <Read.Consumer key={name}>
        {(value) => {
          if (value === live) reached.push(name)
          return <span>probed</span>
        }}
      </Read.Consumer>
    ))
    const inShell = contexts.reduce<ReactNode>((inner, { context: Live }) => <Live.Provider value={live}>{inner}</Live.Provider>,
      <Fixed setup={{}}>{probe}</Fixed>)
    render(inMantine(inShell))
    await settle()
    expect(screen.getAllByText('probed')).toHaveLength(contexts.length)
    expect(reached).toEqual([])
  })

  it('reaches nothing live from any button of any example', async () => {
    const open = vi.fn()
    const send = vi.fn()
    const fetchMock = vi.fn(() => Promise.reject(new Error('no server in this test')))
    vi.stubGlobal('fetch', fetchMock)
    const actions = { pending: false, notice: null, send, inReport: false, dismiss: vi.fn() }
    render(inMantine(
      <ReportOpener.Provider value={open}>
        <AcknowledgeContext.Provider value={actions}><CataloguePage /></AcknowledgeContext.Provider>
      </ReportOpener.Provider>))
    await settle()
    // Each button once, with those a press brings out (an opened section, a
    // dialog); the page's own theme toggle is not an example's.
    const pressed = new Set<Element>()
    const waiting = () => [...document.querySelectorAll(
      'button:not(:disabled), [role="button"], input[type="checkbox"]:not(:disabled)')]
      .filter((b) => !pressed.has(b) && !b.classList.contains('nm-cat-toggle'))
    for (let round = 0; round < 10 && waiting().length > 0; round++) {
      for (const button of waiting()) {
        pressed.add(button)
        if (button.isConnected) fireEvent.click(button)
      }
      await settle()
    }
    expect(waiting()).toEqual([])
    expect(pressed.size).toBeGreaterThan(300)
    expect(open).not.toHaveBeenCalled()
    expect(send).not.toHaveBeenCalled()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('is served at /catalogue inside the shell and is marked as the current page', async () => {
    const seed: Seed = { runStatus: fixture('run_status', 'standby'), verdict: fixture('verdict', 'standby'),
      samples: fixture('samples', 'two'), readiness: fixture('readiness', 'ready'), alerts: fixture('alerts', 'empty') }
    await renderApp({ seed, url: '/catalogue' })
    expect(await screen.findByRole('heading', { level: 1, name: 'Component catalogue' })).toBeInTheDocument()
    expect(document.title).toBe(TITLE)
    const nav = screen.getByRole('navigation', { name: 'Pages' })
    expect(within(nav).getByRole('link', { name: 'Component catalogue' })).toHaveAttribute('aria-current', 'page')
  })
})
