import { useQueryClient } from '@tanstack/react-query'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

import { api, type JobsResponse, type OnDemandJobAnswer, type OnDemandRequest } from '../api/client'
import { keys } from '../api/queries'
import { useFollowedJob } from '../watchlist/jobs'
import {
  runningValidation, ValidateOpener, ValidationTasksContext, VALIDATION_REFRESH,
  type ValidateTarget, type ValidationTasks,
} from './validationTasks'

/**
 * Holds the on-demand validation for every page, as the Deployment page's
 * jobs are held (DeploymentTasksProvider), and which organism its dialog is
 * open for. One validation runs at a time per installation, so there is one
 * job. A reload starts empty; the Organisms page then takes up the one that
 * runs from GET /jobs. Each job is taken up at most once, so that a list read
 * before a validation ended does not bring one back that was let go.
 */
export function ValidationTasksProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const job = useFollowedJob<OnDemandJobAnswer>(VALIDATION_REFRESH)
  const [organism, setOrganism] = useState<string | null>(null)
  const [target, setTarget] = useState<ValidateTarget | null>(null)
  const [place, setPlace] = useState<'dialog' | 'page'>('page')
  const known = useRef(new Set<string>())

  const { running, pending, adopt, clear, start: send } = job
  // Read when a control is used, so that `open` and `close` stay the same
  // functions while the validation makes progress.
  const latest = useRef({ job, place })
  useEffect(() => {
    latest.current = { job, place }
  })

  const open = useCallback((chosen: ValidateTarget) => {
    latest.current.job.dismiss()
    setPlace(latest.current.job.running ? 'dialog' : 'page')
    setTarget(chosen)
  }, [])
  const close = useCallback(() => {
    // The outcome the dialog has stated is not stated again on the page.
    if (latest.current.place === 'dialog' && latest.current.job.ended) latest.current.job.clear()
    setPlace('page')
    setTarget(null)
  }, [])

  const start = useCallback(async (chosen: ValidateTarget, request: OnDemandRequest) => {
    const answer = await send(() => api.organismValidate(chosen.taxid, request))
    if (answer?.status === 202) {
      known.current.add((answer.body as { job: { id: string } }).job.id)
      setOrganism(chosen.name)
      setPlace('dialog')
      return
    }
    // A refusal says that the offer is behind what runs; without an answer
    // the validation may have started, which the list of jobs shows.
    void client.invalidateQueries({ queryKey: keys.validationOffer })
    void client.invalidateQueries({ queryKey: keys.jobs })
  }, [send, client])

  const takeUp = useCallback((jobs: JobsResponse | undefined) => {
    const found = runningValidation(jobs)
    if (found === undefined || running || pending !== null || known.current.has(found.id)) return
    known.current.add(found.id)
    setOrganism(null)
    if (target !== null) setPlace('dialog')
    adopt(found)
    // It names the organism, which the job does not.
    void client.invalidateQueries({ queryKey: keys.validationOffer })
  }, [running, pending, target, adopt, client])

  const value = useMemo<ValidationTasks>(
    // The page left while a request waited has no dialog to state it.
    () => ({ job, organism, target, place: target === null ? 'page' : place, close, start, takeUp, letGo: clear }),
    [job, organism, target, place, close, start, takeUp, clear],
  )
  return (
    <ValidateOpener.Provider value={open}>
      <ValidationTasksContext.Provider value={value}>{children}</ValidationTasksContext.Provider>
    </ValidateOpener.Provider>
  )
}
