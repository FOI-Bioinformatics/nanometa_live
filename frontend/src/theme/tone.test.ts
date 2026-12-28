import { describe, expect, it } from 'vitest'

import { tokens } from './tokens'
import {
  alertTierStyle, assemblyStateStyle, configLevelStyle, headerColor, JOB_STYLES, perfAlertStyle, readinessStyle, runColor, runLevelStyle,
  readSupportStyle, toneStyle, validationStyle, type Tone,
} from './tone'

const TONES: Tone[] = ['danger', 'caution', 'ok', 'info', 'neutral']

function luminance(hex: string): number {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16) / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  }
  return 0.2126 * channel(0) + 0.7152 * channel(1) + 0.0722 * channel(2)
}

function hsl(hex: string): { h: number; s: number } {
  const [r, g, b] = [0, 1, 2].map((i) => parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16) / 255)
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const d = max - min
  const l = (max + min) / 2
  const s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1))
  let h = 0
  if (d !== 0) {
    if (max === r) h = ((g - b) / d) % 6
    else if (max === g) h = (b - r) / d + 2
    else h = (r - g) / d + 4
  }
  return { h: (h * 60 + 360) % 360, s }
}
const hueOf = (hex: string) => hsl(hex).h
const saturation = (hex: string) => hsl(hex).s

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

  it('keeps red for danger and green for ok: each tone sits in its own hue family', () => {
    const families: Record<string, (h: number) => boolean> = {
      danger: (h) => h >= 345 || h <= 15,
      caution: (h) => h >= 25 && h <= 50,
      ok: (h) => h >= 100 && h <= 160,
      info: (h) => h >= 200 && h <= 230,
    }
    for (const theme of ['light', 'dark'] as const) {
      const colors = tokens.color[theme].tone
      for (const [tone, inFamily] of Object.entries(families)) {
        for (const part of ['bg', 'border', 'fg'] as const) {
          const hue = hueOf(colors[tone as Tone][part])
          expect(inFamily(hue), `${theme} ${tone}.${part} hue ${hue.toFixed(0)}`).toBe(true)
        }
      }
      // Neither red nor green appears in any other tone.
      for (const tone of ['caution', 'info', 'neutral'] as const) {
        for (const part of ['bg', 'border', 'fg'] as const) {
          const hue = hueOf(colors[tone][part])
          const sat = saturation(colors[tone][part])
          if (sat > 0.15) {
            expect(families.danger(hue) || families.ok(hue), `${theme} ${tone}.${part}`).toBe(false)
          }
        }
      }
    }
    const ok = toneStyle('ok').bg
    for (const tone of TONES.filter((t) => t !== 'ok')) expect(toneStyle(tone).bg).not.toBe(ok)
  })

  it('meets the contrast rule for every pairing the tokens allow, light and dark', () => {
    for (const theme of ['light', 'dark'] as const) {
      const p = tokens.color[theme]
      for (const tone of TONES) {
        const c = p.tone[tone]
        expect(contrast(c.fg, c.bg), `${theme} ${tone} text on tone background`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(c.border, c.bg), `${theme} ${tone} border on tone background`).toBeGreaterThanOrEqual(3)
        expect(contrast(c.border, p.surface), `${theme} ${tone} border on surface`).toBeGreaterThanOrEqual(3)
      }
      for (const [name, colour] of Object.entries(p.header)) {
        expect(contrast(colour, p.surface), `${theme} header ${name} on surface`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(colour, p.background), `${theme} header ${name} on background`).toBeGreaterThanOrEqual(4.5)
      }
      for (const text of [p.text, p.textMuted]) {
        expect(contrast(text, p.surface)).toBeGreaterThanOrEqual(4.5)
        expect(contrast(text, p.background)).toBeGreaterThanOrEqual(4.5)
      }
    }
  })

  it('maps each header colour to its own value', () => {
    const colors = ['green', 'red', 'blue', 'orange', 'gray'] as const
    expect(new Set(colors.map(headerColor)).size).toBe(5)
    for (const c of colors) expect(headerColor(c)).toBe(`var(--nm-header-${c})`)
  })

  it('names the tone with its word, never the run', () => {
    expect(TONES.map((t) => toneStyle(t).word)).toEqual(['Action', 'Caution', 'Clear', 'Info', 'Inactive'])
  })

  it('colours the run-state badge without red or green, at text contrast in both themes', () => {
    const colors = ['success', 'danger', 'info', 'warning', 'secondary'] as const
    for (const c of colors) {
      const style = runColor(c)
      const tone = /--nm-tone-(\w+)-fg/.exec(style.fg)?.[1] as Tone | undefined
      expect(tone, `run colour ${c}`).toBeDefined()
      // Red is reserved for a detection and green for an earned ALL CLEAR.
      expect(['danger', 'ok']).not.toContain(tone)
      expect(style.bg).toBe(`var(--nm-tone-${tone}-bg)`)
      expect(style.border).toBe(`var(--nm-tone-${tone}-border)`)
      for (const theme of ['light', 'dark'] as const) {
        const p = tokens.color[theme]
        const t = p.tone[tone as Tone]
        expect(contrast(t.fg, t.bg), `${theme} run ${c} text`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(t.border, p.surface), `${theme} run ${c} border`).toBeGreaterThanOrEqual(3)
      }
    }
    // A run that is going looks different from one that is idle, and a stop or
    // a failure is a caution.
    expect(runColor('success')).not.toEqual(runColor('secondary'))
    expect(runColor('warning')).toEqual(runColor('danger'))
    expect(runColor('danger').fg).toBe('var(--nm-tone-caution-fg)')
  })

  it('keeps red and green out of the header dot and the run-state badge, in both themes', () => {
    const isRed = (h: number) => h >= 345 || h <= 15
    const isGreen = (h: number) => h >= 100 && h <= 160
    const reserved = (hex: string) => saturation(hex) > 0.15 && (isRed(hueOf(hex)) || isGreen(hueOf(hex)))
    const runColors = ['success', 'danger', 'info', 'warning', 'secondary'] as const
    for (const theme of ['light', 'dark'] as const) {
      const p = tokens.color[theme]
      for (const [name, colour] of Object.entries(p.header)) {
        expect(reserved(colour), `${theme} header ${name} ${colour} hue ${hueOf(colour).toFixed(0)}`).toBe(false)
        expect(contrast(colour, p.surface), `${theme} header ${name} on surface`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(colour, p.background), `${theme} header ${name} on background`).toBeGreaterThanOrEqual(4.5)
      }
      for (const c of runColors) {
        const tone = /--nm-tone-(\w+)-fg/.exec(runColor(c).fg)?.[1] as Tone
        for (const part of ['bg', 'border', 'fg'] as const) {
          const colour = p.tone[tone][part]
          expect(reserved(colour), `${theme} run ${c} ${part} ${colour}`).toBe(false)
        }
      }
    }
    // The families Python's names resolve to: a run that is going or viewed is
    // info, an error or a stop is a caution, gray is neutral.
    for (const theme of ['light', 'dark'] as const) {
      const h = tokens.color[theme].header
      for (const name of ['green', 'blue'] as const) {
        const hue = hueOf(h[name])
        expect(hue >= 200 && hue <= 230, `${theme} header ${name} hue ${hue.toFixed(0)} is info`).toBe(true)
      }
      for (const name of ['red', 'orange'] as const) {
        const hue = hueOf(h[name])
        expect(hue >= 25 && hue <= 50, `${theme} header ${name} hue ${hue.toFixed(0)} is caution`).toBe(true)
      }
      expect(saturation(h.gray), `${theme} header gray is neutral`).toBeLessThanOrEqual(0.15)
    }
  })

  it('colours the readiness badge by level without red or green, at text contrast, with an icon per level', () => {
    const isRed = (h: number) => h >= 345 || h <= 15
    const isGreen = (h: number) => h >= 100 && h <= 160
    const reserved = (hex: string) => saturation(hex) > 0.15 && (isRed(hueOf(hex)) || isGreen(hueOf(hex)))
    const expected = { ready: 'info', blocking: 'caution', warning: 'caution', unknown: 'neutral',
      unconfigured: 'neutral', checking: 'neutral' } as const
    for (const [level, tone] of Object.entries(expected)) {
      const style = readinessStyle(level as keyof typeof expected)
      expect(style.fg, level).toBe(`var(--nm-tone-${tone}-fg)`)
      expect(style.bg, level).toBe(`var(--nm-tone-${tone}-bg)`)
      expect(style.Icon, level).toBeTruthy()
      for (const theme of ['light', 'dark'] as const) {
        const p = tokens.color[theme]
        const t = p.tone[tone]
        for (const part of ['bg', 'border', 'fg'] as const) expect(reserved(t[part]), `${theme} ${level} ${part}`).toBe(false)
        expect(contrast(t.fg, t.bg), `${theme} ${level} text`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(t.border, p.surface), `${theme} ${level} border`).toBeGreaterThanOrEqual(3)
      }
    }
  })

  it('colours the validation badge without red or green, at text contrast, with an icon per status', () => {
    const isRed = (h: number) => h >= 345 || h <= 15
    const isGreen = (h: number) => h >= 100 && h <= 160
    const reserved = (hex: string) => saturation(hex) > 0.15 && (isRed(hueOf(hex)) || isGreen(hueOf(hex)))
    // A confirmed validation is information, not an earned ALL CLEAR; a result
    // that did not confirm is a caution, not an alarm.
    const expected = { confirmed: 'info', validated: 'info', partial: 'caution', uncertain: 'caution',
      low: 'caution', failed: 'caution', pending: 'neutral', something_new: 'neutral' } as const
    for (const [status, tone] of Object.entries(expected)) {
      const style = validationStyle(status)
      expect(style.fg, status).toBe(`var(--nm-tone-${tone}-fg)`)
      expect(style.bg, status).toBe(`var(--nm-tone-${tone}-bg)`)
      expect(style.border, status).toBe(`var(--nm-tone-${tone}-border)`)
      expect(style.Icon, status).toBeTruthy()
      for (const theme of ['light', 'dark'] as const) {
        const p = tokens.color[theme]
        const t = p.tone[tone]
        for (const part of ['bg', 'border', 'fg'] as const) expect(reserved(t[part]), `${theme} ${status} ${part}`).toBe(false)
        expect(contrast(t.fg, t.bg), `${theme} ${status} text`).toBeGreaterThanOrEqual(4.5)
      }
    }
    expect(validationStyle('confirmed').Icon).not.toBe(validationStyle('failed').Icon)
  })

  it('colours a critical and a high card in the danger family and a watched card in caution, with page text readable on each', () => {
    expect(alertTierStyle('critical').tone).toBe('danger')
    expect(alertTierStyle('high').tone).toBe('danger')
    expect(alertTierStyle('watched').tone).toBe('caution')
    const icons = new Set((['critical', 'high', 'watched'] as const).map((t) => alertTierStyle(t).Icon))
    expect(icons.size).toBe(3)
    for (const theme of ['light', 'dark'] as const) {
      const p = tokens.color[theme]
      // A card's body text sits on its tone background (critical) or on the surface.
      for (const tone of ['danger', 'caution'] as const) {
        expect(contrast(p.text, p.tone[tone].bg), `${theme} text on ${tone}`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(p.textMuted, p.tone[tone].bg), `${theme} muted text on ${tone}`).toBeGreaterThanOrEqual(4.5)
        expect(contrast(p.tone[tone].fg, p.surface), `${theme} ${tone} text on surface`).toBeGreaterThanOrEqual(4.5)
      }
    }
  })
})

