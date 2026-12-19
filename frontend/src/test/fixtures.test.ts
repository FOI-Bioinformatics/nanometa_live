import { describe, expect, it } from 'vitest'

import { fixture, index } from './fixtures'

describe('fixtures', () => {
  it('loads every fixture the index names', () => {
    let count = 0
    for (const [group, names] of Object.entries(index)) {
      for (const name of names) {
        expect(fixture(group as keyof typeof index, name), `${group}.${name}`).toBeTruthy()
        count += 1
      }
    }
    expect(count).toBeGreaterThan(30)
  })

  it('throws for a name the index does not list', () => {
    expect(() => fixture('verdict', 'no_such_fixture')).toThrow()
  })
})
