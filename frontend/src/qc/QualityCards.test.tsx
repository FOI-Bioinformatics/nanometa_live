import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { QualityCards } from './QualityCards'
import { WORDS } from './words'

const card = (name: string) => screen.getByRole('region', { name }) as HTMLElement
const metric = (region: HTMLElement, key: string) => region.querySelector(`[data-qc-metric="${key}"]`) as HTMLElement

const noReservedColour = (el: Element) => {
  for (const node of [el, ...el.querySelectorAll('*')]) {
    expect(node.getAttribute('style') ?? '').not.toMatch(/tone-(ok|danger)/)
  }
}

describe('QualityCards', () => {
  it('the cards show their words and icons, not recorded is a caution, never green or red', () => {
    const base = fixture('qc', 'all_samples').view
    // Q30 was not recorded by the QC output: its mark and Dash's word, as a caution.
    const view = {
      ...base,
      base_quality: {
        ...base.base_quality!,
        q30: { value: null, text: '--', level: 'not_measured' as const, label: 'Not recorded' },
        accent: 'good' as const,
      },
    }
    renderWithProviders(<QualityCards view={view} />)
    expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(`${WORDS.afterFiltering} ${view.after_filtering_heading}`)
    const bq = card(WORDS.baseQuality)
    const rs = card(WORDS.readStatistics)
    const banded = [
      [metric(bq, 'q20'), view.base_quality.q20],
      [metric(bq, 'q30'), view.base_quality.q30],
      [metric(rs, 'n50'), view.read_statistics!.n50],
      [metric(rs, 'gc'), view.read_statistics!.gc],
    ] as const
    for (const [el, b] of banded) {
      expect(el).toHaveTextContent(b.text)
      expect(el).toHaveTextContent(b.label)
      expect(el.getAttribute('data-level')).toBe(b.level)
      expect(el.querySelector('svg')).not.toBeNull()
      expect(el.getAttribute('data-tone')).toBe(b.level === 'not_measured' || b.level === 'poor' ? 'caution' : 'neutral')
    }
    expect(metric(bq, 'q30').getAttribute('data-tone')).toBe('caution')
    expect(metric(bq, 'q30')).toHaveTextContent('Not recorded')
    expect(metric(bq, 'total')).toHaveTextContent(view.base_quality.total_bases_text)
    expect(metric(bq, 'total')).toHaveTextContent(view.base_quality.total_bases_detail)
    expect(metric(rs, 'mean')).toHaveTextContent(view.read_statistics!.mean_length_text)
    // The accent is the card's own level, as sent.
    expect(bq.getAttribute('data-accent')).toBe('good')
    noReservedColour(bq)
    noReservedColour(rs)
  })

  it('the Read Statistics card keeps the informational accent of the current interface', () => {
    // Dash draws this card's left accent in its info blue whatever the values
    // (organism_components.py ReadStatisticsCard, card_accent); blue is not reserved.
    for (const name of ['fastp', 'all_samples']) {
      const { unmount } = renderWithProviders(<QualityCards view={fixture('qc', name).view} />)
      const rs = card(WORDS.readStatistics)
      expect(rs.getAttribute('data-accent'), name).toBe('info')
      expect(rs.style.borderLeftColor, name).toBe('var(--nm-tone-info-border)')
      unmount()
    }
  })

  it('the length change is the text sent with its direction in words', () => {
    const view = fixture('qc', 'fastp').view
    renderWithProviders(<QualityCards view={view} />)
    const mean = metric(card(WORDS.readStatistics), 'mean')
    expect(mean).toHaveTextContent(view.read_statistics!.length_change_text as string)
    // The change takes the place of the exact mean, as in the current interface.
    expect(mean.querySelector('.nm-qc-band')?.textContent).toBe(
      `${view.read_statistics!.length_change_text as string}shorter than the raw reads`)
  })

  it('the read-set note and its mismatch are shown under the card', () => {
    const view = fixture('qc', 'read_set_mismatch').view
    renderWithProviders(<QualityCards view={view} />)
    for (const [name, note] of [[WORDS.baseQuality, view.base_quality!.read_set!], [WORDS.readStatistics, view.read_statistics!.read_set!]] as const) {
      const region = card(name)
      expect(within(region).getByText(note.caption)).toBeInTheDocument()
      const mismatch = within(region).getByText(note.mismatch as string)
      expect(mismatch.closest('[data-tone]')?.getAttribute('data-tone')).toBe('caution')
    }
  })

  it('no mismatch line when the two counts agree', () => {
    const view = fixture('qc', 'seqkit_only').view
    renderWithProviders(<QualityCards view={view} />)
    expect(screen.getAllByText(view.base_quality!.read_set!.caption)).toHaveLength(2)
    expect(document.querySelector('[data-qc-mismatch]')).toBeNull()
  })

  it('the sparkline is shown only when the API sends a curve', () => {
    const fastp = fixture('qc', 'fastp').view
    const { unmount } = renderWithProviders(<QualityCards view={fastp} />)
    const spark = card(WORDS.baseQuality).querySelectorAll('.nm-chart-spark')
    expect(spark).toHaveLength(1)
    expect([...spark[0].querySelectorAll('[data-ref]')].map((l) => l.getAttribute('data-ref'))).toEqual(['Q20', 'Q30'])
    unmount()
    const seqkit = fixture('qc', 'seqkit_only').view
    renderWithProviders(<QualityCards view={seqkit} />)
    expect(document.querySelector('.nm-chart-spark')).toBeNull()
    expect(screen.getByText(seqkit.base_quality!.curve_note as string)).toBeInTheDocument()
  })

  it('a card the view holds no data for shows the empty state of the current interface', () => {
    const base = fixture('qc', 'fastp').view
    renderWithProviders(<QualityCards view={{ ...base, read_statistics: null }} />)
    const rs = card(WORDS.readStatistics)
    expect(rs).toHaveTextContent(WORDS.noReadStatisticsTitle)
    expect(rs).toHaveTextContent(WORDS.noReadStatisticsMessage)
    expect(card(WORDS.baseQuality)).toHaveTextContent(base.base_quality!.q20.text)
  })
})
