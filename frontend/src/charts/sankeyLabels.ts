// The Sankey label rule of the Dash interface, ported from
// repositionSankeyLabels in nanometa_live/app/assets/custom.js. plotly.js has
// no per-node label alignment (plotly.js#7445), so after it draws, the labels
// of the leftmost column are placed to the right of their nodes and the
// labels of every other column to the left. The rightmost column's stood to
// the right too until 2026-12-24, outside the drawing, which cut the species
// names ("F. tula"), the watched ones among them. plotly also moves each
// label by a translate of its own (past the node, to the right of most
// columns), which adds to `x`; `x` takes it out, or a label placed to the left
// covered its node. Keep the two in step: the browser test in
// tests/e2e/test_v2_taxonomy.py checks the rule.

/** How far plotly's own transform moves a label sideways. */
function shiftOf(label: Element): number {
  return parseFloat(/translate\(\s*([^,\s)]+)/.exec(label.getAttribute('transform') ?? '')?.[1] ?? '') || 0
}

/** Place the labels of the Sankey drawn inside `root`; a root without one is left alone. */
export function placeSankeyLabels(root: Element): void {
  const sankey = root.querySelector('.sankey')
  if (!sankey) return
  const nodeEls = sankey.querySelectorAll('.sankey-node')
  if (!nodeEls.length) return

  let minX = Infinity
  const nodes: { x: number; w: number; label: Element | null; hasLabel: boolean }[] = []
  nodeEls.forEach((n) => {
    const t = n.getAttribute('transform') || ''
    const parts = t.replace('translate(', '').replace(')', '').split(',')
    const x = parseFloat(parts[0]) || 0
    const rect = n.querySelector('.node-rect')
    const label = n.querySelector('.node-label')
    const w = rect ? (parseFloat(rect.getAttribute('width') ?? '') || 18) : 18
    // Only nodes with a visible label decide the leftmost column.
    const hasLabel = Boolean(label && label.textContent)
    nodes.push({ x, w, label, hasLabel })
    if (hasLabel && x < minX) minX = x
  })

  const leftThreshold = minX + 5
  for (const nd of nodes) {
    if (!nd.label || !nd.label.textContent) continue
    // Leftmost column: the label to the right of the node; every other
    // column: to its left. Either way 4 px from the node.
    const right = nd.x <= leftThreshold
    nd.label.setAttribute('x', String((right ? nd.w + 4 : -4) - shiftOf(nd.label)))
    nd.label.setAttribute('text-anchor', right ? 'start' : 'end')
  }
}
