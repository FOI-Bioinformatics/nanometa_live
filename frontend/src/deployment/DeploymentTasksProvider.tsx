import { useMemo, useState, type ReactNode } from 'react'

import type { DeploymentExportRequest, DeploymentVerifyRequest, JobView } from '../api/client'
import {
  DeploymentTasksContext, IMPORT_REFRESH, useDeploymentJob, type DeploymentJob, type DeploymentTasks,
} from './tasksContext'

/**
 * Holds the Deployment page's jobs (export, verification, import) for every page, as the Preparation
 * page's are held (PreparationTasksProvider): a navigation away from the
 * Deployment page unmounts the page, not the export it follows nor the
 * request it was started with, so returning shows its progress, Cancel and
 * outcome, and a confirmation resends exactly that request. A reload starts
 * empty; the page then takes up a running export from GET /jobs
 * (useAdoptRunningJobs), whose request is not known here.
 */
export function DeploymentTasksProvider({ children }: { children: ReactNode }) {
  const job = useDeploymentJob()
  const verification = useDeploymentJob()
  const [verifySent, sendVerify] = useState<DeploymentVerifyRequest | null>(null)
  const importJob = useDeploymentJob(IMPORT_REFRESH)
  const [sent, setSent] = useState<DeploymentExportRequest | null>(null)
  const [offered, setOffered] = useState(false)
  // A job taken up from GET /jobs was started with a request this tab does not know.
  const exportJob = useMemo<DeploymentJob>(() => ({
    ...job,
    adopt: (taken: JobView) => {
      setSent(null)
      setOffered(false)
      job.adopt(taken)
    },
  }), [job])
  const verifyJob = useMemo<DeploymentJob>(() => ({
    ...verification,
    adopt: (taken: JobView) => {
      sendVerify(null)
      verification.adopt(taken)
    },
  }), [verification])
  const value = useMemo<DeploymentTasks>(() => ({
    exportJob,
    exportRequest: {
      sent,
      offered,
      send: (request) => { setSent(request); setOffered(false) },
      offer: () => setOffered(true),
    },
    verifyJob,
    verifySent,
    sendVerify,
    importJob,
  }), [exportJob, sent, offered, verifyJob, verifySent, importJob])
  return <DeploymentTasksContext.Provider value={value}>{children}</DeploymentTasksContext.Provider>
}
