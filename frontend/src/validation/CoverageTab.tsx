import { VisuallyHidden } from '@mantine/core'
import { IconChartLine } from '@tabler/icons-react'
import { useEffect, useId, useRef, useState, type FormEvent } from 'react'

import { validationCoverageDetailQuery, type ValidationCoverageResponse } from '../api/client'
import type { Stale } from '../components/StateFrame'
import type { ValidationSearch } from '../router'
import { validationCoverageStateStyle, validationStatusStyle } from '../theme/tone'
import { Figure } from './BlastCards'
import { DiagnosisNotice, ErrorNotice, SummaryCard } from './BlastSummary'
import { appliedView, CARD_CAP, coverageExportHref, type ExportHrefs } from './cards'
import { chosenCoverage, coverageSamples, DEPTH, MAPQ, startingNumber, wholeNumberIn } from './coverage'
import { CoverageDetail } from './CoverageDetail'
import { ExportLink } from './ExportLink'
import { OWN_WORDS, WORDS } from './words'

type Section = ValidationCoverageResponse['section']
type Card = Section['cards'][number]

/** The section without a coverage result: the title and sentence the API sends. */
function CoverageStateNotice({ state, title, message }: {
  state: Exclude<Section['coverage_state'], 'results'>
  title: string
  message: string
}) {
  const s = validationCoverageStateStyle(state)
  return (
    <div
      className="nm-val-notice"
      data-coverage-state={state}
      data-tone={s.tone}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={20} aria-hidden="true" style={{ flex: 'none' }} />
      <div>
        <p className="nm-val-notice-title"><strong>{title}</strong></p>
        <p>{message}</p>
      </div>
    </div>
  )
}

/**
 * The summary place of the Genome Coverage sub-tab, by the section's state.
 * A view that is not ok leads with its own state (a failed read, or the
 * diagnosis): under the method blast such a view also carries the coverage
 * state "Coverage Not Run", which is not why there are no results. An ok
 * view without a coverage result states the API's title and sentence
 * (Coverage Not Run, No Coverage Confirmed, a sample without results);
 * otherwise the summary of the coverage results (V13: each check counted
 * once).
 */
export function CoverageSummary({ section }: { section: Section }) {
  if (section.state === 'error') return <ErrorNotice message={section.message} />
  if (section.state === 'diagnostic' && section.diagnosis !== null) return <DiagnosisNotice diagnosis={section.diagnosis} />
  if (section.state !== 'ok' || section.coverage_state !== 'results') {
    const state = section.coverage_state === 'results' ? 'none' : section.coverage_state
    return <CoverageStateNotice state={state} title={section.coverage_title ?? ''} message={section.coverage_message ?? section.message} />
  }
  return <SummaryCard summary={section.summary} />
}

/**
 * One coverage result: the species with the status icon and badge word, the
 * explanation, the reads validated (count and share), the mean identity,
 * the method metric the API sends (Mapping Confidence, V14) and the measured
 * genome breadth, the detail line, a bar of the share validated when it was
 * measured, the sample and View Coverage. Colour as on the BLAST cards
 * (ruling 4).
 */
