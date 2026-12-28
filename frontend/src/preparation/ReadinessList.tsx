import { Button } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { useId, type MouseEvent } from 'react'

import type { ReadinessResponse } from '../api/client'
import { useReadiness } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { configLevelStyle, readinessStyle } from '../theme/tone'
import { NoticeRegions } from './notices'
import { stageAnchor, type PreparationNotice } from './outcome'
import { OWN_WORDS, WORDS } from './words'

type Check = ReadinessResponse['checks'][number]

// The stage that addresses a failed readiness row, by the row's name as the
// readiness checker writes it (Dash's _SECTION_LINKS points the same rows at
// its Advanced cards; here each points at its own stage).
const FIX_STAGES: Record<string, string> = {
  'DB Taxonomy Index': 'build_index',
  'Taxid Mappings': 'generate_mappings',
  'Watchlist Genomes': 'download_genomes',
  'BLAST Databases': 'build_blast_dbs',
  'Taxonomy Cache': 'cache_taxonomy',
}
// The database is chosen on the Configuration page (Dash's prerequisite alert).
const CONFIGURATION_ROW = 'Kraken2 Database'
// An import that stopped partway is imported again on the Deployment page.
const DEPLOYMENT_ROW = 'Bundle Import'

/**
 * A row's colour and icon: a passed check is plain with a check (green is
 * reserved), a failed one by its severity as the Configuration page draws
 * its notices: critical and warning are cautions, info is information.
 */
function rowStyle(check: Check) {
  if (check.passed) return configLevelStyle('success')
  return configLevelStyle(check.severity === 'critical' ? 'danger' : check.severity)
}

/** Move to a stage: scroll it into view and give it the focus. */
function goToStage(event: MouseEvent<HTMLAnchorElement>, stage: string) {
  const target = document.getElementById(stageAnchor(stage))
  if (target === null) return
  event.preventDefault()
  target.scrollIntoView?.({ block: 'start' })
  target.focus()
}

function Row({ check }: { check: Check }) {
  const style = rowStyle(check)
  const stage = FIX_STAGES[check.name]
  return (
    <li className="nm-prep-check">
      <style.Icon size={16} aria-hidden="true" className="nm-prep-icon" style={{ color: style.fg }} />
      <span className="nm-prep-severity" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
        {check.passed ? WORDS.pass : check.severity}
      </span>
      <strong>{check.name}</strong>
      <span className="nm-prep-muted">{check.message}</span>
      {!check.passed && stage !== undefined && (
        <a href={`#${stageAnchor(stage)}`} title={WORDS.fixTitle(check.name)} onClick={(e) => goToStage(e, stage)}>
          {WORDS.fix}
        </a>
      )}
      {!check.passed && check.name === CONFIGURATION_ROW && (
        <Link to="/configuration" search={(prev) => prev}>{WORDS.openConfiguration}</Link>
      )}
      {!check.passed && check.name === DEPLOYMENT_ROW && (
        <Link to="/deployment" search={(prev) => prev}>{WORDS.fix}</Link>
      )}
    </li>
  )
}

function Checklist({ readiness }: { readiness: ReadinessResponse }) {
  if (readiness.checks.length === 0) {
    return <p className="nm-prep-muted">{readiness.error ?? WORDS.noChecks}</p>
  }
  const badge = readinessStyle(readiness.badge.level)
  return (
    <>
      <div className="nm-prep-box" style={{ background: badge.bg, borderColor: badge.border, color: badge.fg }}>
        <badge.Icon size={16} aria-hidden="true" className="nm-prep-icon" />
        <div className="nm-prep-box-body"><strong>{readiness.badge.label}</strong></div>
      </div>
      <ul aria-label={OWN_WORDS.readinessRows} className="nm-prep-checks">
        {readiness.checks.map((check, i) => <Row key={`${check.name}-${i}`} check={check} />)}
      </ul>
    </>
  )
}

/**
 * The readiness checklist of /run/readiness (D11): the summary the header's
 * badge states, each row with its level and message, and for a failed row
 * the stage that addresses it (Fix) or the Configuration page (the
 * database). Check Everything submits the check; the result arrives with
 * readiness.changed, and the rows are read again after the answer.
 */
export function ReadinessList({ checking, onCheck, notice, onDismiss }: {
  checking: boolean
  onCheck: () => void
  /** The answer of Check Everything, drawn beside its button. */
  notice: PreparationNotice | null
  onDismiss: () => void
}) {
  const heading = useId()
  const query = useReadiness()
  return (
    <section aria-labelledby={heading} className="nm-prep-section">
      <div className="nm-prep-section-head">
        <h2 id={heading} className="nm-prep-heading">{WORDS.readinessTitle}</h2>
        <Button size="xs" disabled={checking} onClick={onCheck}>{WORDS.checkEverything}</Button>
      </div>
      <NoticeRegions notice={notice} label={OWN_WORDS.readinessNotices} onDismiss={onDismiss} />
      <QueryFrame query={query} errorText={OWN_WORDS.readinessError}>
        {(readiness) => <Checklist readiness={readiness} />}
      </QueryFrame>
    </section>
  )
}
