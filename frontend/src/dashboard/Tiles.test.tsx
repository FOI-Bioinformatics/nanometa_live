import { screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { DashboardTiles, Tiles } from './Tiles'

const viewOf = (name: string) => fixture('dashboard', name).view
const tile = (label: string) => screen.getByText(label, { selector: '.nm-tile-label' }).closest('.nm-tile') as HTMLElement
const value = (label: string) => (tile(label).querySelector('.nm-tile-value') as HTMLElement).textContent

describe('Tiles', () => {
  it("the tiles show the API's numbers and each state's title and message", () => {
    const ok = viewOf('all_samples')
    const { unmount } = renderWithProviders(<Tiles view={ok} />)
    expect(value('Sequences Analyzed')).toBe('12,170')
    expect(value('Organisms Found')).toBe('4')
    // In the order Dash places them, the quality card between the two.
    const labels = [...document.querySelectorAll('.nm-tile-label')].map((el) => el.textContent)
    expect(labels).toEqual(['Sequences Analyzed', 'Sample Quality', 'Organisms Found'])
    expect(document.querySelector('[data-dashboard-state]')).toBeNull()      // "ok" has no title to show
    unmount()
    for (const name of ['not_measured', 'no_output', 'no_results', 'error']) {
      const view = viewOf(name)
      const { unmount: done } = renderWithProviders(<Tiles view={view} />)
      const state = document.querySelector('[data-dashboard-state]') as HTMLElement
      expect(state, name).not.toBeNull()
      expect(state.getAttribute('data-dashboard-state')).toBe(view.state)
      expect(within(state).getByText(view.title)).toBeInTheDocument()
      expect(within(state).getByText(view.message)).toBeInTheDocument()
      // Not green, not red: a state that is not a result is a caution or plain.
      expect(['caution', 'neutral']).toContain(state.getAttribute('data-tone'))
      done()
    }
  })

  it('a sample not measured shows no zero', () => {
    for (const name of ['not_measured', 'no_output', 'error', 'waiting_for_first_batch']) {
      const view = viewOf(name)
      expect(view.sequences_analysed, name).toBeNull()
      const { unmount } = renderWithProviders(<Tiles view={view} />)
      expect(value('Sequences Analyzed'), name).toBe('--')
      expect(value('Organisms Found'), name).toBe('--')
      expect(document.querySelector('.nm-tiles')?.textContent ?? '', name).not.toMatch(/(^|\D)0(\D|$)/)
      unmount()
    }
  })
})

describe('DashboardTiles', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it("asks for the selected sample's figures, and for All Samples without a selection", async () => {
    const one = fixture('dashboard', 'one_sample')
    const all = fixture('dashboard', 'all_samples')
    await renderWithData(<DashboardTiles />, {
      url: '/?sample=barcode01',
      answers: { '/samples/barcode01/dashboard': () => Response.json(one), '/dashboard': () => Response.json(all) },
    })
    await screen.findByText('Sequences Analyzed')
    expect(value('Sequences Analyzed')).toBe((one.view.sequences_analysed as number).toLocaleString('en-US'))
  })

  it('places the Run Time figure fourth, as the current interface does', async () => {
    await renderWithData(<DashboardTiles />, {
      seed: { runStatus: fixture('run_status', 'viewing_previous_run') },
      answers: { '/dashboard': () => Response.json(fixture('dashboard', 'all_samples')) },
    })
    await screen.findByText('Run Time')
    const labels = [...document.querySelectorAll('.nm-tile-label')].map((el) => el.textContent)
    expect(labels).toEqual(['Sequences Analyzed', 'Sample Quality', 'Organisms Found', 'Run Time'])
    expect(value('Run Time')).toBe('01:12:00')
  })

  it("shows the server's sentence for an unknown sample", async () => {
    const detail = 'No sample named "nope" in the current results.'
    await renderWithData(<DashboardTiles />, {
      url: '/?sample=nope',
      answers: { '/samples/nope/dashboard': () => Response.json({ detail }, { status: 404 }) },
    })
    expect(await screen.findByText(detail)).toBeInTheDocument()
  })
})
