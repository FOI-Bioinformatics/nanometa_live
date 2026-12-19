import { describe, expect, it } from 'vitest'

import cases from '@fixtures/rules.coverage_numbers.json'
import { DEPTH, MAPQ, startingNumber, wholeNumberIn } from './coverage'

describe('the Genome Coverage numbers', () => {
  it('reproduces every case of rules.coverage_numbers.json', () => {
    expect(cases.cases.length).toBeGreaterThan(0)
    for (const c of cases.cases) {
      const range = c.name === 'min_mapq' ? MAPQ : DEPTH
      const label = `${c.name} ${JSON.stringify(c.text)}`
      // The form starts from what the server applies to the URL's text.
      expect(startingNumber(c.text ?? undefined, range), label).toBe(String(c.applied))
      // Apply takes a text only when Python accepts it as is.
      expect(c.text === null ? false : wholeNumberIn(c.text, range) !== null, label).toBe(c.accepted)
    }
  })
})
