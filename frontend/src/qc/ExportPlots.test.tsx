import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { DOWNLOAD_SPACING_MS, plotStamp, QC_PLOT_CHART, QC_PLOT_NAMES, qcPlotFileNames, saveQcPlots } from './plotFiles'
import { QcCharts } from './QcCharts'
import { OWN_WORDS, WORDS } from './words'

// The canvas draw is the browser's (Task 7's Chromium test); here the PNG is
// a stand-in and the download is recorded.
const saved: { name: string; svg: SVGSVGElement }[] = []
const savedAt: number[] = []
vi.mock('../charts/savePng', async (importOriginal) => {
  const real = await importOriginal<typeof import('../charts/savePng')>()
  const made = new Map<Blob, SVGSVGElement>()
  return {
    ...real,
    svgToPng: vi.fn(async (svg: SVGSVGElement) => {
      const blob = new Blob(['png'], { type: 'image/png' })
      made.set(blob, svg)
      return blob
    }),
    saveBlob: vi.fn((blob: Blob, name: string) => {
      saved.push({ name, svg: made.get(blob) as SVGSVGElement })
      savedAt.push(performance.now())
    }),
  }
})

const textOf = (svg: SVGSVGElement) => [...svg.querySelectorAll('text')].map((t) => t.textContent).join(' ').replace(/\s+/g, ' ')
const count = () => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === '/api/v1/qc/charts').length

async function show(name: string) {
  const body = fixture('qc_charts', name)
  await renderWithData(<QcCharts />, { answers: { '/qc/charts': () => Response.json(body) } })
  return body
}

async function exportPlots(base?: string) {
  await userEvent.click(screen.getByRole('button', { name: WORDS.exportPlots }))
  const dialog = await screen.findByRole('dialog', { name: WORDS.exportPlotsTitle })
  if (base !== undefined) await userEvent.type(within(dialog).getByLabelText(WORDS.baseFilename), base)
  await userEvent.click(within(dialog).getByRole('button', { name: WORDS.exportButton }))
}

describe('qcPlotFileNames', () => {
  it("qcPlotFileNames reproduces Dash's names", () => {
    // Dash's _write_plot_images: f"{base}_{figure_names[i]}_{timestamp}.png" over
    // ["cumul_reads", "cumul_bp", "batch_reads", "batch_bp"], base "qc_plots" when none is typed.
    const names = qcPlotFileNames('', '20261203_141516')
    expect(Object.keys(names)).toEqual(['cumul_reads', 'cumul_bp', 'batch_reads', 'batch_bp'])
    expect(Object.values(names)).toEqual([
      'qc_plots_cumul_reads_20261203_141516.png',
      'qc_plots_cumul_bp_20261203_141516.png',
      'qc_plots_batch_reads_20261203_141516.png',
      'qc_plots_batch_bp_20261203_141516.png',
    ])
    expect(qcPlotFileNames('run7', 'S').batch_bp).toBe('run7_batch_bp_S.png')
    expect(qcPlotFileNames('  ', 'S').cumul_reads).toBe('qc_plots_cumul_reads_S.png')
    // datetime.now().strftime("%Y%m%d_%H%M%S"), in local time.
    expect(plotStamp(new Date(2026, 11, 3, 4, 5, 6))).toBe('20261203_040506')
    // Each file is the drawn chart Dash drew as that figure (cumul-reads-graph,
    // cumul-bp-graph, reads-graph, bp-graph).
    expect(QC_PLOT_NAMES.map((n) => QC_PLOT_CHART[n])).toEqual(['cumul-reads', 'cumul-bases', 'reads', 'bases'])
  })
})

describe('saveQcPlots', () => {
  it('hands the four files over one at a time, DOWNLOAD_SPACING_MS apart', async () => {
    // WebKit (Safari) keeps only the last of several downloads started in
    // one task: four clicks in a row saved one file of four.
    saved.length = 0
    savedAt.length = 0
    const names = await saveQcPlots(document.createElement('div'), 'run', '', new Date(2026, 11, 15, 17, 0, 0))
    expect(saved.map((f) => f.name)).toEqual(names)
    expect(names).toHaveLength(4)
    const gaps = savedAt.slice(1).map((t, i) => t - savedAt[i])
    for (const gap of gaps) expect(gap).toBeGreaterThanOrEqual(DOWNLOAD_SPACING_MS - 5)
  })
})

