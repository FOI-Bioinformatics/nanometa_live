import { Button, Modal, Radio } from '@mantine/core'
import { useEffect, useRef, useState, type ReactNode } from 'react'

import type { OnDemandRequest, OnDemandView } from '../api/client'
import { useJobs, useValidationOffer } from '../api/queries'
import { SAMPLE_WORDS } from '../components/sampleWords'
import { formatCount } from '../components/format'
import { errorText } from '../watchlist/jobs'
import { Box, OutcomeBox, RequestBox } from './ValidationNotices'
import { useOutcome, useRunningOrganism } from './validationOutcome'
import { runningValidation, targetKey, useValidationTasks, type ValidateTarget, type ValidationTasks } from './validationTasks'
import { OWN_WORDS, WORDS } from './words'

type Method = OnDemandRequest['method']

/**
 * The on-demand validation of the Organisms page: its dialog, opened by a
 * card's Validate, and the taking up of a validation that a reload or another
 * tab left running (GET /jobs, which the job events read again). Nothing of
 * the dialog is mounted while it is closed. Leaving the page closes it; the
 * validation is the shell's and goes on.
 */
export function OrganismValidation() {
  const tasks = useValidationTasks()
  return tasks === null ? null : <Validation tasks={tasks} />
}

function Validation({ tasks }: { tasks: ValidationTasks }) {
  const jobs = useJobs(true)
  const { target, takeUp, close, job } = tasks
  useEffect(() => takeUp(jobs.data), [takeUp, jobs.data])
  useEffect(() => close, [close])

  // The focus goes back to the button of the card that was pressed. Mantine
  // gives it to the element that had it; a card drawn anew meanwhile (its
  // result arrived) has another one, found by what it validates.
  const pressed = useRef<string | null>(null)
  const open = target !== null
  useEffect(() => {
    if (open) {
      pressed.current = targetKey(target)
      return
    }
    if (pressed.current === null) return
    const selector = `[data-validate="${CSS.escape(pressed.current)}"]`
    pressed.current = null
    const timer = setTimeout(() => {
      if (document.activeElement !== null && document.activeElement !== document.body) return
      document.querySelector<HTMLElement>(selector)?.focus({ preventScroll: true })
    }, 50)
    return () => clearTimeout(timer)
  }, [open, target])

  const waiting = job.pending !== null
  return (
    <Modal
      opened={open}
      onClose={() => { if (!waiting) close() }}
      title={WORDS.validateTitle}
      centered
      size="lg"
      withCloseButton={false}
      closeOnClickOutside={false}
      closeOnEscape={!waiting}
    >
      {target !== null ? (
        <DialogBody key={targetKey(target)} target={target} tasks={tasks}
          elsewhere={jobs.data !== undefined && runningValidation(jobs.data) === undefined} />
      ) : null}
    </Modal>
  )
}

/**
 * The dialog for one organism. While the validation this page follows runs
 * (one at a time, whichever organism it is for), it names that one, with its
 * progress and Cancel; otherwise it offers the methods and Start, or states
 * the server's reason why none is possible now, or that another process runs
 * one (`elsewhere`: the server's jobs hold none), which cannot be cancelled
 * here. The outcome of one that ran in this dialog stays until it is closed.
 * Every sentence about the run, the organism and the outcome is the server's.
 */
