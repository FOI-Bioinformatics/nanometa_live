import { Link } from '@tanstack/react-router'
import { useId } from 'react'

import type { ValidationResponse } from '../api/client'
import type { ValidationTab } from './coverage'
import { OWN_WORDS, WORDS } from './words'

/** The banner's two lines, as the Validation view and the Genome Coverage response both send them. */
type BannerLines = Pick<ValidationResponse['view'], 'scope_text' | 'criteria_text'>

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
 * API's (the Validation view's, or on the Genome Coverage sub-tab the
 * coverage response's); before the first answer, and in a view without
 * them, they are left out.
 */
export function ValidationBanner({ view }: { view: BannerLines | undefined }) {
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
 * A sub-tab of this page. The one shown is marked as the current page and is
 * not a link; another is a link that writes `tab` into the URL and keeps
 * every other setting (active only on that exact URL, so the router never
 * marks it current as well).
 */
function TabLink({ name, tab, current }: { name: string; tab: ValidationTab; current: boolean }) {
  if (current) return <span className="nm-val-subtab nm-val-subtab-current" aria-current="page">{name}</span>
  const value = tab === 'blast' ? undefined : tab
  return (
    <Link
      to="/validation"
      search={((prev: Record<string, unknown>) => ({ ...prev, tab: value })) as never}
      activeOptions={{ exact: true }}
      className="nm-val-subtab nm-val-subtab-link"
    >
      {name}
    </Link>
  )
}

/**
 * The current interface's three sub-tabs: Sequence Matching and Genome
 * Coverage are this page's, chosen by the URL parameter `tab` (absent:
 * Sequence Matching); Consensus stays in the current interface until it is
 * built in plan 3f.
 */
export function SubTabs({ tab }: { tab: ValidationTab }) {
  return (
    <div role="group" aria-label={OWN_WORDS.subTabs} className="nm-val-subtabs">
      <TabLink name={WORDS.tabBlast} tab="blast" current={tab === 'blast'} />
      <TabLink name={WORDS.tabCoverage} tab="coverage" current={tab === 'coverage'} />
      <Later name={WORDS.tabConsensus} />
    </div>
  )
}
