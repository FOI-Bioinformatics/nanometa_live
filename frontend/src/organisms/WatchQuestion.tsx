import { Button, Modal } from '@mantine/core'
import { IconAlertTriangle } from '@tabler/icons-react'

import { WORDS } from './words'

export interface WatchQuestionProps {
  /** Python's title and sentence: the organism, its reads and what ends. */
  title: string
  text: string
  onKeep: () => void
  onSwitchOff: () => void
}

/**
 * Asked before a star switches off an organism with a present alert. The
 * focus opens on "Keep watching", which Escape and a click outside mean too;
 * the provider gives it back to the star.
 */
export function WatchQuestion({ title, text, onKeep, onSwitchOff }: WatchQuestionProps) {
  return (
    <Modal opened onClose={onKeep} centered withCloseButton={false} returnFocus={false}
      title={(
        <span className="nm-run-dialog-title">
          <IconAlertTriangle size={20} aria-hidden="true" />
          {title}
        </span>
      )}>
      <p className="nm-run-dialog-text">{text}</p>
      <div className="nm-run-dialog-actions">
        <Button data-autofocus onClick={onKeep}>{WORDS.keepWatching}</Button>
        <Button variant="default" onClick={onSwitchOff}>{WORDS.switchOff}</Button>
      </div>
    </Modal>
  )
}
