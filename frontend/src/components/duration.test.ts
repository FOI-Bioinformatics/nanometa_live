import { describe, expect, it } from 'vitest'

import cases from '@fixtures/rules.duration_label.json'
import { durationClock, elapsedLabel, stallAge } from './duration'

describe('duration', () => {
  it('reproduces every case of rules.duration_label.json', () => {
    expect(cases.cases.length).toBeGreaterThan(0)
    for (const c of cases.cases) {
      expect(durationClock(c.seconds), JSON.stringify(c)).toBe(c.clock)
      if (c.seconds !== null) expect(elapsedLabel(c.seconds), JSON.stringify(c)).toBe(c.elapsed)
      expect(stallAge(c.seconds), JSON.stringify(c)).toBe(c.stall_age)
    }
  })
})
