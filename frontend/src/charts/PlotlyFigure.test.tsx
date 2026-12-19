import { MantineProvider } from '@mantine/core'
import { waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../test/render'
import { cssVariablesResolver, theme } from '../theme/theme'
import { tokens } from '../theme/tokens'
import { FIGURE_WORDS } from './figureWords'
import { PlotlyFigure, type PlotlyFigureProps } from './PlotlyFigure'

// The partial bundle is replaced by a recorder: jsdom cannot lay out a plot,
// and these tests are about what the wrapper hands to plotly.
const plotly = vi.hoisted(() => {
  const handlers: Record<string, (() => void)[]> = {}
  const api = {
    handlers,
    react: vi.fn(async (el: HTMLElement & { on?: unknown }) => {
      el.on = (name: string, fn: () => void) => {
        ;(handlers[name] ??= []).push(fn)
      }
      return el
    }),
    purge: vi.fn(),
    Plots: { resize: vi.fn() },
  }
  return api
})
vi.mock('./plotly', () => ({ default: plotly }))

const placed = vi.hoisted(() => vi.fn())
vi.mock('./sankeyLabels', () => ({ placeSankeyLabels: placed }))

function figure(): PlotlyFigureProps['figure'] {
  return {
    data: [{ type: 'sankey', node: { label: ['root', 'Bacteria'], color: ['#888', '#d62728'] } }],
    layout: {
      height: 600,
      margin: { l: 10, r: 10, t: 10, b: 10 },
      paper_bgcolor: 'white',
      plot_bgcolor: '#fafafa',
      font: { size: 12, family: 'Arial' },
    },
  }
}

beforeEach(() => {
  plotly.react.mockClear()
  plotly.purge.mockClear()
  placed.mockClear()
  for (const k of Object.keys(plotly.handlers)) delete plotly.handlers[k]
})

describe('PlotlyFigure', () => {
  it('draws the figure it is given and purges it on unmount', async () => {
    const fig = figure()
    const onDrawn = vi.fn()
    const view = renderWithProviders(<PlotlyFigure figure={fig} title="Taxonomy Sankey" onDrawn={onDrawn} />)
    await waitFor(() => expect(plotly.react).toHaveBeenCalledTimes(1))
    const [el, data] = plotly.react.mock.calls[0] as unknown as [HTMLElement, unknown[]]
    expect(el).toBe(view.getByRole('figure', { name: 'Taxonomy Sankey' }).querySelector('[data-plotly-root]'))
    expect(data).toEqual(fig.data)
    await waitFor(() => expect(onDrawn).toHaveBeenCalledTimes(1))
    // The labels are placed after each redraw plotly reports.
    expect(plotly.handlers.plotly_afterplot).toHaveLength(1)
    const before = placed.mock.calls.length
    plotly.handlers.plotly_afterplot[0]()
    expect(placed).toHaveBeenCalledTimes(before + 1)
    expect(placed).toHaveBeenLastCalledWith(el)
    view.unmount()
    expect(plotly.purge).toHaveBeenCalledWith(el)
  })

  it('overrides only the backgrounds and the font colour', async () => {
    const fig = figure()
    const original = structuredClone(fig)
    renderWithProviders(<PlotlyFigure figure={fig} title="Taxonomy Sankey" />)
    await waitFor(() => expect(plotly.react).toHaveBeenCalledTimes(1))
    const [, data, layout] = plotly.react.mock.calls[0] as unknown as [HTMLElement, unknown[], Record<string, unknown>]
    expect(data).toEqual(original.data)
    expect(layout).toEqual({
      ...original.layout,
      paper_bgcolor: 'rgba(0,0,0,0)',
      plot_bgcolor: 'rgba(0,0,0,0)',
      font: { size: 12, family: 'Arial', color: tokens.color.light.text },
    })
    // The figure it was given is left as it was.
    expect(fig).toEqual(original)
  })

  it("keeps plotly's download button and drops the logo", async () => {
    renderWithProviders(<PlotlyFigure figure={figure()} title="Taxonomy Sankey" />)
    await waitFor(() => expect(plotly.react).toHaveBeenCalledTimes(1))
    const config = plotly.react.mock.calls[0][3 as 0]
    expect(config).toEqual({
      displayModeBar: true,
      modeBarButtonsToRemove: ['lasso2d', 'select2d', 'autoScale2d'],
      displaylogo: false,
      responsive: true,
      toImageButtonOptions: {
        format: 'svg', filename: 'taxonomy_visualization', height: 800, width: 1200, scale: 2,
      },
    })
  })

  it('places the labels again once the nodes have moved to their new positions', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const view = renderWithProviders(<PlotlyFigure figure={figure()} title="Taxonomy Sankey" />)
      await waitFor(() => expect(plotly.handlers.plotly_afterplot).toHaveLength(1))
      const el = view.getByRole('figure', { name: 'Taxonomy Sankey' }).querySelector('[data-plotly-root]')
      const afterplot = plotly.handlers.plotly_afterplot[0]
      // A redraw: plotly moves the nodes by a 500 ms transition after it
      // reports the draw, so the labels are placed again once it has ended.
      afterplot()
      const at = placed.mock.calls.length
      await vi.advanceTimersByTimeAsync(400)
      // A second redraw within the transition restarts the wait: one late placement.
      afterplot()
      await vi.advanceTimersByTimeAsync(400)
      expect(placed).toHaveBeenCalledTimes(at + 1)
      await vi.advanceTimersByTimeAsync(200)
      expect(placed).toHaveBeenCalledTimes(at + 2)
      expect(placed).toHaveBeenLastCalledWith(el)
      // A pending placement is dropped when the figure goes.
      afterplot()
      const before = placed.mock.calls.length
      view.unmount()
      await vi.advanceTimersByTimeAsync(1000)
      expect(placed).toHaveBeenCalledTimes(before)
    } finally {
      vi.useRealTimers()
    }
  })

  it('shows a skeleton in the figure area until the first draw', async () => {
    // F3: while plotly.js loads and draws, the area under the caption is
    // not blank; once drawn the skeleton goes and redraws show none.
    let finish: (el: HTMLElement) => void = () => {}
    plotly.react.mockImplementationOnce((el: HTMLElement & { on?: unknown }) => {
      el.on = () => {}
      return new Promise<HTMLElement>((resolve) => { finish = resolve })
    })
    const view = renderWithProviders(<PlotlyFigure figure={figure()} title="Taxonomy Sankey" />)
    const fig = view.getByRole('figure', { name: 'Taxonomy Sankey' })
    expect(fig.querySelector('[data-figure-loading]')).not.toBeNull()
    expect(fig).toHaveAttribute('aria-busy', 'true')
    await waitFor(() => expect(plotly.react).toHaveBeenCalledTimes(1))
    expect(fig.querySelector('[data-figure-loading]')).not.toBeNull()
    const el = plotly.react.mock.calls[0][0] as unknown as HTMLElement
    finish(el)
    await waitFor(() => expect(fig.querySelector('[data-figure-loading]')).toBeNull())
    expect(fig).not.toHaveAttribute('aria-busy', 'true')
    view.rerender(
      <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver}>
        <PlotlyFigure figure={{ ...figure(), layout: { ...figure().layout, height: 700 } }} title="Taxonomy Sankey" />
      </MantineProvider>,
    )
    await waitFor(() => expect(plotly.react).toHaveBeenCalledTimes(2))
    expect(fig.querySelector('[data-figure-loading]')).toBeNull()
  })

  it('says so when plotly cannot draw the figure', async () => {
    const logged = vi.spyOn(console, 'error').mockImplementation(() => {})
    plotly.react.mockRejectedValueOnce(new Error('bad figure'))
    const view = renderWithProviders(<PlotlyFigure figure={figure()} title="Taxonomy Sankey" />)
    expect(await view.findByRole('alert')).toHaveTextContent(FIGURE_WORDS.drawFailed)
    expect(view.container.querySelector('[data-figure-loading]')).toBeNull()
    expect(logged).toHaveBeenCalledWith('plotly.js could not draw the figure', expect.any(Error))
    logged.mockRestore()
  })
})
