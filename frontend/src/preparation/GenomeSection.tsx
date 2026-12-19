import { Button, Modal } from '@mantine/core'
import { IconAlertTriangle, IconDownload, IconTrash } from '@tabler/icons-react'
import { useEffect, useId, useRef, useState } from 'react'

import {
  api, type PrepDeleteAllView, type PrepGenomeRowView, type PrepGenomesView, type PreparationResponse,
} from '../api/client'
import { keys } from '../api/queries'
import { PAGER_WORDS } from '../components/pagerWords'
import { JobRegions, NoticeBox, NoticeRegions } from './notices'
import type { PreparationJob } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'
import type { PreparationWrite } from './write'

/** Which list the section shows: the missing genomes or the present ones (the API's `show`). */
export type GenomeList = PrepGenomesView['show']

/**
 * What a delete reads again: the page, and the Watchlist page, whose
 * Genome/BLAST column follows the genomes (F14). A delete is answered within
 * the request, so no job.done follows it and the server announces nothing.
 */
const AFTER_DELETE: readonly (readonly unknown[])[] = [keys.preparationAll, keys.watchlistAll]

/** The dialog open: a single delete (its row), or Delete all with what it showed. */
type Dialog = { kind: 'one'; row: PrepGenomeRowView } | { kind: 'all'; shown: PrepDeleteAllView }

function Counts({ genomes }: { genomes: PrepGenomesView }) {
  const c = genomes.counts
  return (
    <ul aria-label={OWN_WORDS.genomeCounts} className="nm-prep-counts">
      <li><strong>{c.present}</strong>{WORDS.downloaded}</li>
      <li><strong>{c.missing}</strong>{WORDS.missing}</li>
      <li><strong>{c.with_blast}</strong>{WORDS.withBlast}</li>
      <li className="nm-prep-muted">{c.size_text}</li>
    </ul>
  )
}

function Row({ row, present, canDownload, canDelete, onDownload, onDelete }: {
  row: PrepGenomeRowView
  present: boolean
  canDownload: boolean
  canDelete: boolean
  onDownload: () => void
  onDelete: (trigger: HTMLElement) => void
}) {
  return (
    <li className="nm-prep-genome">
      <span className="nm-prep-genome-name">
        <strong>{row.name}</strong>
        <span className="nm-prep-muted">{WORDS.taxidOf(row.genome_taxid)}</span>
      </span>
      {present ? (
        <span className="nm-prep-genome-facts">
          {row.source !== null && <span className="nm-prep-tag">{row.source}</span>}
          {row.kingdom !== null && <span className="nm-prep-tag">{row.kingdom}</span>}
          <span className="nm-prep-tag" data-blast={row.blast === true}>
            {row.blast === true ? WORDS.blastDb : OWN_WORDS.noBlastDb}
          </span>
          {row.accession !== null && <code className="nm-prep-muted">{row.accession}</code>}
          {row.size_text !== null && <span className="nm-prep-muted">{row.size_text}</span>}
          <Button size="compact-xs" variant="default" disabled={!canDelete} title={WORDS.deleteGenome}
            aria-label={OWN_WORDS.deleteOf(row.name)} onClick={(e) => onDelete(e.currentTarget)}>
            <IconTrash size={14} aria-hidden="true" />
          </Button>
        </span>
      ) : (
        <span className="nm-prep-genome-facts">
          <span className="nm-prep-muted">{WORDS.notDownloaded}</span>
          <Button size="compact-xs" variant="default" disabled={!canDownload} title={WORDS.downloadGenome}
            aria-label={OWN_WORDS.downloadOf(row.name)} onClick={onDownload}>
            <IconDownload size={14} aria-hidden="true" />
          </Button>
        </span>
      )}
    </li>
  )
}

/** The page of the list, as the server sent it (pages count from 1); drawn only when there is more than one. */
function Paging({ genomes, onPage }: { genomes: PrepGenomesView; onPage: (page: number) => void }) {
  if (genomes.pages <= 1) return null
  return (
    <div className="nm-prep-paging">
      <Button size="compact-xs" variant="default" disabled={genomes.page <= 1} onClick={() => onPage(genomes.page - 1)}>
        {PAGER_WORDS.previousPage}
      </Button>
      <span>{PAGER_WORDS.pageOf(genomes.page, genomes.pages)}</span>
      <Button size="compact-xs" variant="default" disabled={genomes.page >= genomes.pages} onClick={() => onPage(genomes.page + 1)}>
        {PAGER_WORDS.nextPage}
      </Button>
    </div>
  )
}

function DeleteDialog({ dialog, waiting, onConfirm, onClose }: {
  dialog: Dialog; waiting: boolean; onConfirm: () => void; onClose: () => void
}) {
  const one = dialog.kind === 'one'
  return (
    <Modal opened onClose={onClose} centered withCloseButton={false} closeOnClickOutside={!waiting} closeOnEscape={!waiting}
      title={(
        <span className="nm-prep-dialog-title">
          <IconAlertTriangle size={20} aria-hidden="true" />
          {one ? WORDS.deleteGenome : WORDS.removeAllTitle}
        </span>
      )}>
      {dialog.kind === 'one'
        ? <p className="nm-prep-dialog-text">{OWN_WORDS.deleteOneText(dialog.row.name, dialog.row.genome_taxid)}</p>
        : (
          <>
            <p className="nm-prep-dialog-text">{dialog.shown.sentence}</p>
            <p className="nm-prep-help">{WORDS.removeAllNote}</p>
          </>
        )}
      <div className="nm-prep-dialog-actions">
        <Button variant="default" disabled={waiting} onClick={onClose}>{WORDS.cancel}</Button>
        <Button disabled={waiting} loading={waiting} leftSection={<IconTrash size={16} aria-hidden="true" />} onClick={onConfirm}>
          {one ? OWN_WORDS.deleteConfirm : WORDS.removeAll}
        </Button>
      </div>
    </Modal>
  )
}

