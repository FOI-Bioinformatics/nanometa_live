import { screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { StageStrip } from './StageStrip'
import { WORDS } from './words'

const slots = () => [...document.querySelectorAll('[data-qc-slot]')] as HTMLElement[]
const deltas = () => [...document.querySelectorAll('[data-qc-delta]')] as HTMLElement[]

/** The strip with the server's clock at `serverNow` (from the sample list), or without one. */
const show = (stage: Parameters<typeof StageStrip>[0]['stage'], serverNow: number | null = null) =>
  renderWithData(<StageStrip stage={stage} />, {
    seed: serverNow === null ? {} : { samples: { ...fixture('samples', 'two'), server_time: serverNow } },
    answers: {},
  })

describe('StageStrip', () => {
  beforeEach(() => { installStreamFakes() })
  afterEach(() => uninstallStreamFakes())

  it('the stage strip shows the three slots and the deltas as sent, never a zero for a missing count', async () => {
    for (const name of ['chopper', 'seqkit_only', 'not_measured', 'fastp']) {
      const stage = fixture('qc', name).view.stage!
      const { unmount } = await show(stage)
      const shown = slots()
      expect(shown.map((s) => s.getAttribute('data-qc-slot')), name).toEqual(['raw', 'filtered', 'classified'])
      for (const [el, slot] of [[shown[0], stage.raw], [shown[1], stage.filtered], [shown[2], stage.classified]] as const) {
        expect(within(el).getByText(slot.heading)).toBeInTheDocument()
        expect(el.querySelector('.nm-qc-count')?.textContent, `${name} ${slot.heading}`).toBe(slot.count_text)
        expect(within(el).getByText(slot.subtitle)).toBeInTheDocument()
        if (slot.note) expect(within(el).getByText(slot.note)).toBeInTheDocument()
        // A count that was not measured is the API's mark, never a zero.
        if (slot.count === null) expect(el.querySelector('.nm-qc-count')?.textContent).not.toMatch(/^0/)
      }
      const [filter, rate] = deltas()
      expect(filter.textContent, name).toBe(stage.filter_delta_text)
      expect(rate).toHaveTextContent(stage.classification_rate.text)
      expect(rate).toHaveTextContent(stage.classification_rate.label)
      expect(rate.getAttribute('data-level')).toBe(stage.classification_rate.level)
      unmount()
    }
    // No Kraken2 total yet: the quality-filtered slot and the classified slot
    // read the not-measured mark, and the rate says Not measured.
    const nothing = fixture('qc', 'not_measured').view.stage!
    await show(nothing)
    expect(slots()[1].querySelector('.nm-qc-count')?.textContent).toBe('--')
    expect(slots()[2].querySelector('.nm-qc-count')?.textContent).toBe('--')
    expect(deltas()[1]).toHaveTextContent('Not measured')
  })

  it('the classification rate is told by its word and icon, never by green or red', async () => {
    for (const name of ['fastp', 'chopper', 'not_measured']) {
      const stage = fixture('qc', name).view.stage!
      const { unmount } = await show(stage)
      const rate = deltas()[1]
      expect(rate.querySelector('svg'), name).not.toBeNull()
      expect(['neutral', 'caution']).toContain(rate.getAttribute('data-tone'))
      for (const el of [rate, ...rate.querySelectorAll('*')]) {
        expect(el.getAttribute('style') ?? '', name).not.toMatch(/tone-(ok|danger)/)
      }
      unmount()
    }
  })

  it('the stage strip ages its data time with the shared age rule', async () => {
    const stage = fixture('qc', 'chopper').view.stage!
    const changed = stage.data_changed_at as number
    const { unmount } = await show(stage, changed + 125)
    const age = document.querySelector('.nm-qc-strip [data-band]') as HTMLElement
    expect(age.textContent).toBe('2m')
    expect(age.getAttribute('data-band')).toBe('ageing')
    unmount()
    // Without the server's clock the age is unknown, never a guess.
    await show(stage)
    expect((document.querySelector('.nm-qc-strip [data-band]') as HTMLElement).textContent).toBe('--')
  })

  it('without a strip it waits for data, as the current interface does', async () => {
    await show(null)
    expect(screen.getByText(WORDS.waitingForData)).toBeInTheDocument()
    expect(slots()).toHaveLength(0)
  })
})
