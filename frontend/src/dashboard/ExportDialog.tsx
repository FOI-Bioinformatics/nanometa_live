import { Button, Checkbox, Modal, TextInput } from '@mantine/core'
import { useQueryClient, type UseQueryResult } from '@tanstack/react-query'
import { IconDownload, IconFolderOpen } from '@tabler/icons-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'

import {
  api, ApiError, exportReportUrl, type ExportRefusal, type ExportStarted, type ExportStatus,
  type JobCancelRefusal, type JobView,
} from '../api/client'
import { isGone, keys, useExportDefaults, useExportStatus, useJob } from '../api/queries'
import { FolderDialog } from '../components/FolderDialog'
import { page } from '../run/context'
import { JOB_STYLES, runLevelStyle } from '../theme/tone'
import { useExportFollowContext } from './exportContext'
import { ExportFollowProvider } from './ExportFollowProvider'
import { OWN_WORDS, WORDS } from './words'

type Style = { bg: string; border: string; fg: string; Icon: (typeof JOB_STYLES)['done']['Icon'] }

/**
 * The answer of the last request this dialog sent, when it is not a job: a
 * refusal (409, with the server's title and sentence), a refused cancel (409,
 * the server's sentence), a denial (403, Reload offered when the server says
 * it can help) or a request that got no answer.
 */
type Notice =
  | { kind: 'refusal'; title: string; detail: string }
  | { kind: 'cancelRefused'; detail: string }
  | { kind: 'denied'; sentence: string | null; reload: boolean }
  | { kind: 'failed' }

/** Which request is in flight: Generate and Cancel wait until it is answered. */
type Pending = 'generate' | 'cancel' | null

/** The colour of a job's state; a cancelled export is information, not a failure. */
function jobStateStyle(state: JobView['state']): Style {
  switch (state) {
    case 'done':
      return JOB_STYLES.done
    case 'failed':
      return JOB_STYLES.failed
    case 'cancelled':
      return runLevelStyle('info')
    default:
      return JOB_STYLES.running
  }
}

function Box({ style, title, text, children }: { style: Style; title?: string; text: string; children?: ReactNode }) {
  return (
    <div className="nm-export-notice" style={{ background: style.bg, borderColor: style.border, color: style.fg }}>
      <style.Icon size={16} aria-hidden="true" className="nm-export-notice-icon" />
      <div className="nm-export-notice-body">
        {title !== undefined && <strong>{title}</strong>}
        <span className="nm-export-message">{text}</span>
        {children}
      </div>
    </div>
  )
}

function noticeBox(notice: Notice): ReactNode {
  switch (notice.kind) {
    case 'refusal':
      return <Box style={runLevelStyle('warning')} title={notice.title} text={notice.detail} />
    case 'cancelRefused':
      return <Box style={runLevelStyle('warning')} text={notice.detail} />
    case 'denied':
      return (
        <Box style={runLevelStyle('danger')} text={notice.sentence ?? OWN_WORDS.exportDenied}>
          {notice.reload && <Button size="xs" variant="default" onClick={() => page.reload()}>{OWN_WORDS.exportReload}</Button>}
        </Box>
      )
    case 'failed':
      return <Box style={runLevelStyle('danger')} text={OWN_WORDS.exportRequestFailed} />
  }
}

/** The server's sentence of a failed read, else the page's own words. */
function errorText(error: unknown, fallback: string): string {
  return error instanceof ApiError && error.detail !== null ? error.detail : fallback
}

/**
 * The export's end, as this machine reads it (GET /exports/{id}); the
 * download when a report.html is on disk. An export the server does not
 * know (404, after a restart) is stated with the server's sentence: its
 * outcome is unknown (F-M3).
 */
function outcomeBox(exportId: string, status: UseQueryResult<ExportStatus>): ReactNode {
  const data = status.data
  if (data === undefined) {
    if (!status.isError) return null
    const style = isGone(status.error) ? runLevelStyle('warning') : runLevelStyle('info')
    return <Box style={style} text={errorText(status.error, OWN_WORDS.exportStatusUnreadable)} />
  }
  return (
    <Box style={jobStateStyle(data.state)} text={data.sentence}>
      {data.report_available && (
        <Button
          component="a"
          href={exportReportUrl(exportId)}
          // As every other download link: WebKit on Linux saves an HTML
          // attachment only from a link that carries the attribute.
          download
          size="xs"
          variant="default"
          leftSection={<IconDownload size={16} aria-hidden="true" />}
        >
          {OWN_WORDS.downloadReport}
        </Button>
      )}
    </Box>
  )
}

