import { Button, Checkbox } from '@mantine/core'
import { useRouterState } from '@tanstack/react-router'
import { useEffect, useId, useRef } from 'react'

import type { PrepRunStage, PrepStageView, PreparationResponse } from '../api/client'
import { prepLevelStyle } from '../theme/tone'
import { NoticeBox } from './notices'
import { localStamp, stageAnchor } from './outcome'
import { OWN_WORDS, WORDS } from './words'

/**
 * A stage's last level: its colour and icon from the record's level
 * (prepLevelStyle), its word the label the API sends (status_label). A
 * warnings record is a caution with the triangle, never the plain check of
 * done.
 */
function StageLevel({ stage }: { stage: PrepStageView }) {
  const level = stage.record?.level ?? null
  const style = prepLevelStyle(level)
  return (
    <span className="nm-prep-level" data-level={level ?? 'none'} data-tone={style.tone}
      style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={14} aria-hidden="true" className="nm-prep-icon" />
      {stage.status_label}
    </span>
  )
}

function Stage({ stage, disabled, onRun }: { stage: PrepStageView; disabled: boolean; onRun: () => void }) {
  const heading = useId()
  const { record } = stage
  return (
    // The item takes the focus a readiness row's Fix link moves to it.
    <li id={stageAnchor(stage.stage)} tabIndex={-1} aria-labelledby={heading} className="nm-prep-stage">
      <div className="nm-prep-stage-head">
        <h3 id={heading} className="nm-prep-stage-title">{stage.label}</h3>
        <StageLevel stage={stage} />
        <Button size="xs" variant="default" disabled={disabled} onClick={onRun}
          aria-label={OWN_WORDS.runStage(stage.label)}>
          {WORDS.run}
        </Button>
      </div>
      {record !== null && (
        <div className="nm-prep-record">
          <span>{record.sentence}</span>
          {record.details.length > 0 && (
            <ul className="nm-prep-details">
              {record.details.map((d) => <li key={d}>{d}</li>)}
            </ul>
          )}
          <span className="nm-prep-muted">{OWN_WORDS.finished(localStamp(record.finished_at))}</span>
        </div>
      )}
      {stage.fact !== null && <p className="nm-prep-muted nm-prep-fact">{stage.fact}</p>}
    </li>
  )
}

/**
 * A link from another page to a stage of this one (the Deployment page's
 * links after an import whose mappings were built for another database)
 * names the stage's item in the location's hash: once the stages are drawn,
 * that item takes the focus, once per hash.
 */
function useFocusNamedStage() {
  const hash = useRouterState({ select: (s) => s.location.hash })
  const done = useRef<string | null>(null)
  useEffect(() => {
    if (hash === '' || done.current === hash) return
    const target = document.getElementById(hash)
    if (target === null || !target.id.startsWith(stageAnchor(''))) return
    done.current = hash
    target.scrollIntoView?.({ block: 'start' })
    target.focus()
  })
}

/**
 * The Prepare sequence: the eight stages in order, each with its last record
 * and what is on disk for it, a Run for each, and Run All with "Skip
 * already-completed steps" (on by default, as Dash's). The page decides only
 * which request to send: what a stage does and how it ended is the server's.
 * While a job of the page runs or a request is in flight (`busy`), every Run
 * waits and the server's running sentence, which names this page's own job,
 * is not shown; another preparation (Dash's, the command line's) is the
 * server's to refuse, with a sentence naming it.
 */
export function StageList({ view, busy, skipExisting, onSkipExisting, onRun }: {
  view: PreparationResponse
  busy: boolean
  skipExisting: boolean
  onSkipExisting: (skip: boolean) => void
  onRun: (stage: PrepRunStage) => void
}) {
  const heading = useId()
  useFocusNamedStage()
  return (
    <section aria-labelledby={heading} className="nm-prep-section">
      <h2 id={heading} className="nm-prep-heading">{WORDS.runTitle}</h2>
      <p className="nm-prep-help">{WORDS.runIntro}</p>
      {view.running !== null && !busy && <NoticeBox level="info" text={view.running.sentence} closable={false} />}
      <ol aria-label={OWN_WORDS.stages} className="nm-prep-stages">
        {view.stages.map((stage) => (
          <Stage key={stage.stage} stage={stage} disabled={busy} onRun={() => onRun(stage.stage)} />
        ))}
      </ol>
      <div className="nm-prep-actions">
        <Checkbox label={WORDS.skipExisting} checked={skipExisting}
          onChange={(e) => onSkipExisting(e.currentTarget.checked)} />
        <Button size="sm" disabled={busy} onClick={() => onRun('all')}>{OWN_WORDS.runAll}</Button>
      </div>
    </section>
  )
}
