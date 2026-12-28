import './qc.css'

import { VisuallyHidden } from '@mantine/core'
import { IconDownload } from '@tabler/icons-react'
import { Link } from '@tanstack/react-router'
import { useId } from 'react'

import { API_BASE, ApiError, type QcResponse } from '../api/client'
import { useConnection } from '../api/connection'
import { useQc } from '../api/queries'
import { staleWords } from '../components/format'
import { QueryFrame } from '../components/QueryFrame'
import { useServerNow } from '../components/serverClock'
import { useSelectedSample } from '../shell/useSelectedSample'
import { qcStateStyle } from '../theme/tone'
import { Guidance } from './Guidance'
import { QcCharts } from './QcCharts'
import { QcHelp } from './QcHelp'
import { QcSampleBreakdown } from './QcSampleTable'
import { QualityCards } from './QualityCards'
import { StageStrip } from './StageStrip'
import { TechnicalStats } from './TechnicalStats'
import { OWN_WORDS, WORDS } from './words'

type View = QcResponse['view']

/**
 * A view that is not "ok", in its own words: the title and the message as
 * the API sent them, in the tone and with the icon of its state
 * (qcStateStyle); a failed read is also an alert.
 */
export function QcStateNotice({ state, title, message }: { state: Exclude<View['state'], 'ok'>; title: string; message: string }) {
  const s = qcStateStyle(state)
  return (
    <p
      className="nm-qc-notice"
      data-view-state={state}
      data-tone={s.tone}
      role={state === 'error' ? 'alert' : undefined}
      style={{ background: s.bg, color: s.fg, borderColor: s.border }}
    >
      <s.Icon size={18} aria-hidden="true" style={{ flex: 'none' }} />
      <span><strong>{title}</strong> {message}</span>
    </p>
  )
}

/**
 * The parts of the selected sample's view, in the order of the current
 * interface: the stage strip, the guidance banner and the two cards under
 * their heading (or the view's own words when it is not "ok").
 */
export function QcLoaded({ view, serverNow }: { view: View; serverNow: number | null }) {
  return (
    <>
      <div data-qc-part="strip"><StageStrip stage={view.stage} serverNow={serverNow} /></div>
      <div data-qc-part="guidance"><Guidance guidance={view.guidance} /></div>
      <div data-qc-part="cards">
        {view.state === 'ok' ? <QualityCards view={view} /> : <QcStateNotice state={view.state} title={view.title} message={view.message} />}
      </div>
    </>
  )
}

/**
 * The CSV of the selected sample's view (the page's numbers, C10), or of All
 * Samples: a plain link to the export route, so the browser makes the request
 * and the server names the file. The server answers every state with a file
 * that says why it holds no numbers.
 */
function qcExportHref(sample: string | null): string {
  return `${API_BASE}${sample === null ? '/qc/export' : `/samples/${encodeURIComponent(sample)}/qc/export`}`
}

/**
 * While the view shown is not current (the connection is lost, or its last
 * refetch failed), the link would download what the server holds now, not
 * what the page shows: it is then disabled, as the Organisms export is, and
 * carries the stale words as its title and description.
 */
function ExportLink({ href, staleSince }: { href: string; staleSince: number | null }) {
  const reasonId = useId()
  if (staleSince !== null) {
    const reason = staleWords(staleSince)
    return (
      <div className="nm-qc-export">
        <button type="button" className="nm-qc-export-off" aria-disabled="true" aria-describedby={reasonId} title={reason}>
          <IconDownload size={16} aria-hidden="true" />
          {WORDS.exportReport}
        </button>
        <VisuallyHidden id={reasonId}>{reason}</VisuallyHidden>
      </div>
    )
  }
  return (
    <div className="nm-qc-export">
      <a href={href} download>
        <IconDownload size={16} aria-hidden="true" />
        {WORDS.exportReport}
      </a>
    </div>
  )
}

/**
 * The Export QC Report link of the selected sample's view, disabled while
 * that view is not current (as QueryFrame decides it: data shown while the
 * connection is lost or after a failed refetch). `hrefOf` names the file
 * (qcExportHref; the catalogue's examples link to a blank page).
 */
export function QcExport({ sample, hrefOf = qcExportHref }: { sample: string | null; hrefOf?: (sample: string | null) => string }) {
  const query = useQc(sample ?? undefined)
  const connection = useConnection()
  const staleSince = query.data !== undefined && (connection === 'lost' || query.isError) ? query.dataUpdatedAt : null
  return <ExportLink href={hrefOf(sample)} staleSince={staleSince} />
}

export function UnknownSample({ detail }: { detail: string | null }) {
  return (
    <div className="nm-qc-unknown">
      <p>{detail ?? OWN_WORDS.unknownSample}</p>
      <Link to="/qc" search={(prev) => ({ ...prev, sample: undefined })}>{OWN_WORDS.showAllSamples}</Link>
    </div>
  )
}

/**
 * The Quality Control page of the selected sample (the root search
 * parameter `sample`; absent means All Samples). Each sample has its own
 * query, so a new sample starts from the skeleton, never from the previous
 * sample's view. The Sample Breakdown and the charts cover the whole run:
 * they have queries of their own and stay while the sample changes. The
 * technical statistics are the selected view's again, read from the same
 * query once it has data, so a failed or loading view is stated once. The help card is static and is
 * drawn in every state. The page's sections without its visually hidden
 * h1 (the catalogue draws them under its own h1); `exportHref` as QcExport's
 * `hrefOf`, `exportPlots` as QcCharts'.
 */
export function QcPageBody({ exportHref, exportPlots = true }: { exportHref?: (sample: string | null) => string; exportPlots?: boolean }) {
  const [sample] = useSelectedSample()
  const query = useQc(sample ?? undefined)
  const serverNow = useServerNow()
  const error = query.error
  const unknown = query.data === undefined && error instanceof ApiError && error.status === 404
  return (
    <>
      {unknown ? (
        <UnknownSample detail={error.detail} />
      ) : (
        <>
          <QueryFrame query={query} errorText={OWN_WORDS.qcError}>
            {(data) => <QcLoaded view={data.view} serverNow={serverNow} />}
          </QueryFrame>
          <div data-qc-part="export"><QcExport sample={sample} hrefOf={exportHref} /></div>
        </>
      )}
      <div data-qc-part="table"><QcSampleBreakdown /></div>
      <div data-qc-part="charts"><QcCharts exportPlots={exportPlots} /></div>
      {/* Drawn only once the view has data: its loading and failed states are the first frame's, said once. */}
      {query.data === undefined ? null : (
        <div data-qc-part="technical">
          <QueryFrame query={query} errorText={OWN_WORDS.qcError} retry={false}>
            {(data) => <TechnicalStats lines={data.view.technical} />}
          </QueryFrame>
        </div>
      )}
      <div data-qc-part="help"><QcHelp /></div>
    </>
  )
}

/** The Quality Control page: its h1 and its sections. */
export function QcPage() {
  return (
    <div className="nm-qc-page">
      <VisuallyHidden><h1>{WORDS.page}</h1></VisuallyHidden>
      <QcPageBody />
    </div>
  )
}
