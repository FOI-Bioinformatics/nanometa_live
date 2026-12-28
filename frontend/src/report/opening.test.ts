import { describe, expect, it } from 'vitest'

import { validateRootSearch } from '../router'
import { openingText, parseOpening } from './opening'

describe('the report parameter', () => {
  it("names the opening control and the number that control carries", () => {
    expect(parseOpening('alert:263')).toEqual({ kind: 'alert', key: 263 })
    expect(parseOpening('organism:4005020')).toEqual({ kind: 'organism', key: 4005020 })
    expect(parseOpening('watched:0')).toEqual({ kind: 'watched', key: 0 })
    for (const o of [{ kind: 'alert', key: 1 }, { kind: 'organism', key: 2 }, { kind: 'watched', key: 3 }] as const) {
      expect(parseOpening(openingText(o))).toEqual(o)
    }
  })

  it('a malformed value opens nothing', () => {
    for (const text of [undefined, '', 'alert', 'alert:', 'alert:abc', 'alert:-1', 'alert:1.5', 'alert: 1',
      'Alert:1', 'report:1', 'watched:1:2', 'organism:0x10', 'alert:1e3', 'alert:99999999999999999999']) {
      expect(parseOpening(text), String(text)).toBeNull()
    }
  })

  it('the router keeps report as literal text beside sample', () => {
    expect(validateRootSearch({ sample: '12', report: 'alert:263' })).toEqual({ sample: '12', report: 'alert:263' })
    expect(validateRootSearch({ report: ['watched:1', 'alert:2'] })).toEqual({ report: 'watched:1' })
    expect(validateRootSearch({ report: '' })).toEqual({})
    expect(validateRootSearch({ report: 7 })).toEqual({})
  })
})
