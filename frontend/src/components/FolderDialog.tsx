import './FolderDialog.css'

import { Button, Modal, VisuallyHidden } from '@mantine/core'
import { IconArrowUp, IconFileZip, IconFolder, IconHome, IconLink } from '@tabler/icons-react'
import { useId, useState } from 'react'

import type { FolderMode } from '../api/client'
import { useConfigFolders } from '../api/queries'
import { configLevelStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './folderWords'

/** Where the listing is: a folder by its path, or (undefined) the field's value or the home folder. */
type Place = { path?: string }

export interface FolderDialogProps {
  /**
   * The configuration field the chosen folder is written into, whose applied
   * value is where the listing starts when `start` is undefined; undefined
   * for a folder outside the configuration (the export folder), which then
   * starts at the home folder.
   */
  field?: string
  /** The folder typed into the field, where the listing starts; undefined starts at the field's applied value. */
  start: string | undefined
  /**
   * `folder` (the default) chooses the folder listed; `archive` lists the
   * archives a genome import reads (.tar.gz, .tgz, .tar, .zip) too, and
   * chooses one of them; `bundle` lists the bundles a verification or an
   * import reads (.tar.gz, .tgz) and chooses one of them.
   */
  mode?: FolderMode
  onSelect: (path: string) => void
  onClose: () => void
}

/**
 * The folder browser (Dash's Select Directory dialog), opened by the
 * Configuration page's path fields and by the Dashboard's Export Results. It lists the folders
 * Python lists (GET /config/folders: directories only, no hidden ones, at
 * most 500 with a sentence for the rest) and states Python's sentence for a
 * folder that cannot be listed. Opening a folder lists it; Select writes the
 * folder listed into the field. A path typed into the box is listed on Enter.
 * In archive mode (the Preparation page's genome import) the archives of the
 * folder listed are listed below its folders; a click chooses one, and Select
 * writes the archive chosen. Bundle mode (the Deployment page) does the same
 * for the bundle files the server lists.
 */
export function FolderDialog({ field, start, mode = 'folder', onSelect, onClose }: FolderDialogProps) {
  const [place, setPlace] = useState<Place>(start === undefined ? {} : { path: start })
  const query = useConfigFolders(place.path, field, true, mode)
  const listing = query.data
  // Archive and bundle mode choose a file of the folder listed.
  const archives = mode !== 'folder'
  const fileWords = mode === 'bundle'
    ? { title: OWN_WORDS.bundleTitle, help: OWN_WORDS.bundleHelp, list: OWN_WORDS.bundleList, empty: OWN_WORDS.bundleEmpty }
    : { title: OWN_WORDS.archiveTitle, help: OWN_WORDS.archiveHelp, list: OWN_WORDS.archiveList, empty: OWN_WORDS.archiveEmpty }
  // The archive chosen, by its path; only one of the folder listed counts.
  const [chosen, setChosen] = useState<string | null>(null)
  const files = archives ? listing?.files ?? [] : []
  const chosenHere = files.some((f) => f.path === chosen) ? chosen : null
  // The box shows the folder listed, and what is typed until Enter.
  const [typed, setTyped] = useState<{ text: string; over: string | undefined } | null>(null)
  const boxText = typed !== null && typed.over === listing?.path ? typed.text : listing?.path ?? place.path ?? ''
  const boxId = useId()
  const listId = useId()
  const go = (path: string) => {
    setTyped(null)
    setChosen(null)
    setPlace({ path })
  }
  const canSelect = listing !== undefined && listing.error === null && !query.isFetching
    && (!archives || chosenHere !== null)
  const select = () => {
    if (listing === undefined) return
    if (!archives) onSelect(listing.path)
    else if (chosenHere !== null) onSelect(chosenHere)
  }
  const errorStyle = configLevelStyle('warning')
  return (
    <Modal opened onClose={onClose} title={archives ? fileWords.title : WORDS.folderTitle} size="lg" withCloseButton={false}>
      {archives && <p className="nm-folder-help nm-folder-intro">{fileWords.help}</p>}
      <div className="nm-folders-bar">
        <VisuallyHidden><label htmlFor={boxId}>{OWN_WORDS.folderPath}</label></VisuallyHidden>
        <IconFolder size={16} aria-hidden="true" />
        <input
          id={boxId}
          type="text"
          className="nm-folder-input"
          value={boxText}
          placeholder={WORDS.folderPlaceholder}
          spellCheck={false}
          onChange={(e) => setTyped({ text: e.currentTarget.value, over: listing?.path })}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && boxText.trim() !== '') go(boxText)
          }}
        />
        <Button size="xs" variant="default" aria-label={WORDS.folderHome} title={WORDS.folderHome} onClick={() => go('~')}>
          <IconHome size={16} aria-hidden="true" />
        </Button>
        <Button size="xs" variant="default" aria-label={WORDS.folderParent} title={WORDS.folderParent}
          disabled={!listing?.parent} onClick={() => listing?.parent && go(listing.parent)}>
          <IconArrowUp size={16} aria-hidden="true" />
        </Button>
      </div>
      <div className="nm-folders" aria-busy={query.isFetching || undefined}>
        {listing === undefined ? (
          query.isError ? <p className="nm-folder-sentence" style={{ color: errorStyle.fg }}>{OWN_WORDS.folderError}</p> : null
        ) : listing.error !== null ? (
          <p className="nm-folder-sentence" style={{ color: errorStyle.fg }}>
            <errorStyle.Icon size={14} aria-hidden="true" className="nm-folder-sentence-icon" />
            <span>{listing.error}</span>
          </p>
        ) : listing.folders.length === 0 && files.length === 0 ? (
          <p className="nm-folder-help">{archives ? fileWords.empty : WORDS.folderEmpty}</p>
        ) : listing.folders.length === 0 ? null : (
          <ul id={listId} className="nm-folder-list" aria-label={OWN_WORDS.folderList}>
            {listing.folders.map((f) => (
              <li key={f.path}>
                <button type="button" className="nm-folder" onClick={() => go(f.path)}>
                  <IconFolder size={16} aria-hidden="true" />
                  <span>{f.name}</span>
                  {f.link && (
                    <>
                      {' '}
                      <IconLink size={14} aria-hidden="true" />
                      <VisuallyHidden>{OWN_WORDS.folderLink}</VisuallyHidden>
                    </>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
        {listing !== undefined && listing.error === null && files.length > 0 && (
          <ul className="nm-folder-list" aria-label={fileWords.list}>
            {files.map((f) => (
              <li key={f.path}>
                <button type="button" className="nm-folder" aria-pressed={f.path === chosenHere}
                  data-chosen={f.path === chosenHere || undefined} onClick={() => setChosen(f.path)}>
                  <IconFileZip size={16} aria-hidden="true" />
                  <span>{f.name}</span>
                  {f.link && (
                    <>
                      {' '}
                      <IconLink size={14} aria-hidden="true" />
                      <VisuallyHidden>{OWN_WORDS.folderLink}</VisuallyHidden>
                    </>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
        {listing?.more && <p className="nm-folder-help">{listing.more}</p>}
      </div>
      <div className="nm-folder-actions">
        <Button size="sm" variant="default" onClick={onClose}>{WORDS.folderCancel}</Button>
        <Button size="sm" disabled={!canSelect} onClick={select}>{WORDS.folderSelect}</Button>
      </div>
    </Modal>
  )
}
