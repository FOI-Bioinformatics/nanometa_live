import { useId, useState } from 'react'

import { normaliseFilters, type OrganismFilters as Filters } from './filter'
import { useOrganismFilters } from './useOrganismFilters'
import { OWN_WORDS, WORDS } from './words'
import './organisms.css'

/**
 * The three filters of the page: how many organisms to show, the minimum
 * abundance and the ranks. A change is written to the URL at once and the page
 * selects from the rows it already holds, so no request is made. The controls
 * show the normalised values (the shared rule: a value outside the limits is
 * brought to the nearer one); while a number field has focus it shows what was
 * typed, so that "1" on the way to "10" is not replaced by the minimum.
 */
export function OrganismFilters({ filters }: { filters: Filters }) {
  const { values, set, reset } = useOrganismFilters(filters)
  const [draft, setDraft] = useState<{ min: string | null; top: string | null }>({ min: null, top: null })
  const ids = { heading: useId(), top: useId(), min: useId(), ranks: useId(), topHelp: useId(), minHelp: useId() }

  const change = (field: 'min' | 'top', text: string) => {
    setDraft({ ...draft, [field]: text })
    set(normaliseFilters({ ...values, [field]: text }, filters))
  }
  const toggle = (code: string, on: boolean) => {
    const chosen = on ? [...values.ranks, code] : values.ranks.filter((c) => c !== code)
    set(normaliseFilters({ ...values, ranks: chosen }, filters))
  }

  return (
    <section aria-labelledby={ids.heading} className="nm-org-filters">
      <h2 id={ids.heading} className="nm-org-heading">{WORDS.filtersHeading}</h2>
      <div className="nm-org-filter-row">
        <div className="nm-org-field">
          <label htmlFor={ids.top}>{WORDS.showTop}</label>
          <input
            id={ids.top}
            type="number"
            min={filters.top_min}
            max={filters.top_max}
            step={1}
            value={draft.top ?? String(values.top)}
            aria-describedby={ids.topHelp}
            onChange={(e) => change('top', e.target.value)}
            onBlur={() => setDraft({ ...draft, top: null })}
          />
          <small id={ids.topHelp}>{WORDS.showTopHelp}</small>
        </div>
        <div className="nm-org-field">
          <label htmlFor={ids.min}>{WORDS.minAbundance}</label>
          <input
            id={ids.min}
            type="number"
            min={0}
            max={filters.min_abundance_max}
            step="any"
            value={draft.min ?? String(values.min)}
            aria-describedby={ids.minHelp}
            onChange={(e) => change('min', e.target.value)}
            onBlur={() => setDraft({ ...draft, min: null })}
          />
          <small id={ids.minHelp}>{WORDS.minAbundanceHelp}</small>
        </div>
        <fieldset className="nm-org-field nm-org-ranks">
          <legend>{WORDS.taxRank}</legend>
          {filters.ranks_offered.map((o) => (
            <label key={o.code}>
              <input
                type="checkbox"
                checked={values.ranks.includes(o.code)}
                onChange={(e) => toggle(o.code, e.target.checked)}
              />
              {' '}{o.label}
            </label>
          ))}
        </fieldset>
        <div className="nm-org-field">
          <button
            type="button"
            className="nm-org-toggle"
            onClick={() => {
              setDraft({ min: null, top: null })
              reset()
            }}
          >
            {OWN_WORDS.reset}
          </button>
        </div>
      </div>
    </section>
  )
}
