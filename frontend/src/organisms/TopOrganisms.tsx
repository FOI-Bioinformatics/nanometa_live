import { useId, useState } from 'react'

import type { components } from '../api/schema'
import { OrganismCard } from './OrganismCard'
import type { OrganismFilters } from './filter'
import { ViewStateNotice } from './ViewStateNotice'
import { WORDS } from './words'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']
type Row = components['schemas']['OrganismRowView']

/**
 * The organisms the filters select, as cards. The heading counts every
 * selected row; the cards are the selected rows that are not on the watchlist
 * (a watched organism has its card in the watched section), so fewer cards
 * than the count can show. The first `card_cap` are mounted; the rest are
 * mounted on "Show N more organisms". When the filters select nothing the
 * section says so in the API's words. A view with no rows says why in the
 * summary and has nothing to list here.
 */
export function TopOrganisms({ view, filters, selected }:
  { view: View; filters: OrganismFilters; selected: readonly Row[] }) {
  const headingId = useId()
  const [showAll, setShowAll] = useState(false)
  if (view.state !== 'ok') return null
  const cards = selected.filter((r) => !r.watched)
  const shown = showAll ? cards : cards.slice(0, filters.card_cap)
  const hidden = cards.length - filters.card_cap
  return (
    <section aria-labelledby={headingId} className="nm-org-top">
      <div className="nm-org-heading-row">
        <h2 id={headingId} className="nm-org-heading">{WORDS.topOrganisms}</h2>
        <span className="nm-org-count-badge">{selected.length}</span>
        <small className="nm-org-muted">{WORDS.topHint}</small>
      </div>
      {selected.length === 0 ? (
        <ViewStateNotice view={{ state: 'no_results', title: filters.no_matches_title, message: filters.no_matches_message }} />
      ) : (
        <>
          {shown.length > 0 ? (
            <ul className="nm-org-cards">
              {shown.map((r) => <OrganismCard key={r.taxid} row={r} view={view} />)}
            </ul>
          ) : null}
          {hidden > 0 ? (
            <div>
              <button type="button" className="nm-org-toggle" aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>
                {showAll ? WORDS.showFewerOrganisms : WORDS.showMore(hidden, WORDS.organismsNoun)}
              </button>
            </div>
          ) : null}
        </>
      )}
    </section>
  )
}