function CoverageCard({ card, onView }: { card: Card; onView: (key: string) => void }) {
  const titleId = useId()
  const s = validationStatusStyle(card.status)
  return (
    <article
      className="nm-val-card"
      aria-labelledby={titleId}
      data-key={card.key}
      data-status={card.status}
      data-tone={s.tone}
      data-strength={s.strong ? 'strong' : 'plain'}
      style={{ borderColor: s.border }}
    >
      <div className="nm-val-card-head">
        <s.Icon size={18} aria-hidden="true" style={{ color: s.fg, flex: 'none' }} />
        <h3 id={titleId} className="nm-val-card-title">{card.species}</h3>
        <span className="nm-val-badge" data-badge style={{ background: s.bg, color: s.fg, borderColor: s.border }}>
          <s.Icon size={14} aria-hidden="true" />
          {card.badge}
        </span>
      </div>
      <p className="nm-val-explanation" style={{ color: s.fg }}>{card.explanation}</p>
      <div className="nm-val-figures">
        <Figure label={WORDS.readsValidated} value={card.reads_text} note={`(${card.percent_validated_text})`} noteColor={s.fg} />
        <Figure label={WORDS.meanIdentity} value={card.identity_text} hint={WORDS.identityHint} />
        <Figure label={card.metric_label} value={card.metric_text} hint={card.metric_hint} />
        <Figure label={card.genome_breadth_label} value={card.genome_breadth_text} />
      </div>
      {card.detail_text ? <p className="nm-val-detail nm-val-muted">{card.detail_text}</p> : null}
      {card.percent_validated === null ? null : (
        <div
          className="nm-val-bar"
          role="progressbar"
          aria-label={OWN_WORDS.percentValidated}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={card.percent_validated}
          aria-valuetext={card.percent_validated_text}
        >
          <div style={{ width: `${Math.max(0, Math.min(100, card.percent_validated))}%`, background: s.border }} />
        </div>
      )}
      <footer className="nm-val-muted nm-val-card-foot nm-val-cov-foot">
        <span>{WORDS.sampleLine(card.sample_id)}</span>
        <button type="button" className="nm-val-view-coverage" onClick={() => onView(card.key)}>
          <IconChartLine size={16} aria-hidden="true" />
          {WORDS.viewCoverage}
          <VisuallyHidden>{`: ${WORDS.readsHeading(card.species, card.sample_id)}`}</VisuallyHidden>
        </button>
      </footer>
    </article>
  )
}

/** The coverage cards in the API's order (V15), at most 30 until "Show all", which lasts while `scope` stays. */
function CoverageCards({ cards, scope, onView }: { cards: Section['cards']; scope: string; onView: (key: string) => void }) {
  const [showAllFor, setShowAllFor] = useState<string | null>(null)
  const total = cards.length
  const visible = showAllFor === scope || total <= CARD_CAP ? cards : cards.slice(0, CARD_CAP)
  return (
    <div className="nm-val-results">
      <div className="nm-val-cards">
        {visible.map((c) => <CoverageCard key={c.key} card={c} onView={onView} />)}
      </div>
      {total > visible.length ? (
        <div className="nm-val-cards-foot">
          <span className="nm-val-muted">{WORDS.showing(visible.length, total)}</span>
          <button type="button" className="nm-val-link-button" onClick={() => setShowAllFor(scope)}>{WORDS.showAll(total)}</button>
        </div>
      ) : total > CARD_CAP ? (
        <div className="nm-val-cards-foot nm-val-muted">{WORDS.showingAll(total)}</div>
      ) : null}
    </div>
  )
}

/**
 * The choice of a coverage result: a sample (its label as the API sends
 * it), then one of that sample's results (its label as sent), as the
 * per-read choice (ruling T9-a: two selects in place of one list grouped by
 * sample, which held an option per result of the run). Choosing a sample
 * chooses its first result.
 */
function ResultChoice({ section, chosen, onChoose }: {
  section: Section
  chosen: string | null
  onChoose: (key: string) => void
}) {
  const sampleId = useId()
  const organismId = useId()
  const legendId = useId()
  const samples = coverageSamples(section)
  const current = samples.find((s) => s.entries.some((e) => e.key === chosen))
  return (
    <fieldset className="nm-val-fieldset nm-val-read-choice" aria-labelledby={legendId}>
      <legend id={legendId} className="nm-val-label">{WORDS.coverageChoice}</legend>
      <div className="nm-val-field">
        <label htmlFor={sampleId} className="nm-val-label">{OWN_WORDS.coverageSample}</label>
        <select id={sampleId} className="nm-val-select" value={current?.sample ?? ''}
          onChange={(e) => {
            const first = samples.find((s) => s.sample === e.currentTarget.value)?.entries[0]
            if (first !== undefined) onChoose(first.key)
          }}>
          {current === undefined ? <option value="" disabled>{WORDS.coveragePlaceholder}</option> : null}
          {samples.map((s) => <option key={s.sample} value={s.sample}>{s.label}</option>)}
        </select>
      </div>
      <div className="nm-val-field">
        <label htmlFor={organismId} className="nm-val-label">{OWN_WORDS.coverageOrganism}</label>
        <select id={organismId} className="nm-val-select" value={chosen ?? ''} onChange={(e) => onChoose(e.currentTarget.value)}>
          {chosen === null ? <option value="" disabled>{WORDS.coveragePlaceholder}</option> : null}
          {(current?.entries ?? []).map((e) => <option key={e.key} value={e.key}>{e.label}</option>)}
        </select>
      </div>
    </fieldset>
  )
}