describe('Export Plots', () => {
  beforeEach(() => {
    saved.length = 0
    installStreamFakes()
  })
  afterEach(() => uninstallStreamFakes())

  it('Export Plots saves four files and opens the charts section first if it is closed', async () => {
    const body = await show('fastp')
    const toggle = screen.getByRole('button', { name: WORDS.chartsTitle })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(count()).toBe(0)
    await exportPlots()
    // The charts are drawn only when the section is open: the export opens it.
    await waitFor(() => expect(saved).toHaveLength(4))
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(count()).toBe(1)
    const stamp = /^qc_plots_cumul_reads_(\d{8}_\d{6})\.png$/.exec(saved[0].name)?.[1] as string
    expect(stamp).toBeTruthy()
    expect(saved.map((s) => s.name)).toEqual(Object.values(qcPlotFileNames('qc_plots', stamp)))
    // Each file is its own chart, under its own title, with the caption that says what the charts measure.
    const titles = [WORDS.chartCumulReads, WORDS.chartCumulBases, WORDS.chartReads, WORDS.chartBases]
    saved.forEach((s, i) => {
      expect(s.svg.querySelector('text')?.textContent).toBe(titles[i])
      expect(s.svg.querySelector('svg')).not.toBeNull()
      expect(textOf(s.svg)).toContain(body.charts.caption.split(' ').slice(0, 6).join(' '))
    })
    expect(saved[0].svg.querySelector('svg polyline, svg [data-lone-point]')).not.toBeNull()
    expect(saved[2].svg.querySelectorAll('svg rect[data-bar]')).toHaveLength(body.charts.bars.filter((b) => b.reads !== null).length)
    // The page says which files it handed to the browser; it does not claim
    // they were saved (a multiple-download prompt can block some; F-M2).
    const status = screen.getByRole('status')
    await waitFor(() => expect(status).toHaveTextContent(OWN_WORDS.plotsSaved))
    expect(OWN_WORDS.plotsSaved).toBe('Handed to the browser to download:')
    expect(status.textContent).not.toMatch(/saved/i)
    for (const s of saved) expect(status).toHaveTextContent(s.name)
  })

  it('a typed base name names the files, and an open section is not closed', async () => {
    await show('fastp')
    await userEvent.click(screen.getByRole('button', { name: WORDS.chartsTitle }))
    await screen.findByRole('heading', { name: WORDS.chartReads })
    await exportPlots('run7')
    await waitFor(() => expect(saved).toHaveLength(4))
    expect(saved.every((s) => s.name.startsWith('run7_'))).toBe(true)
    expect(screen.getByRole('button', { name: WORDS.chartsTitle })).toHaveAttribute('aria-expanded', 'true')
    expect(count()).toBe(1)
  })

  it('a chart not measured is saved as drawn with its own text', async () => {
    const body = await show('kraken2_only')
    await exportPlots()
    await waitFor(() => expect(saved).toHaveLength(4))
    const note = body.charts.bases_note as string
    for (const i of [1, 3]) {
      // The base-pair charts: no plot, the sentence the page shows in its place.
      expect(saved[i].svg.querySelector('svg')).toBeNull()
      expect(textOf(saved[i].svg)).toContain(note)
    }
    for (const i of [0, 2]) expect(saved[i].svg.querySelector('svg')).not.toBeNull()
  })

  it('with no charts drawn nothing is saved and the charts\' own words are stated', async () => {
    const body = await show('empty')
    await exportPlots()
    const status = screen.getByRole('status')
    await waitFor(() => expect(status).toHaveTextContent(body.charts.message))
    expect(saved).toHaveLength(0)
  })

  it('Cancel closes the dialog and saves nothing; the dialog has no axe violations', async () => {
    await show('fastp')
    await userEvent.click(screen.getByRole('button', { name: WORDS.exportPlots }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.exportPlotsTitle })
    expect(within(dialog).getByLabelText(WORDS.baseFilename)).toHaveAttribute('placeholder', WORDS.baseFilenamePlaceholder)
    expect(await axeViolations(document.body)).toEqual([])
    await userEvent.click(within(dialog).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(saved).toHaveLength(0)
    expect(screen.getByRole('button', { name: WORDS.chartsTitle })).toHaveAttribute('aria-expanded', 'false')
  })
})