describe('read support and validation levels of the Organisms page', () => {
  it('never use the danger or ok tone, and tell the levels apart by icon', () => {
    const levels = ['high', 'moderate', 'low', 'none'] as const
    for (const l of levels) expect(['neutral', 'caution', 'info']).toContain(readSupportStyle(l).tone)
    expect(readSupportStyle('low').tone).toBe('caution')
    expect(new Set(levels.map((l) => readSupportStyle(l).Icon)).size).toBe(4)
    for (const l of ['validated', 'partial', 'failed', 'no_data']) {
      expect(['neutral', 'caution', 'info']).toContain(validationStyle(l).tone)
    }
  })
})

describe('the Reports page', () => {
  it('colours the assembly states and the alert levels without red or green, with an icon per state', () => {
    const states = ['off', 'unknown', 'awaiting', 'failed', 'declined', 'produced']
    for (const s of [...states, 'a state not yet known']) expect(['neutral', 'caution', 'info']).toContain(assemblyStateStyle(s).tone)
    expect(assemblyStateStyle('failed').tone).toBe('caution')
    expect(assemblyStateStyle('off').tone).toBe('neutral')
    // A failure and "not enabled" never look alike: different tone and icon.
    expect(assemblyStateStyle('failed').Icon).not.toBe(assemblyStateStyle('off').Icon)
    expect(new Set(states.map((s) => assemblyStateStyle(s).Icon)).size).toBe(states.length)
    for (const l of ['error', 'warning', 'info', 'notice']) expect(['neutral', 'caution', 'info']).toContain(perfAlertStyle(l).tone)
    expect(perfAlertStyle('error').Icon).not.toBe(perfAlertStyle('warning').Icon)
  })
})

