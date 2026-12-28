import { render, screen, within } from '@testing-library/react'
import { afterAll, beforeAll, describe, expect, it, vi } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { MultiqcEmbed, PipelineReportsCard } from './PipelineReports'

const viewOf = (name: string) => {
  const view = fixture('reports', name).view
  if (view === null) throw new Error(`reports.${name} has no view`)
  return view
}

// axe draws the links' icons on a canvas to compare them with text; jsdom
// has no canvas and prints "Not implemented" for each call. No canvas
// context: axe skips that comparison, as it does in jsdom without the mock.
beforeAll(() => {
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(() => null)
})
afterAll(() => {
  vi.restoreAllMocks()
})

const card = () => screen.getByRole('region', { name: 'Pipeline Reports' })
const itemOf = (label: string) => within(card()).getAllByRole('listitem').find((li) => li.textContent?.includes(label)) as HTMLElement

describe('PipelineReportsCard', () => {
  it('a report not produced says so and offers no link', () => {
    const view = viewOf('batch_run')
    renderWithProviders(<PipelineReportsCard reports={view.pipeline_reports} note={view.pipeline_reports_note} />)
    const items = within(card()).getAllByRole('listitem')
    expect(items).toHaveLength(view.pipeline_reports.length)
    for (const r of view.pipeline_reports) {
      const item = itemOf(r.label)
      expect(within(item).getByText(r.description)).toBeInTheDocument()
      if (r.produced) {
        const link = within(item).getByRole('link')
        // The link is the API's, as sent, and opens in a new tab.
        expect(link.getAttribute('href')).toBe(r.url)
        expect(link.getAttribute('href')).toBe(`/api/v1/reports/files/${r.key}`)
        expect(link).toHaveAttribute('target', '_blank')
        expect(link).toHaveAttribute('rel', 'noopener noreferrer')
        expect(within(item).queryByText(r.label_not_produced)).toBeNull()
      } else {
        expect(within(item).queryByRole('link')).toBeNull()
        expect(within(item).getByText(r.label_not_produced)).toBeInTheDocument()
      }
    }
    // Some are produced, so the note is empty and not shown.
    expect(view.pipeline_reports_note).toBe('')
  })

  it('names each link by its report, and states when none was produced', async () => {
    const view = viewOf('batch_run')
    const { container, unmount } = renderWithProviders(
      <PipelineReportsCard reports={view.pipeline_reports} note={view.pipeline_reports_note} />)
    expect(within(card()).getByRole('link', { name: /MultiQC Report/ })).toBeInTheDocument()
    expect(await axeViolations(container)).toEqual([])
    unmount()
    const none = viewOf('no_results')
    renderWithProviders(<PipelineReportsCard reports={none.pipeline_reports} note={none.pipeline_reports_note} />)
    expect(within(card()).queryAllByRole('link')).toHaveLength(0)
    expect(within(card()).getByText(none.pipeline_reports_note)).toBeInTheDocument()
  })
})

describe('MultiqcEmbed', () => {
  it('MultiQC is embedded sandboxed and opens in a new tab', () => {
    const view = viewOf('batch_run')
    const report = view.pipeline_reports.find((r) => r.key === view.multiqc_key)
    renderWithProviders(<MultiqcEmbed reports={view.pipeline_reports} multiqcKey={view.multiqc_key} frameKey="k" />)
    const region = screen.getByRole('region', { name: 'MultiQC (embedded)' })
    const frame = region.querySelector('iframe') as HTMLIFrameElement
    expect(frame.getAttribute('src')).toBe(report?.url)
    // Scripts only: no same-origin access, no forms, no pop-ups, no navigation of the page.
    expect(frame.getAttribute('sandbox')).toBe('allow-scripts')
    expect(frame.getAttribute('title')).toBe(report?.label)
    const link = within(region).getByRole('link', { name: 'Open in a new tab' })
    expect(link.getAttribute('href')).toBe(report?.url)
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('a new frame key (results folder or content stamp) loads the frame again', () => {
    // The frame's URL is the same for every folder; without a new frame the
    // browser kept the previous run's MultiQC beside the new listing.
    const view = viewOf('batch_run')
    const draw = (frameKey: string) => (
      <MultiqcEmbed reports={view.pipeline_reports} multiqcKey={view.multiqc_key} frameKey={frameKey} />)
    // Plain render: rerender keeps the same root, so a new frame is the
    // embed's own doing (the component uses no Mantine context).
    const { container, rerender } = render(draw('/results/a\ns1'))
    const frame = () => container.querySelector('iframe') as HTMLIFrameElement
    const first = frame()
    rerender(draw('/results/a\ns1'))
    expect(frame()).toBe(first)
    rerender(draw('/results/b\ns1'))
    const second = frame()
    expect(second).not.toBe(first)
    rerender(draw('/results/b\ns2'))
    expect(frame()).not.toBe(second)
  })

  it('embeds nothing when MultiQC was not produced', () => {
    const view = viewOf('no_results')
    const { container } = renderWithProviders(<MultiqcEmbed reports={view.pipeline_reports} multiqcKey={view.multiqc_key} frameKey="k" />)
    expect(container.querySelector('iframe')).toBeNull()
    expect(screen.queryByRole('region')).toBeNull()
  })
})
