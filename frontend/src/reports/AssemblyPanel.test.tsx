import { screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { AssemblyPanel } from './AssemblyPanel'

const assemblyOf = (name: string) => {
  const view = fixture('reports', name).view
  if (view === null) throw new Error(`reports.${name} has no view`)
  return view.assembly
}

/** One fixture per state the view model can send. */
const STATES = {
  off: 'batch_run',
  awaiting: 'assembly_awaiting',
  unknown: 'assembly_unknown',
  failed: 'assembly_failed',
  declined: 'assembly_declined',
  produced: 'realtime_run',
} as const

const card = () => screen.getByRole('region', { name: 'Assembly' })

describe('AssemblyPanel', () => {
  it('each assembly state shows its title and message, never an empty card', () => {
    const seen = new Set<string>()
    for (const [state, name] of Object.entries(STATES)) {
      const assembly = assemblyOf(name)
      expect(assembly.state, name).toBe(state)
      const { unmount } = renderWithProviders(<AssemblyPanel assembly={assembly} />)
      const region = card()
      expect(region.getAttribute('data-assembly-state')).toBe(state)
      if (assembly.title) expect(within(region).getByText(assembly.title)).toBeInTheDocument()
      if (assembly.message) expect(within(region).getByText(assembly.message)).toBeInTheDocument()
      // The heading alone is not content: every state says something more.
      const body = region.querySelector('.nm-rep-body') as HTMLElement
      expect(body.textContent?.trim(), state).not.toBe('')
      seen.add(body.textContent ?? '')
      // Red is for ACTION REQUIRED and watched organisms; green for an earned ALL CLEAR.
      for (const el of region.querySelectorAll('[data-tone]')) {
        expect(['neutral', 'caution', 'info'], state).toContain(el.getAttribute('data-tone'))
      }
      unmount()
    }
    expect(seen.size).toBe(6)
    // A failed assembly does not read as one that was never enabled.
    expect(assemblyOf('assembly_failed').title).not.toBe(assemblyOf('batch_run').title)
  })

  it('a decline shows its depth and shortfall', () => {
    const assembly = assemblyOf('assembly_declined')
    renderWithProviders(<AssemblyPanel assembly={assembly} />)
    const rows = within(card()).getAllByRole('listitem')
    expect(rows).toHaveLength(assembly.declined.length)
    const [short, empty] = assembly.declined
    const first = rows[0]
    expect(within(first).getByText(short.target)).toBeInTheDocument()
    expect(within(first).getByText(short.reason_label)).toBeInTheDocument()
    // The pipeline's text states the depth and the shortfall, as sent.
    expect(within(first).getByText(short.detail)).toBeInTheDocument()
    expect(short.detail).toContain('1.9x')
    expect(short.detail).toContain('56 Mb more')
    // The bar is the depth reached as a share of the depth needed.
    const bar = first.querySelector('[data-depth-bar]') as HTMLElement
    expect(bar).not.toBeNull()
    expect((bar.querySelector('[data-depth-fill]') as HTMLElement).style.width).toBe(`${short.depth_percent}%`)
    expect(short.depth_tone).toBe('caution')
    expect(bar.getAttribute('data-tone')).toBe(short.depth_tone)
    // A record without a depth draws no bar and is not shown as 0.
    expect(empty.depth_percent).toBeNull()
    expect(rows[1].querySelector('[data-depth-bar]')).toBeNull()
    expect(within(rows[1]).getByText(empty.detail)).toBeInTheDocument()
  })

  it('the depth bar takes the tone the API decided, not one computed from the share', () => {
    const assembly = assemblyOf('assembly_declined')
    const decided = { ...assembly, declined: [{ ...assembly.declined[0], depth_percent: 50, depth_tone: 'neutral' as const }] }
    renderWithProviders(<AssemblyPanel assembly={decided} />)
    const bar = card().querySelector('[data-depth-bar]') as HTMLElement
    expect(bar.getAttribute('data-tone')).toBe('neutral')
    expect((bar.querySelector('[data-depth-fill]') as HTMLElement).style.width).toBe('50%')
  })

  it('a failed assembly names its tasks and keeps the targets the pipeline declined', () => {
    const assembly = assemblyOf('assembly_failed')
    renderWithProviders(<AssemblyPanel assembly={assembly} />)
    const region = card()
    expect(within(region).getByText(assembly.message)).toBeInTheDocument()
    expect(assembly.message).toContain('barcode03')
    expect(within(region).getByText(assembly.declined_title)).toBeInTheDocument()
    expect(within(region).getByText(assembly.declined_message)).toBeInTheDocument()
    expect(within(region).getByText(assembly.declined[0].detail)).toBeInTheDocument()
  })

  it('a produced assembly shows its figures and contigs, and its declines beside it', () => {
    const assembly = assemblyOf('realtime_run')
    renderWithProviders(<AssemblyPanel assembly={assembly} />)
    const block = screen.getByRole('article', { name: assembly.assemblies[0].target })
    const tiles = [...block.querySelectorAll('.nm-rep-kpi')]
    const kpis = assembly.assemblies[0].kpis
    expect(tiles.map((t) => t.querySelector('.nm-rep-kpi-label')?.textContent)).toEqual(kpis.map((k) => k.label))
    expect(tiles.map((t) => t.querySelector('.nm-rep-kpi-value')?.textContent)).toEqual(kpis.map((k) => k.text))
    expect(kpis.map((k) => k.label)).toEqual(['Contigs', 'Total bp', 'Largest bp', 'N50', 'Circular', 'Median depth'])
    const table = within(block).getByRole('table')
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Contig', 'Length', 'Depth', 'Circular'])
    const rows = within(table).getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell').map((c) => c.textContent))
    expect(rows).toEqual([['contig_1', '38,949', '41.0x', 'yes'], ['contig_2', '2,051', '6.0x', 'no']])
    // At 24x there is no depth caveat and no override note.
    expect(block.querySelector('[data-depth-note]')).toBeNull()
    expect(block.querySelector('[data-override-note]')).toBeNull()
    expect(within(card()).getByText(assembly.declined_title)).toBeInTheDocument()
  })

  it('failed tasks beside a produced assembly are named after it, as a caution', () => {
    const assembly = assemblyOf('assembly_failed_beside')
    expect(assembly.state).toBe('produced')
    renderWithProviders(<AssemblyPanel assembly={assembly} />)
    const block = screen.getByRole('article', { name: assembly.assemblies[0].target })
    const failed = card().querySelector('[data-failed-note]') as HTMLElement
    expect(failed).not.toBeNull()
    expect(within(failed).getByText(assembly.failed_title)).toBeInTheDocument()
    expect(within(failed).getByText(assembly.failed_message)).toBeInTheDocument()
    expect(assembly.failed_message).toContain('barcode03')
    expect(failed.getAttribute('data-tone')).toBe('caution')
    expect(block.compareDocumentPosition(failed) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // The produced assembly keeps its own figures; the failure does not replace them.
    expect(block.querySelectorAll('.nm-rep-kpi')).toHaveLength(6)
  })

  it('fragments are said to be fragments: the depth caveat and the override note are always visible', () => {
    const assembly = assemblyOf('assembly_fragments')
    renderWithProviders(<AssemblyPanel assembly={assembly} />)
    const b = assembly.assemblies[0]
    expect(b.low_depth_override).toBe(true)
    const block = screen.getByRole('article', { name: b.target })
    const depth = block.querySelector('[data-depth-note]') as HTMLElement
    const override = block.querySelector('[data-override-note]') as HTMLElement
    expect(depth).toHaveTextContent(b.depth_note)
    expect(override).toHaveTextContent(b.override_note)
    expect(override.textContent).toMatch(/fragments/)
    for (const note of [depth, override]) {
      expect(note).toBeVisible()
      expect(note.closest('details')).toBeNull()
      expect(note.getAttribute('data-tone')).toBe('caution')
    }
    // A record outside the vocabulary is stated, under its title.
    expect(within(card()).getByText(assembly.unrecognised_title)).toBeInTheDocument()
    expect(within(card()).getByText(assembly.unrecognised[0].text)).toBeInTheDocument()
  })

  it('has no accessibility violations in any state', async () => {
    for (const name of [...Object.values(STATES), 'assembly_fragments']) {
      const { container, unmount } = renderWithProviders(<AssemblyPanel assembly={assemblyOf(name)} />)
      expect(await axeViolations(container), name).toEqual([])
      unmount()
    }
  })
})
