import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { Guidance } from './Guidance'

type GuidanceView = ReturnType<typeof fixture<'qc'>>['view']['guidance']

const ACTION: GuidanceView = {
  tone: 'action',
  lead: 'Action needed: ',
  items: ['Only 40.0% of sequences passed quality filtering. Check the sample preparation and the flow cell.',
    'Fewer than 1,000 total sequences. Continue sequencing for more reliable results, especially for low-abundance organisms.'],
  body: null,
}

const noReservedColour = (el: Element) => {
  for (const node of [el, ...el.querySelectorAll('*')]) {
    expect(node.getAttribute('style') ?? '').not.toMatch(/tone-(ok|danger)/)
  }
}

describe('Guidance', () => {
  it('the guidance shows its lead and items verbatim, caution never red, good never green', () => {
    const good = fixture('qc', 'all_samples').view.guidance
    const review = fixture('qc', 'read_set_mismatch').view.guidance
    for (const [g, tone] of [[good, 'neutral'], [review, 'caution'], [ACTION, 'caution']] as const) {
      const { unmount } = renderWithProviders(<Guidance guidance={g} />)
      const box = document.querySelector('[data-guidance-tone]') as HTMLElement
      expect(box.getAttribute('data-guidance-tone')).toBe(g.tone)
      expect(box.getAttribute('data-tone')).toBe(tone)
      expect(box.querySelector('strong')?.textContent).toBe((g.lead as string).trim())
      if (g.body) expect(box).toHaveTextContent(g.body)
      const items = within(box).queryAllByRole('listitem').map((li) => li.textContent)
      expect(items).toEqual(g.items)
      expect(box.querySelector('svg')).not.toBeNull()
      noReservedColour(box)
      unmount()
    }
  })

  it('draws nothing when there is no guidance', () => {
    const none = fixture('qc', 'not_measured').view.guidance
    const { container } = renderWithProviders(<Guidance guidance={none} />)
    expect(container.querySelector('[data-guidance-tone]')).toBeNull()
    expect(screen.queryByRole('listitem')).toBeNull()
  })
})
