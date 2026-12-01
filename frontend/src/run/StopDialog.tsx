import { Button, Modal } from '@mantine/core'
import { IconAlertTriangle, IconPlayerStop } from '@tabler/icons-react'

import { useRunActions } from './context'
import { WORDS } from './words'

/**
 * The Stop confirmation, in Dash's words (stop-confirm-modal). Nothing is
 * stopped before Stop Analysis is pressed; while the stop request is
 * unanswered both buttons wait and the dialog stays open.
 */
export function StopDialog() {
  const run = useRunActions()
  const waiting = run.pending === 'stop'
  return (
    <Modal
      opened={run.stopOpen}
      onClose={run.cancelStop}
      centered
      withCloseButton={false}
      closeOnClickOutside={!waiting}
      closeOnEscape={!waiting}
      title={(
        <span className="nm-run-dialog-title">
          <IconAlertTriangle size={20} aria-hidden="true" />
          {WORDS.stopTitle}
        </span>
      )}
    >
      <p className="nm-run-dialog-text">{WORDS.stopQuestion}</p>
      <div className="nm-run-dialog-actions">
        <Button variant="default" disabled={waiting} onClick={run.cancelStop}>{WORDS.stopCancel}</Button>
        <Button
          disabled={waiting}
          leftSection={<IconPlayerStop size={16} aria-hidden="true" />}
          onClick={run.confirmStop}
        >
          {WORDS.stopConfirm}
        </Button>
      </div>
    </Modal>
  )
}
