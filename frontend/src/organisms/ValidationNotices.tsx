import './organisms.css'

import { ActionIcon, Button } from '@mantine/core'
import { Link } from '@tanstack/react-router'
import { IconX } from '@tabler/icons-react'
import type { ReactNode } from 'react'

import type { OnDemandResult } from '../api/client'
import { useSelectedSample } from '../shell/useSelectedSample'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle } from '../theme/tone'
import type { WatchlistNotice } from '../watchlist/outcome'
import { useOutcome, useRunningOrganism, type Outcome } from './validationOutcome'
import { useValidationTasks, type ValidationTasks } from './validationTasks'
import { OWN_WORDS, WORDS } from './words'

/**
 * A box in the colour of its level: an accepted outcome is plain with a
 * check (green is reserved for an earned ALL CLEAR), everything else a
 * caution or information.
 */
export function Box({ level, title, text, onDismiss, children }: {
  level: string; title?: string; text: string; onDismiss?: () => void; children?: ReactNode
}) {
  const style = configLevelStyle(level)
  return (
    <div className="nm-run-notice" data-tone={style.tone}
      style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-run-notice-icon" />
      <div className="nm-run-notice-body">
        {title !== undefined ? <strong>{title}</strong> : null}
        <span className="nm-run-message">{text}</span>
        {children}
      </div>
      {onDismiss !== undefined ? (
        <ActionIcon variant="subtle" size="sm" aria-label={RUN_WORDS.dismiss} onClick={onDismiss}>
          <IconX size={14} aria-hidden="true" />
        </ActionIcon>
      ) : null}
    </div>
  )
}

/** The answer of a request that is not a job: a refusal, a 403 (Reload only when it can help), no answer, a refused Cancel. */
export function RequestBox({ notice, onDismiss }: { notice: WatchlistNotice; onDismiss?: () => void }) {
  switch (notice.kind) {
    case 'changed':
      return <Box level="success" text={notice.sentence} onDismiss={onDismiss} />
    case 'refusal':
      return <Box level="warning" title={notice.title} text={notice.detail} onDismiss={onDismiss} />
    case 'cancelRefused':
      return <Box level="warning" text={notice.detail} onDismiss={onDismiss} />
    case 'denied':
      return (
        <Box level="danger" text={notice.sentence ?? RUN_WORDS.deniedFallback} onDismiss={onDismiss}>
          {notice.reload
            ? <Button size="xs" variant="default" onClick={() => page.reload()}>{RUN_WORDS.reload}</Button>
            : null}
        </Box>
      )
    case 'failed':
      return <Box level="danger" text={OWN_WORDS.validateRequestFailed} onDismiss={onDismiss} />
  }
}

/** The Validation page's search that selects this result: its row of the BLAST section, or of the Genome Coverage section. */
function resultSearch(result: OnDemandResult) {
  return result.method === 'minimap2'
    ? { tab: 'coverage', coverage: result.result_key ?? undefined }
    : { read: result.result_key ?? undefined }
}

/**
 * The way to the result the outcome states (`state.result` makes the page
 * open its section, also when it is the page shown); without one, to the page
 * for the sample in view.
 */
function ResultLink({ result, jobId, onFollow }: { result: OnDemandResult | undefined; jobId: string; onFollow?: () => void }) {
  const [sample] = useSelectedSample()
  const found = result !== undefined && result.result_key !== null && result.sample !== null
  const search = found ? { sample: result.sample, ...resultSearch(result) } : { sample: sample ?? undefined }
  return (
    <Link {...({ to: '/validation', search, state: found ? { result: jobId } : undefined } as { to: '/validation' })}
      className="nm-org-validate-link" onClick={onFollow}>
      {found ? OWN_WORDS.validateResult : OWN_WORDS.validatePage}
    </Link>
  )
}

/** How the validation ended, with the link to its result or to the page where there is one to look at. */
export function OutcomeBox({ outcome, onLeave, onDismiss }: { outcome: Outcome; onLeave?: () => void; onDismiss?: () => void }) {
  return (
    <Box level={outcome.level} text={outcome.text} onDismiss={onDismiss}>
      {outcome.linked ? <ResultLink result={outcome.result} jobId={outcome.jobId} onFollow={onLeave} /> : null}
    </Box>
  )
}

/**
 * The on-demand validation in the banner's flow, on every page and while its
 * dialog does not state it: that one left running continues, and its outcome
 * with the link to the result, until it is closed or the link followed. Also
 * an answer that arrived after the page with the dialog was left.
 * Polite, a failure assertive; both regions are always present.
 */
export function ValidationNotices() {
  const tasks = useValidationTasks()
  return tasks === null ? null : <PageNotices tasks={tasks} />
}

function PageNotices({ tasks }: { tasks: ValidationTasks }) {
  const organism = useRunningOrganism(tasks)
  const outcome = useOutcome(tasks)
  const onPage = tasks.place === 'page'
  const box = onPage && outcome !== null
    ? <OutcomeBox outcome={outcome} onLeave={tasks.letGo} onDismiss={tasks.letGo} />
    : null
  const running = tasks.job.running && organism !== null
    ? <Box level="info" title={WORDS.leftRunningTitle} text={WORDS.leftRunning(organism)} />
    : null
  return (
    <div className="nm-run-notices">
      <div role="status" aria-live="polite" aria-label={WORDS.validateNotices}>
        {onPage && running !== null ? running : outcome?.urgent === false ? box : null}
      </div>
      <div role="alert" aria-live="assertive" aria-label={WORDS.validateNotices}>
        {tasks.target === null && tasks.job.notice !== null
          ? <RequestBox notice={tasks.job.notice} onDismiss={tasks.job.dismiss} /> : null}
        {outcome?.urgent === true ? box : null}
      </div>
    </div>
  )
}
