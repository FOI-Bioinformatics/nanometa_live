import { describe, expect, it } from 'vitest'

import { placeSankeyLabels } from './sankeyLabels'

const SVG = 'http://www.w3.org/2000/svg'

/** A Sankey as plotly draws it: g.sankey > g.sankey-node[transform] > rect.node-rect + text.node-label. */
function sankey(nodes: { x: number; w?: number; label: string }[]): HTMLElement {
  const root = document.createElement('div')
  const svg = document.createElementNS(SVG, 'svg')
  const g = document.createElementNS(SVG, 'g')
  g.setAttribute('class', 'sankey')
  for (const n of nodes) {
    const node = document.createElementNS(SVG, 'g')
    node.setAttribute('class', 'sankey-node')
    node.setAttribute('transform', `translate(${n.x},10)`)
    const rect = document.createElementNS(SVG, 'rect')
    rect.setAttribute('class', 'node-rect')
    if (n.w !== undefined) rect.setAttribute('width', String(n.w))
    const text = document.createElementNS(SVG, 'text')
    text.setAttribute('class', 'node-label')
    text.textContent = n.label
    node.append(rect, text)
    g.append(node)
  }
  svg.append(g)
  root.append(svg)
  return root
}

const labels = (root: Element) => [...root.querySelectorAll('.node-label')].map((t) => ({
  text: t.textContent, x: t.getAttribute('x'), anchor: t.getAttribute('text-anchor'),
}))

describe('placeSankeyLabels', () => {
  it('places leftmost and rightmost labels after their nodes and the others before', () => {
    const root = sankey([
      { x: 0, w: 20, label: 'Bacteria' },
      { x: 3, w: 20, label: 'Archaea' },            // within 5 of the leftmost column
      { x: 200, w: 20, label: 'Bacillota' },
      { x: 400, w: 15, label: 'Bacillus anthracis' },
      { x: 600, w: 20, label: '' },                 // no label: neither placed nor counted
    ])
    placeSankeyLabels(root)
    expect(labels(root)).toEqual([
      { text: 'Bacteria', x: '24', anchor: 'start' },
      { text: 'Archaea', x: '24', anchor: 'start' },
      { text: 'Bacillota', x: '-4', anchor: 'end' },
      { text: 'Bacillus anthracis', x: '19', anchor: 'start' },
      { text: '', x: null, anchor: null },
    ])
  })

  it('takes a node width of 18 when the rectangle gives none', () => {
    const root = sankey([{ x: 0, label: 'A' }, { x: 100, label: 'B' }, { x: 300, label: 'C' }])
    placeSankeyLabels(root)
    expect(labels(root).map((l) => l.x)).toEqual(['22', '-4', '22'])
  })

  it('does nothing without a Sankey', () => {
    const root = document.createElement('div')
    expect(() => placeSankeyLabels(root)).not.toThrow()
  })
})
