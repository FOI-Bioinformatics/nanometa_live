import { Button, Modal } from '@mantine/core'
import { IconAlertTriangle, IconToggleLeft } from '@tabler/icons-react'

import { WORDS } from './words'

export interface DisableAllDialogProps {
  /** Python's sentence: how many switched-on organisms stop being screened. */
  sentence: string
  /** True while the change this dialog sent is unanswered: both buttons wait. */
  waiting: boolean
  onConfirm: () => void
  onClose: () => void
}

/**
 * Disable All's confirmation (ruling K of plan 4d, Task 10). Disable All
 * switches off every entry, whatever the search shows, so it is not sent
 * before the operator has read how many organisms stop being screened.
 * Enable All asks nothing: it stops nothing being screened.
 */
export function DisableAllDialog({ sentence, waiting, onConfirm, onClose }: DisableAllDialogProps) {
  return (
    <Modal opened onClose={onClose} centered withCloseButton={false} closeOnClickOutside={!waiting} closeOnEscape={!waiting}
      title={(
        <span className="nm-wl-dialog-title">
          <IconAlertTriangle size={20} aria-hidden="true" />
          {WORDS.disableAll}
        </span>
      )}>
      <p className="nm-wl-dialog-text">{sentence}</p>
      <div className="nm-wl-dialog-actions">
        <Button variant="default" disabled={waiting} onClick={onClose}>{WORDS.cancel}</Button>
        <Button disabled={waiting} loading={waiting} leftSection={<IconToggleLeft size={16} aria-hidden="true" />}
          onClick={onConfirm}>
          {WORDS.disableAll}
        </Button>
      </div>
    </Modal>
  )
}
