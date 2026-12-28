import type { ReportsResponse } from '../api/client'

type View = NonNullable<ReportsResponse['view']>

/** What identifies the embedded report's document: the results folder the
 * response describes and the MultiQC file's content stamp, which the server
 * takes from the file (its mtime, size and inode). Not the epoch: it moves
 * on every results change and does not follow `multiqc/`, so keyed on it the
 * frame downloaded the report again on each change and kept the previous
 * document after MultiQC rewrote it. */
export const reportsFrameKey = (resultsDir: string, view: View) => {
  const report = view.pipeline_reports.find((r) => r.key === view.multiqc_key)
  return `${resultsDir}\n${report?.content_stamp ?? ''}`
}
