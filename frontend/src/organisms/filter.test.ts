import { describe, expect, it } from 'vitest'

import cases from '@fixtures/rules.organism_filter.json'
import { selectRows } from './filter'

describe('selectRows', () => {
  it('reproduces every case of rules.organism_filter.json', () => {
    expect(cases.cases.length).toBeGreaterThan(0)
    for (const c of cases.cases) {
      const chosen = selectRows(cases.rows, { ranks: c.ranks, min: c.min_abundance, top: c.top })
      expect(chosen.map((r) => r.taxid), JSON.stringify(c)).toEqual(c.taxids)
    }
  })

  it('keeps the given order and does not modify its input', () => {
    const rows = [
      { rank: 'S', abundance: 1, taxid: 3 },
      { rank: 'S', abundance: 2, taxid: 1 },
      { rank: 'S', abundance: 3, taxid: 2 },
    ]
    const copy = rows.map((r) => ({ ...r }))
    expect(selectRows(rows, { ranks: ['S'], min: 0, top: 5 }).map((r) => r.taxid)).toEqual([3, 1, 2])
    expect(rows).toEqual(copy)
  })

  it('selects nothing when no rank is given', () => {
    expect(selectRows([{ rank: 'S', abundance: 5, taxid: 1 }], { ranks: [], min: 0, top: 5 })).toEqual([])
  })
})
