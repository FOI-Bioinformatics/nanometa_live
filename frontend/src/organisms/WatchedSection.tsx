import { IconAlertTriangle, IconChevronDown, IconChevronRight, IconInfoCircle } from '@tabler/icons-react'
import { useId, useState } from 'react'

import type { components } from '../api/schema'
import { StaleMark, type Stale } from '../components/StateFrame'
import { toneStyle } from '../theme/tone'
import { OrganismCard } from './OrganismCard'
import { ViewStateNotice } from './ViewStateNotice'
import { OWN_WORDS, WORDS } from './words'
import './organisms.css'

type View = components['schemas']['OrganismsViewModel']
type Filters = components['schemas']['OrganismFiltersView']
type Watched = components['schemas']['WatchedRowView']

// By its entry: two entries can share both numbers, or have none, and a star takes one of them away.
const keyOf = (w: Watched) => `${w.entry_id}:${w.name}`

/**
 * Every organism on the operator's watchlist: the detected ones as cards (the
 * first `card_cap`, the rest on "Show N more"), then the depth caveat, when
 * the API sends one, above a closed "Not Detected (N)" list whose cards are
 * mounted only while it is open. A view with no rows says why in the API's
 * words and shows neither a count nor an empty list. A watchlist with no
 * entries says so in Dash's words. Stale data keeps its tone and carries the "Not
 * current" mark.
 */
export function WatchedSection({ view, filters, stale = null }:
  { view: View; filters: Filters; stale?: Stale }) {
  const headingId = useId()
  const [showAll, setShowAll] = useState(false)
  const [listOpen, setListOpen] = useState(false)
  // A watchlist that failed to load is stated in the view's notes; an empty
  // list is not a statement about it.
  if (view.watchlist_failed && view.watched.length === 0) return null
  const empty = view.state === 'ok' && view.watched.length === 0
  const detected = view.watched.filter((w) => w.detected)
  const undetected = view.watched.filter((w) => !w.detected)
  const shown = showAll ? detected : detected.slice(0, filters.card_cap)
  const hidden = detected.length - filters.card_cap
  const caution = toneStyle('caution')
  return (
    <section aria-labelledby={headingId} className="nm-org-watched">
      <div className="nm-org-heading-row">
        <h2 id={headingId} className="nm-org-heading">{WORDS.watchedHeading}</h2>
        {view.state === 'ok' && !empty ? (
          <span className="nm-org-count-badge">{WORDS.watchedCount(view.watched_detected, view.watched_total)}</span>
        ) : null}
        {view.state === 'ok' ? (
          <span
            role="img"
            tabIndex={0}
            aria-label={WORDS.blastInfoLabel}
            title={`${WORDS.blastInfoPrefix} ${filters.validation_legend}`}
            className="nm-org-info"
          >
            <IconInfoCircle size={16} aria-hidden="true" />
          </span>
        ) : null}
      </div>
      {stale !== null ? <div><StaleMark receivedAt={stale.receivedAt} /></div> : null}
      {view.state !== 'ok' ? <ViewStateNotice view={view} /> : empty ? (
        <div className="nm-org-empty">
          <p className="nm-org-line"><strong>{WORDS.noWatchedTitle}</strong></p>
          <p className="nm-org-line nm-org-muted">{OWN_WORDS.noWatchedMessage}</p>
        </div>
      ) : (
        <>
          {detected.length > 0 ? (
            <>
              <h3 className="nm-org-subheading">{WORDS.detectedHeading(view.watched_detected)}</h3>
              <ul className="nm-org-cards">
                {shown.map((w) => <OrganismCard key={keyOf(w)} row={w} view={view} />)}
              </ul>
              {hidden > 0 ? (
                <div>
                  <button type="button" className="nm-org-toggle" aria-expanded={showAll} onClick={() => setShowAll(!showAll)}>
                    {showAll ? WORDS.showFewerWatched : WORDS.showMore(hidden, WORDS.watchedNoun)}
                  </button>
                </div>
              ) : null}
            </>
          ) : null}
          {undetected.length > 0 ? (
            <>
              {view.not_detected_caveat !== null ? (
                <p
                  className="nm-org-notice"
                  data-tone="caution"
                  style={{ background: caution.bg, color: caution.fg, borderColor: caution.border }}
                >
                  <IconAlertTriangle size={18} aria-hidden="true" style={{ flex: 'none' }} />
                  <span>{view.not_detected_caveat}</span>
                </p>
              ) : null}
              <h3 className="nm-org-subheading">
                <button type="button" className="nm-org-toggle" aria-expanded={listOpen} onClick={() => setListOpen(!listOpen)}>
                  {listOpen ? <IconChevronDown size={16} aria-hidden="true" /> : <IconChevronRight size={16} aria-hidden="true" />}
                  {WORDS.notDetectedToggle(view.watched_total - view.watched_detected)}
                </button>
              </h3>
              {listOpen ? (
                <ul className="nm-org-cards">
                  {undetected.map((w) => <OrganismCard key={keyOf(w)} row={w} view={view} />)}
                </ul>
              ) : null}
            </>
          ) : null}
        </>
      )}
    </section>
  )
}