/** One number of the form, with Dash's label and help and, after a refused Apply, why. */
function NumberField({ label, help, value, range, refused, why, onChange }: {
  label: string
  help: string
  value: string
  range: { min: number; max: number }
  refused: boolean
  why: string
  onChange: (value: string) => void
}) {
  const id = useId()
  const helpId = useId()
  const whyId = useId()
  return (
    <div className="nm-val-field nm-val-number">
      <label htmlFor={id} className="nm-val-label">{label}</label>
      <input
        id={id}
        type="number"
        className="nm-val-input"
        min={range.min}
        max={range.max}
        step={1}
        value={value}
        aria-invalid={refused || undefined}
        aria-describedby={refused ? `${whyId} ${helpId}` : helpId}
        onChange={(e) => onChange(e.currentTarget.value)}
      />
      {refused ? <small id={whyId} className="nm-val-refused" data-refused="">{why}</small> : null}
      <small id={helpId} className="nm-val-muted">{help}</small>
    </div>
  )
}

interface Draft {
  /** The applied pair the draft was started from: a change of the URL's values starts it again. */
  on: string
  mapq: string
  depth: string
  refused: { mapq: boolean; depth: boolean }
}

/**
 * The confidence (MAPQ) filter and the depth threshold, applied together:
 * each starts from what the server applies to the URL's text (the default
 * when there is none or it is not one integer, the nearest bound outside
 * the range), and Apply writes both into the URL when each is a whole
 * number within its range (0 to 60, 1 to 1000) by the server's grammar;
 * otherwise it writes nothing and says why beside the number refused. The
 * draft lasts while the URL's values stay.
 */
function NumbersForm({ search, onChange }: {
  search: ValidationSearch
  onChange: (patch: Partial<ValidationSearch>) => void
}) {
  const mapq = startingNumber(search.min_mapq, MAPQ)
  const depth = startingNumber(search.depth, DEPTH)
  const on = `${mapq}|${depth}`
  const fresh: Draft = { on, mapq, depth, refused: { mapq: false, depth: false } }
  const [held, setDraft] = useState<Draft>(fresh)
  const draft = held.on === on ? held : fresh
  const apply = (event: FormEvent) => {
    event.preventDefault()
    const m = wholeNumberIn(draft.mapq, MAPQ)
    const d = wholeNumberIn(draft.depth, DEPTH)
    if (m === null || d === null) {
      setDraft({ ...draft, refused: { mapq: m === null, depth: d === null } })
      return
    }
    setDraft({ on: `${m}|${d}`, mapq: String(m), depth: String(d), refused: { mapq: false, depth: false } })
    onChange({ min_mapq: String(m), depth: String(d) })
  }
  return (
    <form className="nm-val-numbers" noValidate onSubmit={apply}>
      <NumberField label={WORDS.mapqLabel} help={WORDS.mapqHelp} value={draft.mapq} range={MAPQ}
        refused={draft.refused.mapq} why={OWN_WORDS.mapqRange}
        onChange={(v) => setDraft({ ...draft, mapq: v })} />
      <NumberField label={WORDS.depthLabel} help={`${OWN_WORDS.depthHelpMarked} ${WORDS.depthHelp}`} value={draft.depth}
        range={DEPTH} refused={draft.refused.depth} why={OWN_WORDS.depthRange}
        onChange={(v) => setDraft({ ...draft, depth: v })} />
      <button type="submit" className="nm-val-apply">{OWN_WORDS.apply}</button>
    </form>
  )
}

