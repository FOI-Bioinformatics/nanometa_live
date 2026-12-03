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

/** The export this dialog started and follows: its id and its job's. */
type Followed = { exportId: string; jobId: string }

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

/** The export's end, as this machine reads it (GET /exports/{id}); the download when a report.html is on disk. */
function outcomeBox(exportId: string, status: UseQueryResult<ExportStatus>): ReactNode {
  const data = status.data
  if (data === undefined) {
    return status.isError
      ? <Box style={runLevelStyle('info')} text={errorText(status.error, OWN_WORDS.exportStatusUnreadable)} />
      : null
  }
  return (
    <Box style={jobStateStyle(data.state)} text={data.sentence}>
      {data.report_available && (
        <Button
          component="a"
          href={exportReportUrl(exportId)}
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
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const [typed, setTyped] = useState<string | null>(null)
  const [includeRaw, setIncludeRaw] = useState(true)
  const [browsing, setBrowsing] = useState(false)
  const [pending, setPending] = useState<Pending>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [followed, setFollowed] = useState<Followed | null>(null)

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

  const openDialog = () => {
    // An export still running is shown again; an ended one is not.
    if (!running) {
      setFollowed(null)
      setNotice(null)
    }
    setOpen(true)
  }
  const close = () => {
    if (pending !== null) return
    setBrowsing(false)
    setOpen(false)
  }

  const generate = async () => {
    setPending('generate')
    setNotice(null)
    try {
      const { status: code, body } = await api.exportStart(folder, includeRaw)
      if (code === 409) {
        const refusal = body as ExportRefusal
        setFollowed(null)
        setNotice({ kind: 'refusal', title: refusal.title, detail: refusal.detail })
        return
      }
      const answer = body as ExportStarted
      client.setQueryData(keys.job(answer.job.id), answer.job)
      // Its events may have come before this answer was handled; they found
      // no query to mark, so the record is read once more.
      void client.invalidateQueries({ queryKey: keys.job(answer.job.id) })
      setFollowed({ exportId: answer.export_id, jobId: answer.job.id })
    } catch (error) {
      setNotice(error instanceof ApiError && error.status === 403
        ? { kind: 'denied', sentence: error.detail, reload: error.reload }
        : { kind: 'failed' })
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
      if (status.data?.state === 'failed') assertive.push(<div key="outcome">{outcome}</div>)
      else polite = outcome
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
            <Button variant="default" disabled={pending !== null} onClick={() => void cancel()}>{WORDS.exportCancel}</Button>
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
