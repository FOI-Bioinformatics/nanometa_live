import { describe, expect, it } from 'vitest'

import { theme } from './theme'
import { tokens } from './tokens'

describe('theme', () => {
  it('uses only the three token text sizes, headings included', () => {
    const allowed = new Set(Object.values(tokens.fontSize).map((n) => `${n}px`))
    const sizes = [
      ...Object.values(theme.fontSizes ?? {}),
      ...Object.values(theme.headings?.sizes ?? {}).map((h) => h?.fontSize),
    ]
    expect(sizes.length).toBeGreaterThanOrEqual(11)
    for (const size of sizes) expect(allowed.has(String(size)), String(size)).toBe(true)
  })

  it('names the bundled face first, then a system stack', () => {
    expect(String(theme.fontFamily).startsWith("'Inter Variable'")).toBe(true)
    expect(String(theme.fontFamily)).toContain('system-ui')
  })
})
