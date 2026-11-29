import { IconClipboardData, IconExternalLink, IconFileText } from '@tabler/icons-react'
import { useId } from 'react'

import type { components } from '../api/schema'
import { OWN_WORDS, WORDS } from './words'

type Report = components['schemas']['PipelineReportView']

/** A report can be opened only through the URL the API sends for it. */
const served = (r: Report): r is Report & { url: string } => r.produced && r.url !== null

function ReportItem({ report: r }: { report: Report }) {
  const labelId = useId()
  const openId = useId()
  return (
    <li className="nm-rep-report">
      <div>
        <strong id={labelId}>{r.label}</strong>
        <p className="nm-rep-detail">{r.description}</p>
      </div>
      {served(r) ? (
        <a
          id={openId}
          className="nm-rep-open"
          href={r.url}
          target="_blank"
          rel="noopener noreferrer"
          aria-labelledby={`${openId} ${labelId}`}
        >
          <IconExternalLink size={14} aria-hidden="true" />
          {WORDS.open}
        </a>
      ) : (
        <span className="nm-rep-badge">{r.label_not_produced}</span>
      )}
    </li>
  )
}

/**
 * The pipeline reports of the run, in the order sent. A report that exists
 * opens in a new tab through the URL the API sends (the server serves it
 * sandboxed); one that was not produced says so in the API's words and
 * offers no link. With none produced, the API's note says when they appear.
 */
export function PipelineReportsCard({ reports, note }: { reports: readonly Report[]; note: string }) {
  const headingId = useId()
  return (
    <section aria-labelledby={headingId} className="nm-rep-card">
      <h2 id={headingId} className="nm-rep-heading">
        <IconFileText size={18} aria-hidden="true" />
        <span>{WORDS.pipelineReports}</span>
      </h2>
      <div className="nm-rep-body">
        <ul className="nm-rep-list nm-rep-reports">
          {reports.map((r) => <ReportItem key={r.key} report={r} />)}
        </ul>
        {note ? <p className="nm-rep-note">{note}</p> : null}
      </div>
    </section>
  )
}

/**
 * The MultiQC report embedded in the page when the API names it, from the
 * URL it sends. The frame is sandboxed with scripts and nothing else: the
 * report's own charts run, but it runs in a unique origin, so it cannot
 * reach this page or call the API, and it opens no window and submits no
 * form. The same report opens in a new tab from the link beside the title.
 *
 * The frame's URL is the same for every results folder, so a frame that is
 * only re-rendered keeps the document it loaded. `frameKey` names the
 * document (its results folder and the file's content stamp); a new one
 * gives a new frame, which loads the report again, so the previous run's
 * MultiQC never stays beside this run's listing, and a change elsewhere in
 * the results leaves the frame, and the reader's place in it, as it was.
 */
export function MultiqcEmbed({ reports, multiqcKey, frameKey }: {
  reports: readonly Report[]
  multiqcKey: string | null
  frameKey: string
}) {
  const headingId = useId()
  const report = multiqcKey === null ? undefined : reports.find((r) => r.key === multiqcKey)
  if (report === undefined || !served(report)) return null
  return (
    <section aria-labelledby={headingId} className="nm-rep-card">
      <div className="nm-rep-heading-row">
        <h2 id={headingId} className="nm-rep-heading">
          <IconClipboardData size={18} aria-hidden="true" />
          <span>{WORDS.multiqc}</span>
        </h2>
        <a className="nm-rep-open" href={report.url} target="_blank" rel="noopener noreferrer">
          <IconExternalLink size={14} aria-hidden="true" />
          {OWN_WORDS.openInNewTab}
        </a>
      </div>
      <iframe key={frameKey} className="nm-rep-frame" src={report.url} sandbox="allow-scripts" title={report.label} />
    </section>
  )
}
