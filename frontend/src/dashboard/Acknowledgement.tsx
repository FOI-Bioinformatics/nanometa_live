import { ActionIcon, Button } from '@mantine/core'
import { IconX } from '@tabler/icons-react'
import { useEffect, useRef } from 'react'

import type { AckStateView, AcknowledgeRequest } from '../api/client'
import { page } from '../run/context'
import { OWN_WORDS as RUN_WORDS } from '../run/words'
import { configLevelStyle, runLevelStyle } from '../theme/tone'
import { useAcknowledge, type AckNotice } from './acknowledge'
import { OWN_WORDS } from './words'

/**
 * What an alert states of its acknowledgement (when and at how many reads,
 * and the reads now when they grew since; or that this could not be read),
 * and its button. Both are the server's: the text as sent, in the colour of
 * the text around it, and the button with the label sent, while the server
 * offers one. At most one element for each and no wrapper: the page holds up
 * to 30 cards within its element budget (DASH-56). `request` is what the
 * control was drawn from: the results folder, the entry and the reads of one
 * answer. Outside the shell's provider (the catalogue) only the text is
 * drawn. A pressed button that goes leaves the focus to the text, and one
 * that was disabled meanwhile has it again, without scrolling the page and
 * only when the operator pressed and went nowhere else while waiting.
 */
export function Acknowledgement({ state, request, lead = '', describedBy, className }: {
  state: AckStateView
  request: AcknowledgeRequest
  /** A sentence of the server's that stands before the text, also without one. */
  lead?: string
  /** The element that names the organism: the buttons of all cards read alike. */
  describedBy: string
  className: string
}) {
  const actions = useAcknowledge()
  const pending = actions?.pending ?? false
  const pressed = useRef(false)
  const textRef = useRef<HTMLParagraphElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!pressed.current) return
    if (pending) {
      const elsewhere = (event: Event) => {
        if (event.target !== buttonRef.current) pressed.current = false
      }
      const types = ['focusin', 'pointerdown']
      for (const type of types) document.addEventListener(type, elsewhere, true)
      return () => {
        for (const type of types) document.removeEventListener(type, elsewhere, true)
      }
    }
    pressed.current = false
    // The focus is moved only when the disabled or removed button lost it.
    if (document.activeElement === null || document.activeElement === document.body) {
      (buttonRef.current ?? textRef.current)?.focus({ preventScroll: true })
    }
  }, [pending])
  const text = [lead, state.text ?? ''].filter((t) => t !== '').join(' ')
  return (
    <>
      {text !== '' ? <p ref={textRef} tabIndex={-1} className={`${className}-text`}>{text}</p> : null}
      {actions !== null && state.can && state.button !== null ? (
        <button
          ref={buttonRef}
          type="button"
          className={`nm-report-control-button ${className}`}
          aria-describedby={describedBy}
          disabled={pending}
          onClick={() => {
            pressed.current = true
            actions.send(request)
          }}
        >
          {state.button}
        </button>
      ) : null}
    </>
  )
}

/**
 * How many of the verdict's alerts are acknowledged, on a line of its own
 * beside the verdict and in the plain text colour: it is not part of the
 * verdict and changes none of its words. It comes with the verdict's answer,
 * so the "Not current" mark of the banner or strip directly above covers it.
 * Null: nothing to state.
 */
export function AcknowledgementLine({ text }: { text: string | null }) {
  return text === null ? null : <p className="nm-ack-line">{text}</p>
}

function NoticeBox({ notice, onDismiss }: { notice: AckNotice; onDismiss: () => void }) {
  // An acknowledgement is plain with its check: green is reserved for an earned ALL CLEAR.
  const style = notice.kind === 'recorded'
    ? configLevelStyle('success')
    : runLevelStyle(notice.kind === 'refused' ? 'warning' : 'danger')
  return (
    <div className="nm-run-notice" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-run-notice-icon" />
      <div className="nm-run-notice-body">
        {notice.kind === 'refused' ? <strong>{notice.title}</strong> : null}
        <span className="nm-run-message">
          {notice.kind === 'recorded' ? notice.sentence
            : notice.kind === 'refused' ? notice.detail
              : notice.kind === 'denied' ? notice.sentence ?? RUN_WORDS.deniedFallback : OWN_WORDS.acknowledgeFailed}
        </span>
        {notice.kind === 'denied' && notice.reload ? (
          <Button size="xs" variant="default" onClick={() => page.reload()}>{RUN_WORDS.reload}</Button>
        ) : null}
      </div>
      <ActionIcon variant="subtle" size="sm" aria-label={RUN_WORDS.dismiss} onClick={onDismiss}>
        <IconX size={14} aria-hidden="true" />
      </ActionIcon>
    </div>
  )
}

/**
 * The answer to an acknowledgement, in two live regions: polite for one that
 * was recorded, assertive for a refusal, a 403 or a request without an
 * answer. Drawn beside the other notices over the foot of the window, on every page
 * and whatever became of the card, and in the Pathogen Report dialog, which
 * hides the page from assistive technology: the one of the two that is in
 * use holds the notice.
 */
export function AcknowledgeNotices({ place }: { place: 'page' | 'report' }) {
  const actions = useAcknowledge()
  if (actions === null || (place === 'report') !== actions.inReport) return null
  const { notice, dismiss } = actions
  const box = notice === null ? null : <NoticeBox notice={notice} onDismiss={dismiss} />
  const recorded = notice?.kind === 'recorded'
  return (
    <div className="nm-run-notices nm-ack-notices">
      <div role="status" aria-live="polite" aria-label={OWN_WORDS.acknowledgeNotices}>{recorded ? box : null}</div>
      <div role="alert" aria-live="assertive" aria-label={OWN_WORDS.acknowledgeNotices}>{recorded ? null : box}</div>
    </div>
  )
}