/**
 * The Dashboard's Export Results control and its dialog (Dash's
 * report-export-modal): the destination folder (typed, or chosen with the
 * folder browser; the server's default, `<results>/reports`, when the dialog
 * opens), Include raw data files (on, as in Dash), and Generate Report, which
 * starts the export as a job (POST /exports). While the job runs the dialog
 * shows its progress text and Cancel asks the server to stop it (POST
 * /jobs/{id}/cancel); once it ended, the dialog states the export's sentence
 * (GET /exports/{id}, which names the folder written; the job's own outcome
 * does not) and offers the report.html download when the file is there. The
 * page decides nothing: every refusal and every sentence about the outcome
 * is the server's.
 */
export function DashboardExport() {
  // The shell holds the follow for every page; outside it (a page rendered
  // alone) the dialog holds its own.
  return useExportFollowContext() === null
    ? <ExportFollowProvider><ExportControl /></ExportFollowProvider>
    : <ExportControl />
}

function ExportControl() {
  const client = useQueryClient()
  const exportFollow = useExportFollowContext()
  if (exportFollow === null) throw new Error('ExportControl needs an ExportFollowProvider')
  const { followed, follow, markShown, dismiss, dismissed } = exportFollow
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState<string | null>(null)
  const [includeRaw, setIncludeRaw] = useState(true)
  const [browsing, setBrowsing] = useState(false)
  const [pending, setPending] = useState<Pending>(null)
  const [notice, setNotice] = useState<Notice | null>(null)

  // The folder browser is unmounted when it closes, so Mantine returns no
  // focus from it: the focus is put back on Browse, inside this dialog.
  const browseRef = useRef<HTMLButtonElement>(null)
  const wasBrowsing = useRef(false)
  useEffect(() => {
    if (wasBrowsing.current && !browsing) browseRef.current?.focus()
    wasBrowsing.current = browsing
  }, [browsing])

  const defaults = useExportDefaults(open)
  const job = useJob(followed?.jobId ?? null)
  // A job the server no longer keeps has ended; the export's own record says how.
  const ended = followed !== null && (isGone(job.error) || (job.data !== undefined && job.data.ended_at !== null))
  const running = followed !== null && !ended
  const status = useExportStatus(followed?.exportId ?? null, ended)
  const folder = typed ?? defaults.data?.folder ?? ''
  const awaitingDefault = typed === null && defaults.data === undefined && defaults.isFetching

  // The dialog has stated the export's end once its sentence (or the
  // server's refusal to give one) is on screen; only then may it be let go.
  const outcomeOnScreen = open && ended && (status.data !== undefined || status.isError)
  useEffect(() => {
    if (outcomeOnScreen && followed !== null && !followed.shown) markShown(followed.exportId)
  }, [outcomeOnScreen, followed, markShown])

  // The export the server says is running (GET /exports/defaults, read when
  // the dialog opens): an export this page lost (a reload) or did not start
  // (another tab). It is followed unless this page let it go, and only from
  // an answer read since the dialog opened, never from a cached one.
  const serverRunning = open && !defaults.isFetching ? defaults.data?.running ?? null : null
  useEffect(() => {
    if (serverRunning === null || running) return
    if (followed?.exportId === serverRunning.export_id || dismissed(serverRunning.export_id)) return
    follow(serverRunning.export_id, serverRunning.job_id)
  }, [serverRunning, running, followed, follow, dismissed])

  const openDialog = () => {
    // A running export is shown again, and an ended one whose end the
    // dialog has not stated yet; one whose end was stated is let go.
    if (followed !== null && ended && followed.shown) dismiss()
    if (!running) setNotice(null)
    setOpen(true)
  }
  const close = () => {
    if (pending !== null) return
    setBrowsing(false)
    setOpen(false)
  }
  // A busy refusal or a request without an answer may leave an export
  // running that this page does not follow: the defaults name it.
  const lookForRunningExport = () => void client.invalidateQueries({ queryKey: keys.exportDefaults })

  const generate = async () => {
    setPending('generate')
    setNotice(null)
    try {
      const { status: code, body } = await api.exportStart(folder, includeRaw)
      if (code === 409) {
        const refusal = body as ExportRefusal
        if (followed !== null) dismiss()
        setNotice({ kind: 'refusal', title: refusal.title, detail: refusal.detail })
        if (refusal.code === 'busy') lookForRunningExport()
        return
      }
      const answer = body as ExportStarted
      client.setQueryData(keys.job(answer.job.id), answer.job)
      // Its events may have come before this answer was handled; they found
      // no query to mark, so the record is read once more.
      void client.invalidateQueries({ queryKey: keys.job(answer.job.id) })
      if (followed !== null) dismiss()
      follow(answer.export_id, answer.job.id)
    } catch (error) {
      const denied = error instanceof ApiError && error.status === 403
      setNotice(denied
        ? { kind: 'denied', sentence: error.detail, reload: error.reload }
        : { kind: 'failed' })
      if (!denied) lookForRunningExport()
    } finally {
      setPending(null)
    }
  }

  const cancel = async () => {
    if (followed === null) return
    const { jobId } = followed
    setPending('cancel')
    setNotice(null)
    try {
      const { status: code, body } = await api.jobCancel(jobId)
      if (code === 409) setNotice({ kind: 'cancelRefused', detail: (body as JobCancelRefusal).detail })
      else client.setQueryData(keys.job(jobId), body as JobView)
      // The cancel takes effect at the export's next step; its record is read again.
      void client.invalidateQueries({ queryKey: keys.job(jobId) })
    } catch (error) {
      setNotice(error instanceof ApiError && error.status === 403
        ? { kind: 'denied', sentence: error.detail, reload: error.reload }
        : { kind: 'failed' })
    } finally {
      setPending(null)
    }
  }

  // Two live regions, always present, so that a change is announced: the
  // job's progress and a done or cancelled outcome politely; a refusal, a
  // refused or failed request and a failed export assertively.
  let polite: ReactNode = null
  const assertive: ReactNode[] = []
  if (notice !== null) assertive.push(<div key="notice">{noticeBox(notice)}</div>)
  if (followed !== null) {
    if (running) {
      if (job.data?.progress_text != null) {
        polite = <Box style={JOB_STYLES.running} text={job.data.progress_text} />
      } else if (job.data === undefined && job.isError) {
        polite = <Box style={runLevelStyle('info')} text={errorText(job.error, OWN_WORDS.exportJobUnreadable)} />
      }
    } else {
      const outcome = outcomeBox(followed.exportId, status)
      if (status.data?.state === 'failed' || (status.data === undefined && isGone(status.error))) {
        assertive.push(<div key="outcome">{outcome}</div>)
      } else polite = outcome
    }
  }

  return (
    <>
      <Button
        variant="default"
        size="xs"
        leftSection={<IconDownload size={16} aria-hidden="true" />}
        onClick={openDialog}
      >
        {WORDS.exportResults}
      </Button>
      <Modal
        opened={open}
        onClose={close}
        title={WORDS.exportResults}
        centered
        withCloseButton={false}
        // While the folder browser is stacked on it, this dialog does not
        // close: Escape reaches both modals and closed this one with the
        // browser (found in the browser tests of plan 4c Task 7).
        closeOnClickOutside={pending === null && !browsing}
        closeOnEscape={pending === null && !browsing}
      >
        <div className="nm-export">
          <div className="nm-export-folder">
            <TextInput
              className="nm-export-folder-box"
              label={WORDS.outputDirectory}
              placeholder={WORDS.outputPlaceholder}
              value={folder}
              spellCheck={false}
              onChange={(e) => setTyped(e.currentTarget.value)}
            />
            <Button
              ref={browseRef}
              variant="default"
              size="sm"
              leftSection={<IconFolderOpen size={16} aria-hidden="true" />}
              onClick={() => setBrowsing(true)}
            >
              {WORDS.browse}
            </Button>
          </div>
          {defaults.isError && typed === null && (
            <p className="nm-export-help">{errorText(defaults.error, OWN_WORDS.exportDefaultsError)}</p>
          )}
          <Checkbox
            label={WORDS.includeRaw}
            checked={includeRaw}
            onChange={(e) => setIncludeRaw(e.currentTarget.checked)}
          />
          <div className="nm-export-notices">
            <div role="status" aria-live="polite" aria-label={OWN_WORDS.exportNotices}>{polite}</div>
            <div role="alert" aria-live="assertive" aria-label={OWN_WORDS.exportNotices}>{assertive}</div>
          </div>
        </div>
        <div className="nm-export-actions">
          {running ? (
            <>
              {/* Close leaves the export running; the dialog shows it again when opened. */}
              <Button variant="default" disabled={pending !== null} onClick={close}>{WORDS.exportClose}</Button>
              <Button variant="default" disabled={pending !== null} onClick={() => void cancel()}>{WORDS.exportCancel}</Button>
            </>
          ) : (
            <Button variant="default" disabled={pending !== null} onClick={close}>
              {followed === null ? WORDS.exportCancel : WORDS.exportClose}
            </Button>
          )}
          <Button
            disabled={pending !== null || running || awaitingDefault}
            leftSection={<IconDownload size={16} aria-hidden="true" />}
            onClick={() => void generate()}
          >
            {WORDS.generateReport}
          </Button>
        </div>
      </Modal>
      {browsing && (
        <FolderDialog
          start={folder.trim() === '' ? undefined : folder}
          onClose={() => setBrowsing(false)}
          onSelect={(path) => {
            setTyped(path)
            setBrowsing(false)
          }}
        />
      )}
    </>
  )
}
