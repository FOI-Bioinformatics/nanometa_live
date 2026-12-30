import { describe, expect, it } from 'vitest'

import { middleCut } from './middleCut'

describe('middleCut', () => {
  it('leaves a name that fits', () => {
    expect(middleCut('barcode07', 28)).toBe('barcode07')
  })

  it('keeps the start and, mostly, the end of a long name', () => {
    const cut = (n: number) => middleCut(`2026_field_exercise_LVS_dilution_replicate${n}`, 28)
    expect(cut(1)).toHaveLength(28)
    expect(cut(1)).toMatch(/^2026_.*….*replicate1$/)
    expect(cut(1)).not.toBe(cut(2))
  })
})
