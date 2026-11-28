import { describe, expect, it } from 'vitest'

import cases from '@fixtures/rules.organism_filter.json'
import { fixture } from '../test/fixtures'
import { normaliseFilters } from './filter'
import { readOrganismSearch, writeOrganismSearch } from './search'

const filters = fixture('organisms', 'all_samples').filters

describe('organism search', () => {
  it('normalises URL values by the shared rule', () => {
    expect(cases.normalise.length).toBeGreaterThan(0)
    for (const c of cases.normalise) {
      const got = normaliseFilters({ ranks: c.ranks, min: c.min, top: c.top }, filters)
      expect(got, JSON.stringify(c)).toEqual({
        ranks: c.result.ranks, min: c.result.min_abundance, top: c.result.top,
      })
    }
  })

  it('does not let JavaScript coercions decide what a value is', () => {
    const top = (v: unknown) => normaliseFilters({ ranks: null, min: 1, top: v }, filters).top
    const min = (v: unknown) => normaliseFilters({ ranks: null, min: v, top: 20 }, filters).min
    expect(top(' ')).toBe(filters.default_top)
    expect(top(true)).toBe(filters.default_top)
    expect(top('0x10')).toBe(filters.default_top)
    expect(top('10.5')).toBe(filters.default_top)
    expect(top('1e1')).toBe(10)
    expect(min(' ')).toBe(filters.default_min_abundance)
    expect(min(null)).toBe(filters.default_min_abundance)
    expect(min('0x10')).toBe(filters.default_min_abundance)
    expect(min([])).toBe(filters.default_min_abundance)
    expect(min('.5')).toBe(0.5)
  })

  it('reads the router search: a repeated ranks key is an array, one is a text', () => {
    expect(readOrganismSearch({ ranks: ['G', 'S'], min: '2', top: '7' }, filters))
      .toEqual({ ranks: ['S', 'G'], min: 2, top: 7 })
    expect(readOrganismSearch({ ranks: 'S1' }, filters))
      .toEqual({ ranks: ['S1'], min: filters.default_min_abundance, top: filters.default_top })
    expect(readOrganismSearch({}, filters)).toEqual({
      ranks: filters.default_ranks, min: filters.default_min_abundance, top: filters.default_top,
    })
  })

  it('omits a parameter that equals its default', () => {
    const defaults = {
      ranks: [...filters.default_ranks].reverse(), min: filters.default_min_abundance, top: filters.default_top,
    }
    expect(writeOrganismSearch({}, defaults, filters)).toEqual({})
    expect(writeOrganismSearch({}, { ...defaults, min: 3 }, filters)).toEqual({ min: '3' })
    expect(writeOrganismSearch({}, { ...defaults, top: 50 }, filters)).toEqual({ top: '50' })
    expect(writeOrganismSearch({}, { ...defaults, ranks: ['S1'] }, filters)).toEqual({ ranks: ['S1'] })
  })

  it('keeps the sample parameter untouched', () => {
    const prev = { sample: '007', min: '9', ranks: ['F'] }
    const next = writeOrganismSearch(prev, {
      ranks: filters.default_ranks, min: filters.default_min_abundance, top: 40,
    }, filters)
    expect(next).toEqual({ sample: '007', top: '40' })
    expect(writeOrganismSearch({ sample: 'a' }, readOrganismSearch({}, filters), filters)).toEqual({ sample: 'a' })
  })
})
