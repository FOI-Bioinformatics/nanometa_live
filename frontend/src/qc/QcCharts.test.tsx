import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { QcCharts } from './QcCharts'
import { WORDS } from './words'

const count = () => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === '/api/v1/qc/charts').length
const TITLES = [WORDS.chartCumulReads, WORDS.chartCumulBases, WORDS.chartReads, WORDS.chartBases]

async function openCharts(name: string) {
  const body = fixture('qc_charts', name)
  const { unmount } = await renderWithData(<QcCharts />, { answers: { '/qc/charts': () => Response.json(body) } })
  await userEvent.click(screen.getByRole('button', { name: WORDS.chartsTitle }))
  return { body, unmount }
}

/** The block of one chart, by its title. */
const block = (title: string) => screen.getByRole('heading', { name: title }).closest('[data-qc-chart]') as HTMLElement

describe('QcCharts', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('the charts are requested only when the section opens', async () => {
    await renderWithData(<QcCharts />, { answers: { '/qc/charts': () => Response.json(fixture('qc_charts', 'fastp')) } })
    const toggle = screen.getByRole('button', { name: WORDS.chartsTitle })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(count()).toBe(0)
    expect(document.querySelector('[data-qc-chart]')).toBeNull()
    await userEvent.click(toggle)
    expect(await screen.findByRole('heading', { name: WORDS.chartReads })).toBeInTheDocument()
    expect(count()).toBe(1)
    // Closed, the charts leave the document; opened again, the answer held is shown.
    await userEvent.click(toggle)
    expect(document.querySelector('[data-qc-chart]')).toBeNull()
    await userEvent.click(toggle)
    expect(await screen.findByRole('heading', { name: WORDS.chartReads })).toBeInTheDocument()
    expect(count()).toBe(1)
  })

  it('the base-pair charts state why bases are not measured and draw no bars', async () => {
    const { body } = await openCharts('kraken2_only')
    await screen.findByRole('heading', { name: WORDS.chartReads })
    const note = body.charts.bases_note as string
    expect(note).toBeTruthy()
    for (const title of [WORDS.chartCumulBases, WORDS.chartBases]) {
      const b = block(title)
      expect(within(b).getByText(note)).toBeInTheDocument()
      expect(b.querySelector('svg')).toBeNull()
      expect(b.querySelectorAll('rect, polyline, [data-lone-point]')).toHaveLength(0)
    }
    // The reads charts draw the numbers sent: a bar per sample, labelled by its display name.
    const bars = block(WORDS.chartReads).querySelectorAll('rect[data-bar]')
    expect([...bars].map((b) => b.getAttribute('data-bar'))).toEqual(body.charts.bars.map((b) => b.sample))
    expect(within(block(WORDS.chartReads)).getByRole('table')).toHaveTextContent(body.charts.bars[0].display_name)
    expect(block(WORDS.chartCumulReads).querySelector('polyline')).not.toBeNull()
  })

  it('each chart shows the caption the API sends', async () => {
    const { body } = await openCharts('fastp')
    await screen.findByRole('heading', { name: WORDS.chartReads })
    expect(body.charts.caption).toBeTruthy()
    for (const title of TITLES) {
      expect(within(block(title)).getByText(body.charts.caption)).toBeInTheDocument()
    }
    expect(screen.getByText(WORDS.chartsLead)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: WORDS.chartsHeading })).toBeInTheDocument()
    // With base pairs measured every chart is drawn.
    for (const title of TITLES) expect(block(title).querySelector('svg')).not.toBeNull()
    expect(block(WORDS.chartBases).querySelectorAll('rect[data-bar]')).toHaveLength(body.charts.bars.length)
  })

  it('states empty, no results and an error in words', async () => {
    for (const name of ['empty', 'no_results', 'error']) {
      const { body, unmount } = await openCharts(name)
      const text = await screen.findByText(body.charts.message)
      expect(text.closest('[data-view-state]')).toHaveAttribute('data-view-state', body.charts.state)
      expect(document.querySelector('[data-qc-chart]')).toBeNull()
      unmount()
    }
  })
})
