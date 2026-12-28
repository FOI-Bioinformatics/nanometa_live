import { beforeEach, describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../test/render'
import { FIGURE_WORDS } from './figureWords'
import { PlotlyFigure } from './PlotlyFigure'

// The chunk that holds plotly.js cannot be loaded (a network failure, or the
// files of an earlier build after an upgrade): its import rejects.
vi.mock('./plotly', () => {
  throw new Error('Failed to fetch dynamically imported module')
})

const figure = { data: [{ type: 'sankey' }], layout: { height: 600 } }

describe('PlotlyFigure without its chunk', () => {
  beforeEach(() => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
  })

  it('says the figure code did not load and that a reload is the remedy', async () => {
    const view = renderWithProviders(<PlotlyFigure figure={figure} title="Taxonomy Sankey" />)
    const alert = await view.findByRole('alert')
    expect(alert).toHaveTextContent(FIGURE_WORDS.loadFailed)
    expect(FIGURE_WORDS.loadFailed).toMatch(/[Rr]eload the page/)
    expect(alert).not.toHaveTextContent(FIGURE_WORDS.drawFailed)
    // No skeleton stays behind the failure.
    expect(view.container.querySelector('[data-figure-loading]')).toBeNull()
    expect(console.error).toHaveBeenCalledWith('plotly.js could not be loaded', expect.anything())
  })
})
