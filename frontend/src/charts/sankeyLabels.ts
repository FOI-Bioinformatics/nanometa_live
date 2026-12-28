// The Sankey label rule of the Dash interface, ported from
// repositionSankeyLabels in nanometa_live/app/assets/custom.js. plotly.js has
// no per-node label alignment (plotly.js#7445), so after it draws, the labels
// of the leftmost column are placed to the right of their nodes and the
// labels of every other column to the left. The rightmost column's stood to
// the right too until 2026-12-24, outside the drawing, which cut the species
// names ("F. tula"), the watched ones among them. Keep the two in
// step: the browser test in tests/e2e/test_v2_taxonomy.py checks the rule.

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
    if (nd.x <= leftThreshold) {
      // Leftmost column: the label to the right of the node.
      nd.label.setAttribute('x', String(nd.w + 4))
      nd.label.setAttribute('text-anchor', 'start')
    } else {
      // Every other column: the label to the left of the node.
      nd.label.setAttribute('x', '-4')
      nd.label.setAttribute('text-anchor', 'end')
    }
  }
}
