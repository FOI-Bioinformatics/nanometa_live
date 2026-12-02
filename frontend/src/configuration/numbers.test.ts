import { describe, expect, it } from 'vitest'

import cases from '@fixtures/rules.config_numbers.json'
import { type NumberKind, readNumber } from './numbers'

describe('the Configuration number grammars', () => {
  it('reproduces every case of rules.config_numbers.json', () => {
    expect(cases.cases.length).toBeGreaterThan(0)
    for (const c of cases.cases) {
      const field = {
        kind: c.kind as NumberKind,
        minimum: c.minimum,
        minimumExclusive: c.minimum_exclusive,
        maximum: c.maximum,
      }
      const label = `${c.key} ${JSON.stringify(c.text)}`
      const reading = readNumber(field, c.text)
      expect(reading.accepted, label).toBe(c.accepted)
      if (reading.accepted) expect(reading.value, label).toBe(c.value)
    }
  })

  it('reads a field without a maximum up to its nine digits', () => {
    const field = { kind: 'integer' as const, minimum: 1, minimumExclusive: false, maximum: null }
    expect(readNumber(field, '999999999')).toEqual({ accepted: true, value: 999999999 })
    expect(readNumber(field, '9999999999')).toEqual({ accepted: false })
  })

  it('refuses the minimum of a field whose minimum is exclusive', () => {
    const field = { kind: 'decimal' as const, minimum: 0, minimumExclusive: true, maximum: 1 }
    expect(readNumber(field, '0')).toEqual({ accepted: false })
    expect(readNumber(field, '-0')).toEqual({ accepted: false })
    expect(readNumber(field, '1e-10')).toEqual({ accepted: true, value: 1e-10 })
  })
})
