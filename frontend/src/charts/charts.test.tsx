import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import css from './charts.css?raw'
import { BarChart } from './BarChart'
import { LineChart } from './LineChart'
import { Sparkline } from './Sparkline'

const pts = (ys: (number | null)[]) => ys.map((y, i) => ({ x: i + 1, xText: `B${i + 1}`, y }))

describe('charts', () => {
  it('draws one bar per value and a gap for null', () => {
    const bars = [
      { key: 'a', label: 'barcode01', value: 1200 },
      { key: 'b', label: 'barcode02', value: null },
      { key: 'c', label: 'barcode03', value: 0 },
    ]
    const { container } = render(<BarChart title="Reads" bars={bars} yLabel="Reads" />)
    // A bar for each value (the zero is a real bar of no height); none for null.
    expect(container.querySelectorAll('rect[data-bar]').length).toBe(2)
    expect(container.querySelector('rect[data-bar="b"]')).toBeNull()
    // The absent bar keeps its label in the table; a transparent slot carries its title.
    expect(container.querySelector('rect[data-gap="b"] title')?.textContent).toBe('barcode02: --')
    expect(within(screen.getByRole('table')).getByText('barcode02')).toBeInTheDocument()
    expect(screen.getByRole('table').querySelectorAll('th[scope="col"]')[0].textContent).toBe('Sample')
    expect(container.querySelector('rect[data-bar="a"] title')?.textContent).toContain('1,200')
    // A line chart leaves a gap: two runs, no point at zero.
    const line = render(<LineChart title="T" points={pts([5, 6, null, 7, 8])} yLabel="Y" />)
    expect(line.container.querySelectorAll('polyline').length).toBe(2)
  })

  it('a lone point between gaps is drawn', () => {
    const { container } = render(<LineChart title="T" points={pts([5, 6, null, 9, null, 4, 3])} yLabel="Y" />)
    expect(container.querySelectorAll('[data-lone-point]').length).toBe(1)
    expect(container.querySelectorAll('polyline').length).toBe(2)
  })

  it('the numbers are in an accessible table', () => {
    render(<LineChart title="Quality" points={pts([1500, null, 3])} yLabel="Mean quality" xLabel="Batch" caption="Batches 1 to 3" />)
    const table = screen.getByRole('table')
    expect(table).toHaveAccessibleName('Quality')
    expect(within(table).getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['Batch', 'Mean quality'])
    const cells = within(table).getAllByRole('cell').map((c) => c.textContent)
    expect(cells).toEqual(['1,500', '--', '3'])
    expect(screen.getByText('Batches 1 to 3')).toBeInTheDocument()
    const svg = document.querySelector('svg') as SVGElement
    expect(svg.getAttribute('aria-hidden')).toBe('true')
  })

  it('labels 96 bars without overlap by thinning the axis labels, all in the table', () => {
    const bars = Array.from({ length: 96 }, (_, i) => ({ key: `k${i}`, label: `barcode${i + 1}`, value: i }))
    const { container } = render(<BarChart title="Reads" bars={bars} yLabel="Reads" />)
    const shown = container.querySelectorAll('[data-axis-label]')
    expect(shown.length).toBeGreaterThan(0)
    expect(shown.length).toBeLessThanOrEqual(12)
    expect(within(screen.getByRole('table')).getAllByRole('row').length).toBe(97)
  })

  it('uses no red or green', () => {
    const { container } = render(
      <div>
        <LineChart title="T" points={pts([1, 2, 3])} yLabel="Y" filled />
        <BarChart title="B" bars={[{ key: 'a', label: 'a', value: 3 }]} yLabel="Y" />
        <Sparkline values={[1, 2, 3]} refs={[{ y: 2, label: 'Q10' }]} max={10} />
      </div>,
    )
    const html = container.innerHTML.toLowerCase()
    expect(html).not.toMatch(/red|green|#[0-9a-f]{3,6}|rgb\(/)
    expect(html).not.toMatch(/tone-(danger|error|ok|success|alert)/)
    // jsdom applies no CSS, so the stylesheet is read as text.
    const allowed = ['--nm-border', '--nm-text-muted', '--nm-tone-info-border']
    const tokens = [...css.matchAll(/var\((--[a-z0-9-]+)\)/g)].map((m) => m[1])
    expect(tokens.length).toBeGreaterThan(0)
    expect(tokens.filter((tk) => !allowed.includes(tk))).toEqual([])
    const noComments = css.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(noComments).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/)
    expect(noComments).not.toMatch(/:\s*(red|green|lime|crimson|maroon|tomato|firebrick|darkred|darkgreen|olive|teal)\b/i)
  })

  it('the sparkline draws its reference lines with their labels', () => {
    const { container } = render(
      <Sparkline values={[3, 8, 12]} refs={[{ y: 10, label: 'Q10' }, { y: 20, label: 'Q20' }]} max={25} />,
    )
    expect(container.querySelectorAll('line[data-ref]').length).toBe(2)
    expect(screen.getByText('Q10')).toBeInTheDocument()
    expect(screen.getByText('Q20')).toBeInTheDocument()
    expect(container.querySelectorAll('polyline').length).toBe(1)
  })

  it('empty and all-null input render without NaN and keep the table labels', () => {
    const cases = [
      <LineChart key="l0" title="L0" points={[]} yLabel="Y" filled />,
      <LineChart key="l1" title="L1" points={pts([null, null])} yLabel="Y" filled />,
      <BarChart key="b0" title="B0" bars={[]} yLabel="Y" />,
      <BarChart key="b1" title="B1" bars={[{ key: 'a', label: 'alpha', value: null }, { key: 'b', label: 'beta', value: null }]} yLabel="Y" />,
      <Sparkline key="s0" values={[]} refs={[{ y: 1, label: 'Q' }]} max={0} />,
    ]
    for (const c of cases) {
      const { container, unmount } = render(c)
      expect(container.innerHTML).not.toContain('NaN')
      expect(container.innerHTML).not.toContain('Infinity')
      unmount()
    }
    const all = render(<LineChart title="L1" points={pts([null, null])} yLabel="Y" />)
    expect(within(all.container.querySelector('table') as HTMLElement).getAllByRole('rowheader').map((h) => h.textContent)).toEqual(['B1', 'B2'])
    all.unmount()
    const bars = render(<BarChart title="B1" bars={[{ key: 'a', label: 'alpha', value: null }]} yLabel="Y" />)
    expect(within(bars.container.querySelector('table') as HTMLElement).getByRole('rowheader').textContent).toBe('alpha')
  })
})