describe('the run control', () => {
  it('colours refusals, collision sections and jobs without red or green, telling danger from warning by icon', () => {
    for (const l of ['danger', 'warning', 'info', 'a level not yet known']) {
      expect(['caution', 'info']).toContain(runLevelStyle(l).tone)
    }
    expect(runLevelStyle('danger').tone).toBe('caution')
    expect(runLevelStyle('info').tone).toBe('info')
    expect(runLevelStyle('danger').Icon).not.toBe(runLevelStyle('warning').Icon)
    for (const style of Object.values(JOB_STYLES)) expect(['neutral', 'caution', 'info']).toContain(style.tone)
    expect(JOB_STYLES.failed.tone).toBe('caution')
  })
})

describe('the Configuration page', () => {
  it('colours feedback and notices without red or green, telling danger from warning by icon', () => {
    for (const l of ['ok', 'success', 'info', 'warning', 'danger', 'a level not yet known']) {
      expect(['neutral', 'caution', 'info']).toContain(configLevelStyle(l).tone)
    }
    expect(configLevelStyle('ok').tone).toBe('neutral')
    expect(configLevelStyle('success').tone).toBe('neutral')
    expect(configLevelStyle('danger').tone).toBe('caution')
    expect(configLevelStyle('danger').Icon).not.toBe(configLevelStyle('warning').Icon)
  })
})