function DialogBody({ target, tasks, elsewhere }: { target: ValidateTarget; tasks: ValidationTasks; elsewhere: boolean }) {
  const offer = useValidationOffer(true)
  const [chosen, setChosen] = useState<Method | null>(null)
  const [cancelled, setCancelled] = useState<string | null>(null)
  // The server's first method unless another is chosen.
  const method = chosen ?? offer.data?.methods[0]?.value ?? null
  const { job } = tasks
  const inHere = tasks.place === 'dialog'
  const running = inHere && job.running
  const organism = useRunningOrganism(tasks)
  const outcome = useOutcome(tasks)
  const shown = inHere ? outcome : null
  const starting = job.pending === 'start'
  const cancelling = cancelled !== null && cancelled === job.jobId && job.notice === null

  // The dialog opens with the focus on Close, so that Enter neither starts
  // nor cancels a validation. When Start gives way to Cancel, or back, the
  // focus that the removed button held moves to Close as well (the keys of
  // the two keep React from making one button of them, which would put the
  // focus of Start on Cancel).
  const closeRef = useRef<HTMLButtonElement>(null)
  const settled = job.pending === null
  useEffect(() => {
    if (!settled) return
    if (document.activeElement === null || document.activeElement === document.body) closeRef.current?.focus({ preventScroll: true })
  }, [running, settled])

  // After a validation ended, an offer read while it ran says that it runs
  // until the one asked for at its end arrives; and no new one is offered
  // before the outcome of the one that ended here is stated.
  const reading = offer.data === undefined || (job.ended && offer.isFetching && offer.data.running !== null)
    || (inHere && job.ended && outcome === null)
  const possible = !running && !reading && offer.data?.available === true && method !== null
  return (
    <div className="nm-org-validate">
      <div>
        <h3 className="nm-org-validate-name">{target.name}</h3>
        <p className="nm-org-validate-facts">
          <span>{WORDS.validateTaxid(target.taxid)}</span>
          <span>{WORDS.validateReads(formatCount(target.reads))}</span>
          <span>{WORDS.validateSample(target.sample ?? SAMPLE_WORDS.all)}</span>
        </p>
      </div>
      {!running && offer.data !== undefined ? (
        <Radio.Group label={WORDS.validateMethod} value={method} onChange={(value) => setChosen(value as Method)}>
          <div className="nm-org-validate-methods">
            {offer.data.methods.map((m) => (
              <Radio key={m.value} value={m.value} label={m.label} description={m.detail} disabled={!possible || starting}
                classNames={{ description: 'nm-org-validate-method' }} />
            ))}
          </div>
        </Radio.Group>
      ) : null}
      <div className="nm-org-validate-notices">
        <div role="status" aria-live="polite" aria-label={WORDS.validateTitle}>
          {running ? (
            <Box level="info" text={organism === null ? WORDS.validateRunningUnnamed : WORDS.validateRunning(organism)}>
              <span className="nm-run-message">
                {cancelling ? WORDS.validateCancelling : job.job.data?.progress_text}
              </span>
            </Box>
          ) : starting ? <p>{WORDS.validateStarting}</p> : (
            <>
              {shown?.urgent === false ? <OutcomeBox outcome={shown} /> : null}
              {possible && offer.data?.note != null ? <p>{offer.data.note}</p> : null}
              {possible && shown === null && job.notice === null ? <p>{WORDS.validateReady}</p> : null}
              {!reading && offer.data !== undefined ? <Reason offer={offer.data} elsewhere={elsewhere} refused={refusedWith(job.notice)} /> : null}
            </>
          )}
        </div>
        <div role="alert" aria-live="assertive" aria-label={WORDS.validateTitle}>
          {job.notice !== null ? <RequestBox notice={job.notice} /> : null}
          {shown?.urgent === true ? <OutcomeBox outcome={shown} /> : null}
          {offer.data === undefined && offer.isError ? (
            <Box level="warning" text={errorText(offer.error, OWN_WORDS.validateOfferError)}>
              <Button size="xs" variant="default" onClick={() => void offer.refetch()}>{OWN_WORDS.validateTryAgain}</Button>
            </Box>
          ) : null}
        </div>
      </div>
      {reading && !running && !offer.isError ? <div data-offer="reading" aria-busy="true" /> : null}
      {running ? <p className="nm-org-validate-leaves">{WORDS.validateLeaves}</p> : null}
      <div className="nm-org-validate-actions">
        {running ? (
          <Button key="cancel" variant="default" disabled={!settled || cancelling}
            onClick={() => {
              setCancelled(job.jobId)
              void job.cancel()
            }}>
            {WORDS.validateCancel}
          </Button>
        ) : (
          <Button key="start" disabled={!possible || starting}
            onClick={() => {
              if (method === null) return
              void tasks.start(target, {
                sample: target.sample, method, ...(target.entryId === undefined ? {} : { entry_id: target.entryId }),
              })
            }}>
            {WORDS.validateStart}
          </Button>
        )}
        <Button ref={closeRef} data-autofocus variant="default" disabled={!settled} onClick={tasks.close}>{WORDS.validateClose}</Button>
      </div>
    </div>
  )
}

function refusedWith(notice: ValidationTasks['job']['notice']): string | null {
  return notice?.kind === 'refusal' ? notice.detail : null
}

/** Why a validation is not possible now (not twice: a refusal states the same), and that one which another process runs cannot be cancelled here. */
function Reason({ offer, elsewhere, refused }: { offer: OnDemandView; elsewhere: boolean; refused: string | null }): ReactNode {
  if (offer.available || offer.reason === null) return null
  return (
    <>
      {offer.reason !== refused ? <Box level="info" text={offer.reason} /> : null}
      {offer.running !== null && elsewhere ? <p>{OWN_WORDS.validateNotHere}</p> : null}
    </>
  )
}
