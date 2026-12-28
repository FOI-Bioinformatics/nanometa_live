import { describe, expect, it } from 'vitest'

import cases from '@fixtures/rules.age_label.json'
import { ageBand, ageLabel } from './age'

describe('age', () => {
  it('reproduces every case of rules.age_label.json', () => {
    expect(cases.cases.length).toBeGreaterThan(0)
    for (const c of cases.cases) {
      expect(ageLabel(c.age_s), JSON.stringify(c)).toBe(c.label)
      expect(ageBand(c.age_s), JSON.stringify(c)).toBe(c.band)
    }
  })

  it('treats a negative or missing age as unknown and does not round up', () => {
    expect(ageLabel(-0.1)).toBe('--')
    expect(ageBand(-5)).toBe('unknown')
    expect(ageLabel(null)).toBe('--')
    expect(ageLabel(119.99)).toBe('1m')
    expect(ageLabel(59.99)).toBe('59s')
  })
})
