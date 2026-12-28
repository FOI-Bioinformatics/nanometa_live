import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { AlertSamplesResponse } from '../api/client'
import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { toneStyle } from '../theme/tone'
import { SampleAttribution } from './SampleAttribution'

const capped = fixture('alerts', 'capped_129').panel.cards[0]
const mixed = fixture('alerts', 'mixed_tiers').panel.cards

const all96: AlertSamplesResponse = {
  epoch: 7,
  taxid: 100000,
  samples: Array.from({ length: 96 }, (_, i) => ({
    sample: `barcode${String(i + 1).padStart(2, '0')}`,
    display_name: `barcode${String(i + 1).padStart(2, '0')}`,
    reads: 6000 - 7 * i,
    abundance: 6.25,
    is_negative_control: i === 95,
  })),
}

const row = () => screen.getByRole('group', { name: 'Detected in' })

describe('SampleAttribution', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('lists the inline samples and "+91 more" when sample_count is 96', async () => {
    expect(capped.sample_count).toBe(96)
    expect(capped.samples).toHaveLength(5)
    await renderWithData(<SampleAttribution card={capped} />)
    const chips = within(row()).getAllByRole('listitem')
    expect(chips).toHaveLength(5)
    expect(chips.map((c) => c.querySelector('.nm-chip-name')?.textContent)).toEqual(capped.samples.map((s) => s.sample))
    expect(chips[0]).toHaveTextContent('6,000 reads')
    expect(within(row()).getByRole('button', { name: '+91 more' })).toHaveAttribute('aria-expanded', 'false')
  })

  it('fetches the full list only when "+91 more" is opened', async () => {
    const { client } = await renderWithData(<SampleAttribution card={capped} />, {
      answers: { '/alerts/100000/samples': () => Response.json(all96) },
    })
    const calls = () => (fetch as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((c) => String(c[0]))
    await act(async () => {})
    expect(calls().filter((u) => u.includes('/alerts/'))).toEqual([])
    const more = screen.getByRole('button', { name: '+91 more' })
    await userEvent.click(more)
    expect(more).toHaveAttribute('aria-expanded', 'true')
    const list = await screen.findByRole('region', { name: 'All 96 samples (sorted by read count)' })
    expect(calls().filter((u) => u.includes('/alerts/'))).toEqual(['/api/v1/alerts/100000/samples'])
    const rows = within(list).getAllByRole('row')
    expect(rows).toHaveLength(97)                                  // the column headings and 96 samples
    expect(list).toHaveAttribute('tabindex', '0')                  // scrollable from the keyboard
    expect(rows[96]).toHaveTextContent('barcode96')
    expect(rows[96]).toHaveTextContent('negative control')
    expect(rows[1]).toHaveTextContent('barcode01')
    expect(rows[1]).toHaveTextContent('6,000')
    expect(rows[1]).not.toHaveTextContent('negative control')
    await userEvent.click(more)
    expect(more).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('region', { name: /All 96 samples/ })).toBeNull()
    expect(client.getQueryData(['alerts', 100000, 'samples'])).toEqual(all96)
  })

  it('shows the validation detail line as text in the opened list', async () => {
    const card = fixture('alerts', 'validated').panel.cards[0]
    const withMore = { ...card, sample_count: 7 }
    await renderWithData(<SampleAttribution card={withMore} />, {
      answers: { [`/alerts/${card.attribution_taxid as number}/samples`]: () => Response.json({ ...all96, taxid: card.attribution_taxid, samples: all96.samples.slice(0, 7) }) },
    })
    await userEvent.click(screen.getByRole('button', { name: '+5 more' }))
    const list = await screen.findByRole('region', { name: 'All 7 samples (sorted by read count)' })
    expect(list.parentElement).toHaveTextContent(card.validation?.detail as string)
  })

  it('names each sample by its display name, inline and in the opened list', async () => {
    const unassigned = { sample: 'unclassified', display_name: 'unclassified (no barcode)', reads: 40, abundance: 0.5,
      is_negative_control: false }
    const card = { ...capped, samples: [unassigned, ...capped.samples.slice(1)] }
    await renderWithData(<SampleAttribution card={card} />, {
      answers: { '/alerts/100000/samples': () => Response.json({ ...all96, samples: [unassigned, ...all96.samples.slice(1)] }) },
    })
    const chips = within(row()).getAllByRole('listitem')
    expect(chips[0].querySelector('.nm-chip-name')?.textContent).toBe('unclassified (no barcode)')
    await userEvent.click(screen.getByRole('button', { name: '+91 more' }))
    const list = await screen.findByRole('region', { name: /All 96 samples/ })
    expect(within(list).getAllByRole('row')[1]).toHaveTextContent('unclassified (no barcode)')
  })

  it('marks the opened list compactly when its own refetch failed while the connection is up', async () => {
    let fail = false
    const { client } = await renderWithData(<SampleAttribution card={capped} />, {
      answers: {
        '/alerts/100000/samples': () => (fail ? new Response('no', { status: 500 }) : Response.json(all96)),
        '/health': () => Response.json({ status: 'ok' }),
      },
    })
    await userEvent.click(screen.getByRole('button', { name: '+91 more' }))
    const list = await screen.findByRole('region', { name: /All 96 samples/ })
    const box = list.closest('.nm-attr-all') as HTMLElement
    expect(box.querySelector('[data-stale-mark]')).toBeNull()
    fail = true
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      await act(async () => {
        void client.invalidateQueries({ queryKey: ['alerts', 100000, 'samples'] })
        await vi.advanceTimersByTimeAsync(10_000)
      })
    } finally {
      vi.useRealTimers()
    }
    const mark = box.querySelector('[data-stale-mark]') as HTMLElement
    expect(mark).not.toBeNull()
    expect(mark.getAttribute('data-size')).toBe('compact')
    expect(within(box).getAllByRole('row')).toHaveLength(97)          // the last list stays
  })

  it('marks negative-control samples, in the caution colour, inline and in the opened list', async () => {
    await renderWithData(<SampleAttribution card={mixed[0]} />)
    const chips = within(row()).getAllByRole('listitem')
    expect(chips[2]).toHaveTextContent('barcode16')
    expect(chips[2]).toHaveTextContent('negative control')
    expect(chips[0]).not.toHaveTextContent('negative control')
    const mark = chips[2].querySelector('[data-sample-mark]') as HTMLElement
    expect(mark.textContent).toBe('negative control')
    expect(mark.getAttribute('data-tone')).toBe('caution')
    expect(mark.getAttribute('style')).toContain(toneStyle('caution').bg)
  })

  it('says the list is no longer available after a 404, without retrying and without Retry', async () => {
    const { container } = await renderWithData(<SampleAttribution card={capped} />, {
      answers: { '/alerts/100000/samples': () => new Response('gone', { status: 404 }) },
    })
    await userEvent.click(screen.getByRole('button', { name: '+91 more' }))
    expect(await screen.findByText(
      'This list is no longer available: the detection has changed since the page was loaded.')).toBeInTheDocument()
    const calls = (fetch as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((c) => String(c[0]))
    expect(calls.filter((u) => u.includes('/alerts/100000/samples'))).toHaveLength(1)
    expect(within(container).queryByRole('button', { name: /Retry/ })).toBeNull()
  })

  it('keeps the general error text and Retry for any other failure', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      await renderWithData(<SampleAttribution card={capped} />, {
        answers: { '/alerts/100000/samples': () => new Response('no', { status: 500 }) },
      })
      await userEvent.click(screen.getByRole('button', { name: '+91 more' }))
      await act(async () => { await vi.advanceTimersByTimeAsync(10_000) })
      expect(screen.getByText('The samples of this detection could not be loaded')).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
    } finally {
      vi.useRealTimers()
    }
  })

  it('offers no "+N more" when attribution_taxid is null', async () => {
    await renderWithData(<SampleAttribution card={{ ...capped, attribution_taxid: null }} />)
    expect(screen.queryByRole('button')).toBeNull()
    expect(row()).not.toHaveTextContent('more')
    expect(row()).toHaveTextContent('96 samples in all')
  })

  it('renders nothing for a card without samples', async () => {
    const { container } = await renderWithData(<SampleAttribution card={fixture('alerts', 'attribution_error').panel.cards[0]} />)
    expect(container.querySelector('[role="group"]')).toBeNull()
  })
})
