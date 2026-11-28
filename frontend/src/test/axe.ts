import axe from 'axe-core'

/**
 * Violations axe finds in `root`, as readable lines; empty when none. Colour
 * contrast is not measured (jsdom computes no layout or colour) and the
 * landmark rule is skipped because a component is rendered without its page.
 */
export async function axeViolations(root: Element): Promise<string[]> {
  const result = await axe.run(root, {
    rules: { 'color-contrast': { enabled: false }, region: { enabled: false } },
  })
  return result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(' | ')}`)
}
