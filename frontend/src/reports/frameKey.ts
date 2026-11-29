import type { ReportsResponse } from '../api/client'

/** What identifies a response's content for the embedded report: the
 * results folder it describes and the epoch of the hub snapshot. */
export const reportsFrameKey = (d: Pick<ReportsResponse, 'results_dir' | 'epoch'>) => `${d.results_dir}\n${d.epoch}`