/**
 * The reference genomes of the switched-on watchlist (F5): the counts, one
 * page of the missing or the present list (the server pages it, 25 rows),
 * a Download per missing genome (a job; offline mode states why and sends
 * nothing, D7), a Delete per present genome and Remove All, each after a
 * confirmation. Remove All's confirmation states what the server says it
 * deletes (F6) and sends the count it showed; a cache that changed meanwhile
 * is refused with the new count (D13). While the server refuses deletes (an
 * analysis or an on-demand validation runs), the delete controls wait and
 * its sentence is shown beside them.
 */
export function GenomeSection({ view, write, downloadJob, busy, onShow, onPage }: {
  view: PreparationResponse
  write: PreparationWrite
  downloadJob: PreparationJob
  /** A job of the page runs or is asked for: Download and the deletes wait. */
  busy: boolean
  onShow: (show: GenomeList) => void
  onPage: (page: number) => void
}) {
  const heading = useId()
  const headingRef = useRef<HTMLHeadingElement>(null)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const genomes = view.genomes
  const refused = view.delete_refused
  const waiting = write.pending !== null
  const canDelete = refused === null && !waiting && !busy
  const canDownload = !view.offline && !busy

  // A Mantine Modal unmounted on close returns no focus: the control that
  // opened the dialog takes it back, or the heading when it is gone.
  const returnTo = useRef<HTMLElement | null>(null)
  const open = (next: Dialog, trigger: HTMLElement) => {
    returnTo.current = trigger
    setDialog(next)
  }
  useEffect(() => {
    if (dialog !== null || returnTo.current === null) return
    const target = returnTo.current
    returnTo.current = null
    if (target.isConnected && !(target as HTMLButtonElement).disabled) target.focus()
    else headingRef.current?.focus()
  }, [dialog])

  const confirm = async () => {
    if (dialog === null) return
    const shown = dialog
    await write.send('delete', shown.kind === 'one'
      ? () => api.preparationDelete(shown.row.genome_taxid)
      : () => api.preparationDeleteAll(shown.shown.count), AFTER_DELETE)
    setDialog(null)
  }
  const download = (row: PrepGenomeRowView) => {
    downloadJob.clear()
    void downloadJob.start(() => api.preparationDownload(row.genome_taxid))
  }

  return (
    <section aria-labelledby={heading} className="nm-prep-section">
      <div className="nm-prep-section-head">
        <h2 id={heading} ref={headingRef} tabIndex={-1} className="nm-prep-heading">{WORDS.genomesTitle}</h2>
        {view.delete_all !== null && (
          <Button size="xs" variant="default" title={WORDS.removeAllHint} disabled={!canDelete}
            leftSection={<IconTrash size={14} aria-hidden="true" />}
            onClick={(e) => open({ kind: 'all', shown: view.delete_all as PrepDeleteAllView }, e.currentTarget)}>
            {WORDS.removeAll}
          </Button>
        )}
      </div>
      {refused !== null && <NoticeBox level="warning" text={refused} closable={false} />}
      <NoticeRegions notice={write.notice} label={OWN_WORDS.genomeNotices} onDismiss={write.dismiss} />
      {genomes !== null && (
        <>
          <Counts genomes={genomes} />
          <p className="nm-prep-help">{WORDS.genomesHelp}</p>
          <div role="group" aria-label={OWN_WORDS.genomeList} className="nm-prep-lists">
            {(['missing', 'present'] as const).map((show) => (
              <Button key={show} size="xs" variant={genomes.show === show ? 'filled' : 'default'}
                aria-pressed={genomes.show === show} onClick={() => onShow(show)}>
                {show === 'missing' ? WORDS.missingGenomes : WORDS.downloadedGenomes}
              </Button>
            ))}
          </div>
          {view.offline && genomes.show === 'missing' && (
            <NoticeBox level="info" text={WORDS.offlineDownload} closable={false} />
          )}
          <JobRegions follow={downloadJob} label={OWN_WORDS.downloadNotices} />
          {genomes.rows.length === 0
            ? <p className="nm-prep-muted">{genomes.empty_sentence}</p>
            : (
              <ul aria-label={OWN_WORDS.genomeRows} className="nm-prep-genomes">
                {genomes.rows.map((row) => (
                  <Row key={row.genome_taxid} row={row} present={genomes.show === 'present'}
                    canDownload={canDownload} canDelete={canDelete}
                    onDownload={() => download(row)}
                    onDelete={(trigger) => open({ kind: 'one', row }, trigger)} />
                ))}
              </ul>
            )}
          <Paging genomes={genomes} onPage={onPage} />
        </>
      )}
      {dialog !== null && (
        <DeleteDialog dialog={dialog} waiting={waiting} onConfirm={() => void confirm()} onClose={() => setDialog(null)} />
      )}
    </section>
  )
}
