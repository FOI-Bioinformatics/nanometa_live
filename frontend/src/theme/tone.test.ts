import { describe, expect, it } from 'vitest'

import { tokens } from './tokens'
import { headerColor, toneStyle, type Tone } from './tone'

const TONES: Tone[] = ['danger', 'caution', 'ok', 'info', 'neutral']

function luminance(hex: string): number {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16) / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(0) + 0.7152 * channel(1) + 0.0722 * channel(2)
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

describe('tone', () => {
  it('gives every tone an icon and a word', () => {
    for (const tone of TONES) {
      const style = toneStyle(tone)
      expect(style.Icon).toBeTruthy()
      expect(style.word.trim().length).toBeGreaterThan(0)
    }
    expect(new Set(TONES.map((t) => toneStyle(t).word)).size).toBe(5)
  })

  it('uses the ok colours for ok only', () => {
    const ok = toneStyle('ok').bg
    for (const tone of TONES.filter((t) => t !== 'ok')) {
      expect(toneStyle(tone).bg).not.toBe(ok)
    }
    for (const theme of ['light', 'dark'] as const) {
      const colors = tokens.color[theme].tone
      for (const tone of TONES.filter((t) => t !== 'ok')) {
        expect(colors[tone].bg).not.toBe(colors.ok.bg)
        expect(colors[tone].border).not.toBe(colors.ok.border)
      }
    }
  })

  it('meets 4.5:1 contrast for text on every tone background, light and dark', () => {
    for (const theme of ['light', 'dark'] as const) {
      const colors = tokens.color[theme].tone
      for (const tone of TONES) {
        expect(contrast(colors[tone].fg, colors[tone].bg), `${theme} ${tone}`).toBeGreaterThanOrEqual(4.5)
      }
      expect(contrast(tokens.color[theme].text, tokens.color[theme].surface)).toBeGreaterThanOrEqual(4.5)
      expect(contrast(tokens.color[theme].textMuted, tokens.color[theme].surface)).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('maps each header colour to its own value', () => {
    const colors = ['green', 'red', 'blue', 'orange', 'gray'] as const
    expect(new Set(colors.map(headerColor)).size).toBe(5)
  })
})
