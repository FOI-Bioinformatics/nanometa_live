import { useId } from 'react'

import type { ValidationResponse } from '../api/client'
import { OWN_WORDS, WORDS } from './words'

type View = ValidationResponse['view']

/** The heading and the introduction, in the words of the current interface. */
export function ValidationHeading() {
  return (
    <div className="nm-val-header">
      <h2 className="nm-val-title">{WORDS.heading}</h2>
      <p className="nm-val-muted">{WORDS.intro}</p>
    </div>
  )
}

/**
 * The banner that says what the page covers: the scope (enabled watchlist
 * organisms with a reference genome), the sample filter with the scope line
 * and the status thresholds with the criteria line. Both lines are the
 * API's; before the first answer, and in a view without them, they are left
 * out.
 */
export function ValidationBanner({ view }: { view: View | undefined }) {
  const titleId = useId()
  return (
    <section className="nm-val-banner" aria-labelledby={titleId}>
      <p className="nm-val-banner-title"><strong id={titleId}>{WORDS.bannerTitle}</strong></p>
      <ul>
        <li>
          <strong>{WORDS.scopeLabel}</strong>
          {WORDS.scopeBefore}<em>{WORDS.scopeTab}</em>{WORDS.scopeGenome}{WORDS.scopeSameTab}{WORDS.scopeAfter}
        </li>
        <li>
          <strong>{WORDS.sampleFilterLabel}</strong>
          {WORDS.sampleFilter}
          {view?.scope_text ? <span className="nm-val-muted">{view.scope_text}</span> : null}
        </li>
        <li>
          <strong>{WORDS.criteriaLabel}</strong>
          {view?.criteria_text ? <span className="nm-val-muted">{view.criteria_text}</span> : null}
        </li>
      </ul>
    </section>
  )
}

/** A sub-tab that exists only in the current interface, as the navigation draws such a page. */
function Later({ name }: { name: string }) {
  const hint = useId()
  return (
    <button type="button" className="nm-val-subtab" disabled aria-describedby={hint}>
      <span>{name}</span>
      <span id={hint} className="nm-val-subtab-hint">{OWN_WORDS.inCurrentInterface}</span>
    </button>
  )
}

/**
 * The current interface's three sub-tabs: Sequence Matching is this page;
 * Genome Coverage and Consensus are built in plan 3f and stay in the current
 * interface (plan 3e ruling 1).
 */
export function SubTabs() {
  return (
    <div role="group" aria-label={OWN_WORDS.subTabs} className="nm-val-subtabs">
      <span className="nm-val-subtab nm-val-subtab-current" aria-current="page">{WORDS.tabBlast}</span>
      <Later name={WORDS.tabCoverage} />
      <Later name={WORDS.tabConsensus} />
    </div>
  )
}
