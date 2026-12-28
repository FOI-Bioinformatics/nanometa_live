import { MantineProvider } from '@mantine/core'
import { render } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { cssVariablesResolver, theme } from '../theme/theme'
import { tokens } from '../theme/tokens'
import { BarChart } from './BarChart'
import { LineChart } from './LineChart'
import { figureForExport, NO_CANVAS, prepareSvgForExport, svgToPng } from './savePng'

const { light, dark } = tokens.color

/** A colour as the DOM writes it back once set (jsdom normalises to rgb()). */
function normalised(colour: string): string {
  const probe = document.createElement('div')
  probe.style.color = colour
  return probe.style.color
}

const pts = [
  { key: 'a', label: 'barcode01', x: 1, xText: '10:00', y: 5 },
  { key: 'b', label: 'barcode02', x: 2, xText: '10:05', y: 9 },
]
const bars = [
  { key: 'a', label: 'barcode01', value: 1200 },
  { key: 'b', label: 'barcode02', value: null },
  { key: 'c', label: 'barcode03', value: 300 },
]

/** Charts drawn under the dark scheme, as a page in dark mode draws them. */
function renderDark() {
  return render(
    <MantineProvider theme={theme} cssVariablesResolver={cssVariablesResolver} forceColorScheme="dark">
      <div data-chart="line"><LineChart title="Line" points={pts} yLabel="Sequences" /></div>
      <div data-chart="bar"><BarChart title="Bars" bars={bars} yLabel="Sequences" /></div>
    </MantineProvider>,
  )
}

const svgOf = (container: HTMLElement, chart: string) =>
  container.querySelector(`[data-chart="${chart}"] svg`) as SVGSVGElement

describe('prepareSvgForExport', () => {
  afterEach(() => vi.restoreAllMocks())

  it('svgToPng draws on white with light-scheme colours even when the page is dark', () => {
    const { container } = renderDark()
    const line = svgOf(container, 'line')
    // The page is dark: the chart's own line is drawn in the dark token.
    expect(getComputedStyle(document.documentElement).getPropertyValue('--nm-tone-info-border').trim()).toBe(dark.tone.info.border)

    const out = prepareSvgForExport(line)
    // A copy: the drawn chart is left as it is, and no helper element stays in the page.
    expect(out).not.toBe(line)
    expect(line.querySelector('[data-export-background]')).toBeNull()
    expect(document.querySelector('[data-export-light]')).toBeNull()
    // A white rectangle under everything else.
    const bg = out.firstElementChild as SVGElement
    expect(bg.tagName.toLowerCase()).toBe('rect')
    expect(bg.style.fill).toBe(normalised('#FFFFFF'))
    // The line and the axes carry the light scheme's colours inline.
    expect((out.querySelector('polyline') as SVGElement).style.stroke).toBe(normalised(light.tone.info.border))
    expect((out.querySelector('.nm-chart-axis') as SVGElement).style.stroke).toBe(normalised(light.border))
    // No colour is left as a reference to a variable the image cannot resolve.
    expect(new XMLSerializer().serializeToString(out)).not.toContain('var(')
    // The tooltips are not drawn and are not carried into the file.
    expect(out.querySelector('title')).toBeNull()
    // The size the file is drawn at: the chart's own coordinate box.
    expect(out.getAttribute('width')).toBe('600')
    expect(out.getAttribute('height')).toBe('180')

    const barOut = prepareSvgForExport(svgOf(container, 'bar'))
    const filled = [...barOut.querySelectorAll('rect[data-bar]')] as SVGElement[]
    expect(filled).toHaveLength(2)
    for (const r of filled) expect(r.style.fill).toBe(normalised(light.tone.info.border))
    // The page's dark background is nowhere in the copy.
    expect(new XMLSerializer().serializeToString(barOut)).not.toContain(normalised(dark.tone.info.border))
  })

  it('a figure is composed with its title, its axis text and the plot', () => {
    const { container } = renderDark()
    const figure = container.querySelector('[data-chart="line"] figure') as HTMLElement
    const svg = figureForExport({ title: 'Cumulative Processed Sequences', figure, caption: 'One point per sample.' })
    const text = [...svg.querySelectorAll('text')].map((t) => t.textContent)
    expect(text[0]).toBe('Cumulative Processed Sequences')
    expect(text).toContain('Sequences')
    expect(text).toContain('10:00')
    expect(text).toContain('10:05')
    expect(text).toContain('One point per sample.')
    expect(svg.querySelector('svg polyline')).not.toBeNull()
    // The bar chart's sample labels are carried too.
    const barFigure = container.querySelector('[data-chart="bar"] figure') as HTMLElement
    const barText = [...figureForExport({ title: 'Bars', figure: barFigure }).querySelectorAll('text')].map((t) => t.textContent)
    expect(barText).toEqual(expect.arrayContaining(['barcode01', 'barcode02', 'barcode03']))
    // Composed text is coloured through the theme, so it is light on white once prepared.
    const prepared = prepareSvgForExport(svg)
    expect((prepared.querySelector('text') as SVGElement).style.fill).toBe(normalised(light.text))
  })

  it('a chart not measured is composed from its own text and draws no plot', () => {
    const note = 'Base pairs were not measured: the results hold Kraken2 reports only.'
    const svg = figureForExport({ title: 'Processed Base Pairs per Sample', figure: null, note })
    expect(svg.querySelector('svg')).toBeNull()
    expect(svg.querySelectorAll('rect, polyline, line')).toHaveLength(0)
    const text = [...svg.querySelectorAll('text')].map((t) => t.textContent).join(' ')
    expect(text).toContain('Processed Base Pairs per Sample')
    expect(text.replace(/\s+/g, ' ')).toContain(note)
  })

  it('svgToPng rejects with a stated error when no 2D context is available', async () => {
    const { container } = renderDark()
    vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
    await expect(svgToPng(svgOf(container, 'line'), { scale: 2, background: '#FFFFFF' })).rejects.toThrow(NO_CANVAS)
  })
})
