import { Button, Modal, VisuallyHidden } from '@mantine/core'
import { IconArrowUp, IconFolder, IconHome, IconLink } from '@tabler/icons-react'
import { useId, useState } from 'react'

import { useConfigFolders } from '../api/queries'
import { configLevelStyle } from '../theme/tone'
import { OWN_WORDS, WORDS } from './words'

/** Where the listing is: a folder by its path, or (undefined) the field's value or the home folder. */
type Place = { path?: string }

export interface FolderDialogProps {
  /** The field the chosen folder is written into. */
  field: string
  /** The folder typed into the field, where the listing starts; undefined starts at the field's applied value. */
  start: string | undefined
  onSelect: (path: string) => void
  onClose: () => void
}

/**
 * The folder browser (Dash's Select Directory dialog). It lists the folders
 * Python lists (GET /config/folders: directories only, no hidden ones, at
 * most 500 with a sentence for the rest) and states Python's sentence for a
 * folder that cannot be listed. Opening a folder lists it; Select writes the
 * folder listed into the field. A path typed into the box is listed on Enter.
 */
export function FolderDialog({ field, start, onSelect, onClose }: FolderDialogProps) {
  const [place, setPlace] = useState<Place>(start === undefined ? {} : { path: start })
  const query = useConfigFolders(place.path, field, true)
  const listing = query.data
  // The box shows the folder listed, and what is typed until Enter.
  const [typed, setTyped] = useState<{ text: string; over: string | undefined } | null>(null)
  const boxText = typed !== null && typed.over === listing?.path ? typed.text : listing?.path ?? place.path ?? ''
  const boxId = useId()
  const listId = useId()
  const go = (path: string) => {
    setTyped(null)
    setPlace({ path })
  }
  const canSelect = listing !== undefined && listing.error === null && !query.isFetching
  const errorStyle = configLevelStyle('warning')
  return (
    <Modal opened onClose={onClose} title={WORDS.folderTitle} size="lg" withCloseButton={false}>
      <div className="nm-config-folders-bar">
        <VisuallyHidden><label htmlFor={boxId}>{OWN_WORDS.folderPath}</label></VisuallyHidden>
        <IconFolder size={16} aria-hidden="true" />
        <input
          id={boxId}
          type="text"
          className="nm-config-input"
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
      <div className="nm-config-folders" aria-busy={query.isFetching || undefined}>
        {listing === undefined ? (
          query.isError ? <p className="nm-config-sentence" style={{ color: errorStyle.fg }}>{OWN_WORDS.folderError}</p> : null
        ) : listing.error !== null ? (
          <p className="nm-config-sentence" style={{ color: errorStyle.fg }}>
            <errorStyle.Icon size={14} aria-hidden="true" className="nm-config-sentence-icon" />
            <span>{listing.error}</span>
          </p>
        ) : listing.folders.length === 0 ? (
          <p className="nm-config-help">{WORDS.folderEmpty}</p>
        ) : (
          <ul id={listId} className="nm-config-folder-list" aria-label={OWN_WORDS.folderList}>
            {listing.folders.map((f) => (
              <li key={f.path}>
                <button type="button" className="nm-config-folder" onClick={() => go(f.path)}>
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
        {listing?.more && <p className="nm-config-help">{listing.more}</p>}
      </div>
      <div className="nm-config-dialog-actions">
        <Button size="sm" variant="default" onClick={onClose}>{WORDS.folderCancel}</Button>
        <Button size="sm" disabled={!canSelect} onClick={() => listing && onSelect(listing.path)}>{WORDS.folderSelect}</Button>
      </div>
    </Modal>
  )
}
