import { Button, Modal } from '@mantine/core'
import { IconAlertTriangle, IconTrash } from '@tabler/icons-react'

import type { WatchlistEntryView } from '../api/client'
import { WORDS } from './words'

export interface RemoveDialogProps {
  entry: WatchlistEntryView
  /** True while the removal this dialog sent is unanswered: both buttons wait. */
  waiting: boolean
  onConfirm: () => void
  onClose: () => void
}

/**
 * The Remove confirmation of a custom species, in Dash's words
 * (watchlist-remove-modal). Nothing is removed before Remove is pressed.
 */
export function RemoveDialog({ entry, waiting, onConfirm, onClose }: RemoveDialogProps) {
  return (
    <Modal opened onClose={onClose} centered withCloseButton={false} closeOnClickOutside={!waiting} closeOnEscape={!waiting}
      title={(
        <span className="nm-wl-dialog-title">
          <IconAlertTriangle size={20} aria-hidden="true" />
          {WORDS.removeModalTitle}
        </span>
      )}>
      <p className="nm-wl-dialog-text">{WORDS.removeLead}<strong>{entry.name}</strong>{WORDS.removeTail}</p>
      <p className="nm-wl-help">{WORDS.removeNote}</p>
      <div className="nm-wl-dialog-actions">
        <Button variant="default" disabled={waiting} onClick={onClose}>{WORDS.cancel}</Button>
        <Button disabled={waiting} loading={waiting} leftSection={<IconTrash size={16} aria-hidden="true" />} onClick={onConfirm}>
          {WORDS.remove}
        </Button>
      </div>
    </Modal>
  )
}
