// The Sankey label rule of the Dash interface, ported from
// repositionSankeyLabels in nanometa_live/app/assets/custom.js. plotly.js has
// no per-node label alignment (plotly.js#7445), so after it draws, the labels
// of the leftmost and rightmost columns are placed to the right of their
// nodes and the labels of every other column to the left. Keep the two in
// step: the browser test in tests/e2e/test_v2_taxonomy.py checks the rule.

/** Place the labels of the Sankey drawn inside `root`; a root without one is left alone. */
export function placeSankeyLabels(root: Element): void {
  const sankey = root.querySelector('.sankey')
  if (!sankey) return
  const nodeEls = sankey.querySelectorAll('.sankey-node')
  if (!nodeEls.length) return

  let minX = Infinity
  let maxX = -Infinity
  const nodes: { x: number; w: number; label: Element | null; hasLabel: boolean }[] = []
  nodeEls.forEach((n) => {
    const t = n.getAttribute('transform') || ''
    const parts = t.replace('translate(', '').replace(')', '').split(',')
    const x = parseFloat(parts[0]) || 0
    const rect = n.querySelector('.node-rect')
    const label = n.querySelector('.node-label')
    const w = rect ? (parseFloat(rect.getAttribute('width') ?? '') || 18) : 18
    // Only nodes with a visible label decide the outer columns.
    const hasLabel = Boolean(label && label.textContent)
    nodes.push({ x, w, label, hasLabel })
    if (hasLabel) {
      if (x < minX) minX = x
      if (x > maxX) maxX = x
    }
  })

  const leftThreshold = minX + 5
  const rightThreshold = maxX - 5
  for (const nd of nodes) {
    if (!nd.label || !nd.label.textContent) continue
    if (nd.x <= leftThreshold || nd.x >= rightThreshold) {
      // Leftmost and rightmost columns: the label to the right of the node.
      nd.label.setAttribute('x', String(nd.w + 4))
      nd.label.setAttribute('text-anchor', 'start')
    } else {
      // Middle columns: the label to the left of the node.
      nd.label.setAttribute('x', '-4')
      nd.label.setAttribute('text-anchor', 'end')
    }
  }
}
