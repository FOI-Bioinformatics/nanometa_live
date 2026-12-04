import { Button, TextInput } from '@mantine/core'
import { IconCheck, IconFileZip, IconFolderOpen } from '@tabler/icons-react'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'

import { api, type FolderMode, type PrepImportKind, type PrepMappedFile } from '../api/client'
import { usePrepUnrecognised } from '../api/queries'
import { FolderDialog } from '../components/FolderDialog'
import { JobRegions } from './notices'
import type { PreparationJob } from './tasksContext'
import { OWN_WORDS, WORDS } from './words'

/**
 * A taxid as the request carries it: a text of one to nine digits is sent as
 * its number; anything else is sent as typed, and the server refuses it with
 * its sentence (the rule is the server's, preparation_words.mapped_files).
 */
function asTaxid(text: string): number | string {
  const trimmed = text.trim()
  return /^[0-9]{1,9}$/.test(trimmed) ? Number(trimmed) : text
}

/** The folder of a typed archive path, where the browser starts; none when nothing is typed. */
function folderOf(path: string): string | undefined {
  const trimmed = path.trim()
  if (trimmed === '') return undefined
  const cut = trimmed.lastIndexOf('/')
  return cut <= 0 ? '/' : trimmed.slice(0, cut)
}

/** One way to import: its path box, Browse and its Import button, named by the box's label. */
function PathGroup({ label, placeholder, value, onChange, onBrowse, importLabel, icon, disabled, onImport }: {
  label: string
  placeholder: string
  value: string
  onChange: (value: string) => void
  onBrowse: (trigger: HTMLElement) => void
  importLabel: string
  icon: ReactNode
  disabled: boolean
  onImport: () => void
}) {
  return (
    <div role="group" aria-label={label} className="nm-prep-import">
      <div className="nm-prep-import-row">
        <TextInput size="xs" label={label} placeholder={placeholder} value={value} spellCheck={false}
          className="nm-prep-import-path" onChange={(e) => onChange(e.currentTarget.value)} />
        <Button size="xs" variant="default" onClick={(e) => onBrowse(e.currentTarget)}>{WORDS.browse}</Button>
      </div>
      <div>
        <Button size="xs" leftSection={icon} disabled={disabled || value.trim() === ''} onClick={onImport}>
          {importLabel}
        </Button>
      </div>
    </div>
  )
}

/**
 * The files of the last import that the server could not name (GET
 * /preparation/genomes/unrecognised, this machine only), each with a box for
 * its taxid. Import Mapped sends the files given one; the box keeps what was
 * typed until the list changes.
 */
function Unrecognised({ busy, onImport }: { busy: boolean; onImport: (files: PrepMappedFile[]) => void }) {
  const heading = useId()
  const query = usePrepUnrecognised()
  const [taxids, setTaxids] = useState<Record<string, string>>({})
  const files = query.data?.files ?? []
  if (files.length === 0) return null
  const given = files.filter((f) => (taxids[f.name] ?? '').trim() !== '')
  return (
    <div className="nm-prep-unrecognised">
      <h3 id={heading} className="nm-prep-subheading">{WORDS.unrecognised}</h3>
      <p className="nm-prep-help">{WORDS.unrecognisedHelp}</p>
      <table aria-labelledby={heading} className="nm-prep-table">
        <thead>
          <tr><th scope="col">{OWN_WORDS.fileColumn}</th><th scope="col">{OWN_WORDS.taxidColumn}</th></tr>
        </thead>
        <tbody>
          {files.map((f) => (
            <tr key={f.name}>
              <td><code>{f.name}</code></td>
              <td>
                <TextInput size="xs" aria-label={OWN_WORDS.taxidFor(f.name)} placeholder={WORDS.taxidPlaceholder}
                  inputMode="numeric" value={taxids[f.name] ?? ''}
                  onChange={(e) => {
                    const text = e.currentTarget.value
                    setTaxids((held) => ({ ...held, [f.name]: text }))
                  }} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div>
        <Button size="xs" leftSection={<IconCheck size={14} aria-hidden="true" />} disabled={busy || given.length === 0}
          onClick={() => onImport(given.map((f) => ({ name: f.name, taxid: asTaxid(taxids[f.name]) })))}>
          {WORDS.importMapped}
        </Button>
      </div>
    </div>
  )
}

/**
 * Import Genomes: from a folder or from an archive (.tar.gz, .tgz, .tar,
 * .zip), each path chosen with the folder browser (this machine's folders)
 * or typed, as a cancellable job; files named by their taxid are recognised
 * by the server, and the files it could not name wait for a taxid each
 * (Import Mapped). Every outcome sentence is the server's.
 */
export function ImportGenomes({ importJob }: { importJob: PreparationJob }) {
  const heading = useId()
  const [folder, setFolder] = useState('')
  const [archive, setArchive] = useState('')
  const [browsing, setBrowsing] = useState<FolderMode | null>(null)
  const busy = importJob.running || importJob.pending !== null

  // The folder browser is unmounted when it closes, so Mantine returns no
  // focus from it: Browse takes it back.
  const returnTo = useRef<HTMLElement | null>(null)
  const browse = (mode: FolderMode, trigger: HTMLElement) => {
    returnTo.current = trigger
    setBrowsing(mode)
  }
  useEffect(() => {
    if (browsing !== null || returnTo.current === null) return
    const target = returnTo.current
    returnTo.current = null
    if (target.isConnected) target.focus()
  }, [browsing])

  const start = (request: () => ReturnType<typeof api.preparationImport>) => {
    importJob.clear()
    void importJob.start(request)
  }
  const importFrom = (kind: PrepImportKind, path: string) => start(() => api.preparationImport(kind, path.trim()))

  return (
    <section aria-labelledby={heading} className="nm-prep-section">
      <h2 id={heading} className="nm-prep-heading">{WORDS.importTitle}</h2>
      <p className="nm-prep-help">{WORDS.importIntro}</p>
      <div className="nm-prep-imports">
        <PathGroup label={WORDS.directory} placeholder={WORDS.directoryPlaceholder} value={folder} onChange={setFolder}
          onBrowse={(trigger) => browse('folder', trigger)} importLabel={WORDS.importFromDirectory}
          icon={<IconFolderOpen size={14} aria-hidden="true" />} disabled={busy}
          onImport={() => importFrom('folder', folder)} />
        <PathGroup label={WORDS.archivePath} placeholder={WORDS.archivePlaceholder} value={archive} onChange={setArchive}
          onBrowse={(trigger) => browse('archive', trigger)} importLabel={WORDS.importFromArchive}
          icon={<IconFileZip size={14} aria-hidden="true" />} disabled={busy}
          onImport={() => importFrom('archive', archive)} />
      </div>
      <JobRegions follow={importJob} label={OWN_WORDS.importNotices} />
      <Unrecognised busy={busy} onImport={(files) => start(() => api.preparationImportMapped(files))} />
      {browsing !== null && (
        <FolderDialog
          mode={browsing}
          start={browsing === 'folder' ? (folder.trim() === '' ? undefined : folder.trim()) : folderOf(archive)}
          onSelect={(path) => {
            if (browsing === 'folder') setFolder(path)
            else setArchive(path)
            setBrowsing(null)
          }}
          onClose={() => setBrowsing(null)}
        />
      )}
    </section>
  )
}
