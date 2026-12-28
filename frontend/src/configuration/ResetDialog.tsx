import { Button, Modal } from '@mantine/core'
import { IconAlertTriangle, IconArrowBackUp } from '@tabler/icons-react'

import { WORDS } from './words'

export interface ResetDialogProps {
  opened: boolean
  /** True while the reset this dialog sent is unanswered: both buttons wait and the dialog stays open. */
  waiting: boolean
  onConfirm: () => void
  onClose: () => void
}

/**
 * The Reset confirmation, in Dash's words (reset-config-modal). Nothing is
 * reset before Reset to Defaults is pressed. What a reset keeps (this
 * session's identity, the derived results folder, a run's folders) and what
 * it says afterwards are Python's.
 */
export function ResetDialog({ opened, waiting, onConfirm, onClose }: ResetDialogProps) {
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      centered
      withCloseButton={false}
      closeOnClickOutside={!waiting}
      closeOnEscape={!waiting}
      title={(
        <span className="nm-config-dialog-title">
          <IconAlertTriangle size={20} aria-hidden="true" />
          {WORDS.resetQuestion}
        </span>
      )}
    >
      <p className="nm-config-dialog-text">{WORDS.resetWarning}</p>
      <p className="nm-config-help">{WORDS.resetPresets}</p>
      <div className="nm-config-dialog-actions">
        <Button variant="default" disabled={waiting} onClick={onClose}>{WORDS.resetCancel}</Button>
        <Button disabled={waiting} loading={waiting} leftSection={<IconArrowBackUp size={16} aria-hidden="true" />}
          onClick={onConfirm}>
          {WORDS.resetConfirm}
        </Button>
      </div>
    </Modal>
  )
}
