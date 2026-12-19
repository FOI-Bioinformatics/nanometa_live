import { render, screen, within } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import css from './charts.css?raw'
import { BarChart } from './BarChart'
import { LineChart } from './LineChart'
import { Sparkline } from './Sparkline'

const pts = (ys: (number | null)[]) => ys.map((y, i) => ({ key: `k${i}`, x: i + 1, xText: `B${i + 1}`, y }))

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

  it('points that share a time are keyed and labelled by their sample', () => {
    // Two samples whose files share a time (final review of plan 3c, item 2):
    // keyed by the time, the runs and the hidden table's rows had duplicate
    // keys, and on an update the table could show another sample's row.
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const at = (key: string, label: string, y: number | null) => ({ key, label, x: 100, xText: '10:00:00', y })
    const first = [at('barcode01', 'BC01', 5), at('barcode02', 'BC02', 7), at('barcode03', 'BC03', null), at('barcode04', 'BC04', 9)]
    const { rerender } = render(<LineChart title="T" points={first} yLabel="Y" />)
    const heads = () => within(screen.getByRole('table')).getAllByRole('rowheader').map((h) => h.textContent)
    expect(heads()).toEqual(['BC01, 10:00:00', 'BC02, 10:00:00', 'BC03, 10:00:00', 'BC04, 10:00:00'])
    rerender(<LineChart title="T" points={[at('barcode02', 'BC02', 7), at('barcode01', 'BC01', 6)]} yLabel="Y" />)
    expect(heads()).toEqual(['BC02, 10:00:00', 'BC01, 10:00:00'])
    expect(within(screen.getByRole('table')).getAllByRole('cell').map((c) => c.textContent)).toEqual(['7', '6'])
    const duplicate = spy.mock.calls.filter((c) => String(c[0]).includes('same key'))
    spy.mockRestore()
    expect(duplicate).toEqual([])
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
        <BarChart title="B2" bars={[{ key: 'a', label: 'a', value: 3, tone: 'caution' }]} yLabel="Y"
          ranges={[{ low: 1, high: 4 }]} reference={{ value: 2, label: 'ref' }} />
        <Sparkline values={[1, 2, 3]} refs={[{ y: 2, label: 'Q10' }]} max={10} />
      </div>,
    )
    const html = container.innerHTML.toLowerCase()
    expect(html).not.toMatch(/red|green|#[0-9a-f]{3,6}|rgb\(/)
    expect(html).not.toMatch(/tone-(danger|error|ok|success|alert)/)
    // jsdom applies no CSS, so the stylesheet is read as text.
    const allowed = ['--nm-border', '--nm-text-muted', '--nm-tone-info-border', '--nm-tone-caution-border']
    const tokens = [...css.matchAll(/var\((--[a-z0-9-]+)\)/g)].map((m) => m[1])
    expect(tokens.length).toBeGreaterThan(0)
    expect(tokens.filter((tk) => !allowed.includes(tk))).toEqual([])
    const noComments = css.replace(/\/\*[\s\S]*?\*\//g, '')
    expect(noComments).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/)
    expect(noComments).not.toMatch(/:\s*(red|green|lime|crimson|maroon|tomato|firebrick|darkred|darkgreen|olive|teal)\b/i)
  })

  it('draws a range for each bar that has one and none for null', () => {
    const bars = [
      { key: 'a', label: 'A', value: 90 },
      { key: 'b', label: 'B', value: 80 },
      { key: 'c', label: 'C', value: null },
    ]
    const { container } = render(
      <BarChart title="Q" bars={bars} yLabel="Identity" ranges={[{ low: 85, high: 95 }, null, null]} />,
    )
    expect(container.querySelectorAll('line[data-range]').length).toBe(1)
    expect(container.querySelector('line[data-range="a"]')).not.toBeNull()
    expect(container.querySelector('line[data-range="b"]')).toBeNull()
    expect(container.querySelector('rect[data-bar="a"] title')?.textContent).toContain('85')
    expect(container.querySelector('rect[data-bar="b"] title')?.textContent).not.toContain('range')
  })

  it('draws the reference line with its label', () => {
    const { container } = render(
      <BarChart title="Q" bars={[{ key: 'a', label: 'A', value: 90 }]} yLabel="Y" reference={{ value: 95, label: 'Cut-off 95' }} />,
    )
    expect(container.querySelectorAll('line[data-reference]').length).toBe(1)
    expect(container.querySelector('line[data-reference] title')?.textContent).toContain('Cut-off 95')
    expect(screen.getAllByText(/Cut-off 95/).length).toBeGreaterThan(0)
  })

  it('a caution bar is amber and states its value', () => {
    const { container } = render(
      <BarChart title="Q" bars={[
        { key: 'a', label: 'A', value: 1200, tone: 'caution' },
        { key: 'b', label: 'B', value: 10 },
      ]} yLabel="Y" />,
    )
    const a = container.querySelector('rect[data-bar="a"]')!
    expect(a.getAttribute('data-tone')).toBe('caution')
    expect(container.querySelector('rect[data-bar="b"]')!.getAttribute('data-tone')).toBe('neutral')
    expect(a.querySelector('title')?.textContent).toContain('1,200')
    expect(css).toMatch(/\[data-tone="caution"\][^}]*--nm-tone-caution-border/)
  })

  it('the ranges are in the accessible table', () => {
    render(
      <BarChart title="Q" bars={[{ key: 'a', label: 'A', value: 90 }, { key: 'b', label: 'B', value: 80 }]}
        yLabel="Identity" ranges={[{ low: 85, high: 95 }, null]} reference={{ value: 95, label: 'Cut-off' }} />,
    )
    const t = within(screen.getByRole('table'))
    expect(t.getByText('85-95')).toBeInTheDocument()
    expect(t.getByRole('columnheader', { name: 'Range' })).toBeInTheDocument()
    expect(t.getByText(/Cut-off: 95/)).toBeInTheDocument()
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

  describe('coverage plots', () => {
    const dense = (n: number) => Array.from({ length: n }, (_, i) => ({ key: `d${i}`, x: i, xText: `${i}`, y: (i % 7) + 1 }))

    it('fills the area under the line', () => {
      const { container } = render(<LineChart title="T" points={pts([1, 3, 2])} yLabel="Y" filled />)
      expect(container.querySelectorAll('polygon.nm-chart-area')).toHaveLength(1)
      expect(container.querySelectorAll('polyline.nm-chart-line')).toHaveLength(1)
      const plain = render(<LineChart title="T" points={pts([1, 3, 2])} yLabel="Y" />)
      expect(plain.container.querySelector('.nm-chart-area')).toBeNull()
    })

    it('draws each marked range as a caution band and lists it in the table', () => {
      const { container } = render(
        <LineChart title="T" points={dense(100)} yLabel="Y"
          marked={[{ from: 10, to: 20, text: 'sentinel below' }, { from: 200, to: 300, text: 'outside' }]} />,
      )
      const bands = container.querySelectorAll('rect[data-marked]')
      expect(bands).toHaveLength(1)
      expect(bands[0].getAttribute('class')).toContain('nm-chart-marked')
      expect(css).toMatch(/\.nm-chart-marked[^}]*--nm-tone-caution-border/)
      const table = within(container.querySelector('table') as HTMLElement)
      expect(table.getByText('sentinel below')).toBeTruthy()
      expect(table.getByText(/10.*20/)).toBeTruthy()
    })

    it('an x-range limits the drawn domain', () => {
      const { container } = render(<LineChart title="T" points={dense(100)} yLabel="Y" xRange={[40, 59]} />)
      const line = container.querySelector('polyline.nm-chart-line') as SVGElement
      expect(line.getAttribute('points')!.trim().split(' ')).toHaveLength(20)
      const rows = container.querySelectorAll('tbody tr')
      expect(rows).toHaveLength(20)
      expect(container.querySelector('.nm-chart-ticks')!.textContent).toContain('40')
    })

    it('draws horizontal and vertical reference lines with their labels', () => {
      const { container } = render(
        <LineChart title="T" points={dense(50)} yLabel="Y"
          references={[{ axis: 'y', value: 4, label: 'threshold ten' }, { axis: 'x', value: 25, label: 'marker x' }]} />,
      )
      const lines = container.querySelectorAll('line.nm-chart-ref')
      expect(lines).toHaveLength(2)
      const h = [...lines].find((l) => l.getAttribute('data-reference') === 'y')!
      const v = [...lines].find((l) => l.getAttribute('data-reference') === 'x')!
      expect(h.getAttribute('y1')).toBe(h.getAttribute('y2'))
      expect(v.getAttribute('x1')).toBe(v.getAttribute('x2'))
      expect(screen.getAllByText('threshold ten').length).toBeGreaterThan(0)
      expect(screen.getAllByText('marker x').length).toBeGreaterThan(0)
    })

    it('per-point texts replace the formatted value in the table', () => {
      const { container } = render(
        <LineChart title="T" points={[{ key: 'a', x: 1, xText: 'one', y: 5, text: 'five sentinel' }]} yLabel="Y" />,
      )
      expect(within(container.querySelector('table') as HTMLElement).getByText('five sentinel')).toBeTruthy()
    })

    it('a vertical marker on a bar chart', () => {
      const bars = [0, 1, 2, 3].map((i) => ({ key: `b${i}`, label: `${i}`, value: i + 1 }))
      const { container } = render(
        <BarChart title="B" bars={bars} yLabel="Y" xDomain={[0, 4]} marker={{ value: 1, label: 'mean sentinel' }} />,
      )
      const m = container.querySelector('line[data-marker]') as SVGElement
      expect(m).not.toBeNull()
      expect(m.getAttribute('x1')).toBe(m.getAttribute('x2'))
      expect(Number(m.getAttribute('x1'))).toBeCloseTo(4 + 592 / 4, 0)
      expect(screen.getAllByText('mean sentinel').length).toBeGreaterThan(0)
      expect(within(container.querySelector('table') as HTMLElement).getByText(/mean sentinel/)).toBeTruthy()
    })

    it('uses no red or green', () => {
      const { container } = render(
        <div>
          <LineChart title="T" points={dense(20)} yLabel="Y" filled marked={[{ from: 2, to: 5, text: 'x' }]}
            references={[{ axis: 'y', value: 3, label: 'a' }, { axis: 'x', value: 4, label: 'b' }]} />
          <BarChart title="B" bars={[{ key: 'a', label: 'a', value: 3 }]} yLabel="Y" marker={{ value: 0.5, label: 'm' }} />
        </div>,
      )
      expect(container.innerHTML.toLowerCase()).not.toMatch(/red|green|#[0-9a-f]{3,6}|rgb\(/)
      // Colour lives in the stylesheet (jsdom applies none): every rule uses the allowed tokens only.
      const noComments = css.replace(/\/\*[\s\S]*?\*\//g, '')
      const allowed = ['--nm-border', '--nm-text-muted', '--nm-tone-info-border', '--nm-tone-caution-border']
      const tokens = [...noComments.matchAll(/var\((--[a-z0-9-]+)\)/g)].map((m) => m[1])
      expect(tokens.filter((tk) => !allowed.includes(tk))).toEqual([])
      expect(noComments).not.toMatch(/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/)
      expect(noComments).not.toMatch(/:\s*(?!none|transparent|inherit|currentcolor)(red|green|lime|crimson|maroon|tomato|firebrick|darkred|darkgreen|olive|teal|orange|yellow|blue)\b/i)
      for (const sel of ['.nm-chart-marked', '.nm-chart-area', '.nm-chart-ref']) {
        const rule = noComments.match(new RegExp(`\\${sel}\\s*\\{([^}]*)\\}`))
        expect(rule, sel).not.toBeNull()
        expect(rule![1]).not.toMatch(/#|rgb|hsl|\bred\b|\bgreen\b/i)
      }
    })

    it('a line whose points are not listed keeps only its notes in the table', () => {
      const { container } = render(
        <LineChart title="T" points={dense(5000)} yLabel="Y" filled listed={false}
          marked={[{ from: 10, to: 20, text: 'band sentinel' }]} references={[{ axis: 'y', value: 4, label: 'ref sentinel' }]} />,
      )
      expect(container.querySelectorAll('polyline')).toHaveLength(1)
      const table = container.querySelector('table') as HTMLElement
      expect(table.querySelectorAll('tbody tr')).toHaveLength(0)
      expect(within(table).getByText('band sentinel')).toBeTruthy()
      expect(within(table).getByText('ref sentinel')).toBeTruthy()
      expect(container.querySelectorAll('*').length).toBeLessThan(40)
    })

    it('draws 5,000 points as one path', () => {
      const { container } = render(<LineChart title="T" points={dense(5000)} yLabel="Y" filled />)
      expect(container.querySelectorAll('polyline')).toHaveLength(1)
      expect(container.querySelectorAll('polygon')).toHaveLength(1)
      expect(container.querySelectorAll('svg *').length).toBeLessThan(12)
    })
  })
})
