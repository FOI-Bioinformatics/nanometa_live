import { Button, VisuallyHidden } from '@mantine/core'
import { IconPlayerPlay, IconPlayerStop } from '@tabler/icons-react'
import { useId } from 'react'

import { useRunStatus } from '../api/queries'
import { QueryFrame } from '../components/QueryFrame'
import { useRunActions } from './context'
import './run.css'
import { OWN_WORDS } from './words'

interface ControlButtonProps {
  label: string
  stop: boolean
  disabled: boolean
  reason: string | null
  onClick: () => void
}

/**
 * One button. When it is disabled with a reason, the reason is its
 * accessible description and the hover text of its wrapper (a disabled
 * button receives no pointer events), as Dash's title.
 */
function ControlButton({ label, stop, disabled, reason, onClick }: ControlButtonProps) {
  const id = useId()
  const Icon = stop ? IconPlayerStop : IconPlayerPlay
  const described = disabled && reason !== null
  return (
    <span className="nm-run-control" title={described ? reason : undefined}>
      <Button
        size="xs"
        variant={stop ? 'default' : 'filled'}
        leftSection={<Icon size={16} aria-hidden="true" />}
        disabled={disabled}
        aria-describedby={described ? id : undefined}
        onClick={onClick}
      >
        {label}
      </Button>
      {described && <VisuallyHidden id={id}>{reason}</VisuallyHidden>}
    </span>
  )
}

/**
 * The run control in the header, beside the run state, as in Dash: Stop when
 * the server's controls make it available, otherwise Start, with the label
 * and, when Start is not available, the reason the server sends
 * (/run/status `controls`). While a request this page sent is unanswered,
 * or the run status is not current, the button waits. It carries no stale
 * mark of its own: the run state beside it is the same answer and carries
 * one.
 */
export function RunControl() {
  const query = useRunStatus()
  const run = useRunActions()
  return (
    <div role="group" aria-label={OWN_WORDS.control} className="nm-run-group">
      <QueryFrame query={query} inline retry={false} marksStale errorText={OWN_WORDS.controlError}>
        {({ controls }, stale) => {
          const waiting = run.pending !== null
          const notCurrent = stale !== null
          if (controls.stop.available) {
            return (
              <ControlButton
                label={controls.stop.label}
                stop
                disabled={waiting || notCurrent}
                reason={notCurrent ? OWN_WORDS.staleReason : null}
                onClick={run.openStop}
              />
            )
          }
          return (
            <ControlButton
              label={controls.start.label}
              stop={false}
              disabled={!controls.start.available || waiting || notCurrent}
              reason={notCurrent ? OWN_WORDS.staleReason : controls.start.reason ?? null}
              onClick={run.pressStart}
            />
          )
        }}
      </QueryFrame>
    </div>
  )
}