export interface CoverageTabProps {
  data: ValidationCoverageResponse
  /** The URL's settings: the chosen result (`coverage`) and the two numbers (`min_mapq`, `depth`). */
  search: ValidationSearch
  onChange: (patch: Partial<ValidationSearch>) => void
  sample: string | null
  stale: Stale
  /** True while the view or batch the operator chose replaces the one shown: the export is disabled. */
  updating: boolean
  /** The selection and view the cards belong to: "Show all" lasts while it stays. */
  scope: string
  /** Where Export Report leads; the API's CSV of the section shown unless given. */
  exportHref?: ExportHrefs['coverage']
}

/**
 * The Genome Coverage sub-tab, in the order of the current interface: the
 * summary (or the state the API describes); with coverage results, the
 * controls (the result choice, the two numbers with Apply, Export Report),
 * the place of the chosen result's plots and statistics, and the cards.
 * View Coverage on a card chooses its result, scrolls to that place and
 * moves the focus there. A chosen result that has left the view is stated
 * and nothing is shown in its place.
 */
export function CoverageTab({
  data, search, onChange, sample, stale, updating, scope, exportHref = coverageExportHref,
}: CoverageTabProps) {
  const section = data.section
  const results = section.state === 'ok' && section.coverage_state === 'results'
  const { entry, gone } = chosenCoverage(section, search.coverage)
  const card = entry === null ? undefined : section.cards.find((c) => c.key === entry.key)
  const detailRef = useRef<HTMLDivElement>(null)
  // The result View Coverage asked for: the scroll waits until the URL names
  // it (the navigation is asynchronous); `requests` re-runs the effect when
  // the result asked for is already the one shown.
  const pending = useRef<string | null>(null)
  const [requests, setRequests] = useState(0)
  const chosenKey = entry?.key
  useEffect(() => {
    const el = detailRef.current
    if (pending.current === null || el === null || chosenKey !== pending.current) return
    pending.current = null
    el.scrollIntoView({ block: 'start' })
    el.focus({ preventScroll: true })
  }, [requests, chosenKey])
  const view = (key: string) => {
    pending.current = key
    setRequests((n) => n + 1)
    onChange({ coverage: key })
  }
  return (
    <>
      <div data-val-part="coverage-summary"><CoverageSummary section={section} /></div>
      {results ? (
        <>
          <div data-val-part="coverage-controls" className="nm-val-cov-controls">
            <div className="nm-val-controls">
              <ResultChoice section={section} chosen={entry?.key ?? null} onChoose={(key) => onChange({ coverage: key })} />
              <NumbersForm search={search} onChange={onChange} />
              <ExportLink href={exportHref(sample, data.batch)} label={WORDS.exportReport} stale={stale} updating={updating} />
            </div>
            {gone ? <p className="nm-val-muted" role="status" data-coverage-gone="">{OWN_WORDS.resultGone}</p> : null}
          </div>
          {entry === null || card === undefined ? null : (
            <CoverageDetail
              key={entry.key}
              resultKey={entry.key}
              sample={card.sample_id}
              taxid={card.taxid}
              label={entry.label}
              query={validationCoverageDetailQuery(appliedView(data.batch), { min_mapq: search.min_mapq, depth: search.depth })}
              regionRef={detailRef}
            />
          )}
          <hr className="nm-val-rule" />
          <div data-val-part="coverage-cards"><CoverageCards cards={section.cards} scope={scope} onView={view} /></div>
        </>
      ) : null}
    </>
  )
}
