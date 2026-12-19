import { Button, Modal } from '@mantine/core'
import { IconArchive, IconFolder, IconPlayerPlay } from '@tabler/icons-react'

import type { CollisionView } from '../api/client'
import { JOB_STYLES, runLevelStyle } from '../theme/tone'
import { useRunActions } from './context'
import { WORDS } from './words'

function Body({ view }: { view: CollisionView }) {
  const again = JOB_STYLES.described_again
  return (
    <>
      {/* Announced: the dialog stays open and its text changes under the reader. */}
      {view.notice !== null && (
        <p role="alert" className="nm-run-section" style={{ background: again.bg, borderColor: again.border, color: again.fg }}>
          <again.Icon size={16} aria-hidden="true" />
          <span>{view.notice}</span>
        </p>
      )}
      {view.sections.map((section) => {
        const t = runLevelStyle(section.level)
        return (
          <p key={section.heading} className="nm-run-section" style={{ background: t.bg, borderColor: t.border, color: t.fg }}>
            <t.Icon size={16} aria-hidden="true" />
            <span><strong>{section.heading}</strong> {section.sentence}</span>
          </p>
        )
      })}
      {/* The settings rows belong to the last section (the settings one), shown as sent. */}
      {view.settings_rows.length > 0 && (
        <ul className="nm-run-rows">
          {view.settings_rows.map((row) => <li key={row}>{row}</li>)}
        </ul>
      )}
      <p className="nm-run-dialog-text">
        <strong>{WORDS.collisionOutdir}</strong> <code className="nm-run-path">{view.outdir}</code>
      </p>
      <p className="nm-run-dialog-text">{WORDS.collisionFound}</p>
      <ul className="nm-run-chips">
        {view.found.map((name) => <li key={name} className="nm-badge">{`${name}/`}</li>)}
      </ul>
      <hr className="nm-run-rule" />
      <p className="nm-run-dialog-text"><strong>{WORDS.collisionQuestion}</strong></p>
      <ul className="nm-run-options">
        <li><strong>{WORDS.collisionArchive}</strong>{WORDS.optionSeparator}{view.archive_text}</li>
        {view.resume_text !== null && (
          <li><strong>{WORDS.collisionResume}</strong>{WORDS.optionSeparator}{view.resume_text}</li>
        )}
        <li><strong>{WORDS.collisionCancel}</strong>{WORDS.optionSeparator}{view.cancel_text}</li>
      </ul>
    </>
  )
}

/**
 * The dialog shown when the run's results folder already holds results
 * (POST /run/start answered 409 with a collision). Every sentence, section,
 * settings row and option text is the server's; the fixed labels are Dash's.
 * Continue is offered only when the server says it can be (`can_continue`).
 * A decision sends back the folder and the key of the description shown; an
 * answer that describes the folder again replaces it here.
 */
export function CollisionDialog() {
  const run = useRunActions()
  const view = run.collision
  const waiting = run.pending === 'decision'
  return (
    <Modal
      opened={view !== null}
      onClose={run.cancelCollision}
      centered
      withCloseButton={false}
      size="lg"
      closeOnClickOutside={false}
      closeOnEscape={!waiting}
      title={(
        <span className="nm-run-dialog-title">
          <IconFolder size={20} aria-hidden="true" />
          {WORDS.collisionTitle}
        </span>
      )}
    >
      {view !== null && <Body view={view} />}
      <div className="nm-run-dialog-actions">
        <Button variant="default" disabled={waiting} onClick={run.cancelCollision}>{WORDS.collisionCancel}</Button>
        {view?.can_continue === true && (
          <Button
            variant="default"
            disabled={waiting}
            leftSection={<IconPlayerPlay size={16} aria-hidden="true" />}
            onClick={() => run.decide('continue')}
          >
            {WORDS.collisionResume}
          </Button>
        )}
        <Button
          disabled={waiting}
          leftSection={<IconArchive size={16} aria-hidden="true" />}
          onClick={() => run.decide('archive')}
        >
          {WORDS.collisionArchive}
        </Button>
      </div>
    </Modal>
  )
}
