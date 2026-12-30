import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ConfigFoldersResponse, JobView, PrepUnrecognisedResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { OWN_WORDS as FOLDER_OWN, WORDS as FOLDER_WORDS } from '../components/folderWords'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { json, requests, serve, type Routes } from '../test/serve'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const job = (name: string, id: string): JobView => ({ ...(structuredClone(fixture('jobs', name)) as JobView), id })
const started = (id: string) => ({ job: { ...fixture('preparation_job_started', 'genome_import').job, id } })

const FOLDER: ConfigFoldersResponse = {
  path: '/data/genomes', parent: '/data', more: null, error: null,
  folders: [{ name: 'more', path: '/data/genomes/more', link: false }], files: [],
}
const ARCHIVES: ConfigFoldersResponse = {
  path: '/data', parent: '/', more: null, error: null,
  folders: [{ name: 'genomes', path: '/data/genomes', link: false }],
  files: [{ name: 'genomes.tar.gz', path: '/data/genomes.tar.gz', link: false }],
}

function shell(extra: Routes): Routes {
  return {
    'GET /run/status': json(fixture('run_status', 'running_batch')),
    'GET /verdict': json(fixture('verdict', 'action_required')),
    'GET /samples': json(fixture('samples', 'two')),
    'GET /alerts': json(fixture('alerts', 'empty')),
    'GET /run/readiness': json(fixture('readiness', 'ready')),
    'GET /health': json({ status: 'ok', version: 'test', api: 'v1' }),
    'GET /jobs': json({ jobs: [] }),
    'GET /preparation': json(fixture('preparation', 'default')),
    ...extra,
  }
}

const main = () => screen.getByRole('main')
const section = () => within(main()).getByRole('region', { name: WORDS.importTitle })
const group = (name: string) => within(within(section()).getByRole('group', { name }))
async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}
const importPolite = () => within(section()).getByRole('status', { name: OWN_WORDS.importNotices })

describe('Import genomes', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('Import from a folder and from an archive use the folder browser; unrecognised files are listed with a taxid field and Import Mapped sends them', async () => {
    let waiting: PrepUnrecognisedResponse = fixture('preparation_unrecognised', 'none')
    let n = 0
    const fetch = serve(shell({
      'GET /config/folders': (url) => Response.json(url.searchParams.get('mode') === 'archive' ? ARCHIVES : FOLDER),
      'GET /preparation/genomes/unrecognised': () => Response.json(waiting),
      'POST /preparation/genomes/import': () => { n += 1; return Response.json(started(`i${n}`), { status: 202 }) },
      'POST /preparation/genomes/import-mapped': () => { n += 1; return Response.json(started(`i${n}`), { status: 202 }) },
      'GET /jobs/i1': () => Response.json(job('genome_import_done', 'i1')),
      'GET /jobs/i2': () => Response.json(job('genome_import_done', 'i2')),
      'GET /jobs/i3': () => Response.json(job('genome_import_done', 'i3')),
    }))
    await renderApp({ url: '/preparation' })
    await within(main()).findByRole('region', { name: WORDS.importTitle })
    expect(within(section()).getByText(WORDS.importIntro)).toBeInTheDocument()
    expect(within(section()).queryByText(WORDS.unrecognised)).toBeNull()

    // A folder: chosen in the folder browser, then imported.
    const folder = group(WORDS.directory)
    expect(folder.getByRole('button', { name: WORDS.importFromDirectory })).toBeDisabled()
    fireEvent.click(folder.getByRole('button', { name: WORDS.browse }))
    let dialog = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    await within(dialog).findByText('more')
    expect(requests(fetch, 'GET /config/folders')[0].url.searchParams.get('mode')).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(folder.getByRole('textbox', { name: WORDS.directory })).toHaveValue('/data/genomes'))
    waiting = fixture('preparation_unrecognised', 'waiting')
    fireEvent.click(folder.getByRole('button', { name: WORDS.importFromDirectory }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/genomes/import').map((r) => r.body))
      .toEqual([{ kind: 'folder', path: '/data/genomes' }]))
    await within(importPolite()).findByText(job('genome_import_done', 'i1').outcome_text as string)

    // The files the import could not name wait for a taxid.
    const table = within(await within(section()).findByRole('table', { name: WORDS.unrecognised }))
    expect(within(section()).getByText(WORDS.unrecognisedHelp)).toBeInTheDocument()
    for (const file of waiting.files) expect(table.getByText(file.name)).toBeInTheDocument()

    // An archive: the browser lists the archives too, and a file is chosen.
    const archive = group(WORDS.archivePath)
    fireEvent.click(archive.getByRole('button', { name: WORDS.browse }))
    dialog = await screen.findByRole('dialog', { name: FOLDER_OWN.archiveTitle })
    const file = await within(dialog).findByRole('button', { name: 'genomes.tar.gz' })
    expect(requests(fetch, 'GET /config/folders').at(-1)?.url.searchParams.get('mode')).toBe('archive')
    expect(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect })).toBeDisabled()
    fireEvent.click(file)
    expect(file).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(archive.getByRole('textbox', { name: WORDS.archivePath })).toHaveValue('/data/genomes.tar.gz'))
    fireEvent.click(archive.getByRole('button', { name: WORDS.importFromArchive }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/genomes/import').map((r) => r.body)[1])
      .toEqual({ kind: 'archive', path: '/data/genomes.tar.gz' }))
    await waitFor(() => expect(archive.getByRole('button', { name: WORDS.importFromArchive })).not.toBeDisabled())

    // Import Mapped sends the files given a taxid, each with its number.
    const mapped = within(section()).getByRole('button', { name: WORDS.importMapped })
    expect(mapped).toBeDisabled()
    fireEvent.change(table.getByRole('textbox', { name: OWN_WORDS.taxidFor('mystery.fna') }), { target: { value: ' 562 ' } })
    expect(mapped).not.toBeDisabled()
    fireEvent.click(mapped)
    await waitFor(() => expect(requests(fetch, 'POST /preparation/genomes/import-mapped').map((r) => r.body))
      .toEqual([{ files: [{ name: 'mystery.fna', taxid: 562 }] }]))
    expect(await axeViolations(section())).toEqual([])
  })

  it('Browse for a typed archive name without a folder starts where the server starts, not at /', async () => {
    const fetch = serve(shell({
      'GET /config/folders': () => Response.json(ARCHIVES),
      'GET /preparation/genomes/unrecognised': json(fixture('preparation_unrecognised', 'none')),
    }))
    await renderApp({ url: '/preparation' })
    await within(main()).findByRole('region', { name: WORDS.importTitle })
    const archive = group(WORDS.archivePath)
    fireEvent.change(archive.getByRole('textbox', { name: WORDS.archivePath }), { target: { value: 'genomes.tar.gz' } })
    fireEvent.click(archive.getByRole('button', { name: WORDS.browse }))
    const dialog = await screen.findByRole('dialog', { name: FOLDER_OWN.archiveTitle })
    await within(dialog).findByRole('button', { name: 'genomes.tar.gz' })
    expect(requests(fetch, 'GET /config/folders')[0].url.searchParams.get('path')).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderCancel }))

    // A path at the root still starts at the root.
    fireEvent.change(archive.getByRole('textbox', { name: WORDS.archivePath }), { target: { value: '/genomes.tar.gz' } })
    fireEvent.click(archive.getByRole('button', { name: WORDS.browse }))
    await waitFor(() => expect(requests(fetch, 'GET /config/folders')).toHaveLength(2))
    expect(requests(fetch, 'GET /config/folders')[1].url.searchParams.get('path')).toBe('/')
  })

  it('a taxid that is not a whole number is sent as typed, for the server to refuse', async () => {
    const fetch = serve(shell({
      'GET /preparation/genomes/unrecognised': json(fixture('preparation_unrecognised', 'waiting')),
      'POST /preparation/genomes/import-mapped': json(fixture('preparation_refusal', 'invalid'), 409),
    }))
    await renderApp({ url: '/preparation' })
    const table = within(await within(main()).findByRole('table', { name: WORDS.unrecognised }))
    fireEvent.change(table.getByRole('textbox', { name: OWN_WORDS.taxidFor('other.fa') }), { target: { value: 'E. coli' } })
    fireEvent.click(within(section()).getByRole('button', { name: WORDS.importMapped }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/genomes/import-mapped').map((r) => r.body))
      .toEqual([{ files: [{ name: 'other.fa', taxid: 'E. coli' }] }]))
    await within(within(section()).getByRole('alert', { name: OWN_WORDS.importNotices }))
      .findByText(fixture('preparation_refusal', 'invalid').detail)
  })

  it('a taxid typed for a file is cleared after Import Mapped, after a new import and when the list changes', async () => {
    const waiting = fixture('preparation_unrecognised', 'waiting')
    let current: PrepUnrecognisedResponse = waiting
    let jobs: JobView[] = []
    let n = 0
    const fetch = serve(shell({
      'GET /jobs': () => Response.json({ jobs }),
      'GET /config/folders': json(FOLDER),
      'GET /preparation/genomes/unrecognised': () => Response.json(current),
      'POST /preparation/genomes/import': () => { n += 1; return Response.json(started(`i${n}`), { status: 202 }) },
      'POST /preparation/genomes/import-mapped': () => { n += 1; return Response.json(started(`i${n}`), { status: 202 }) },
      'GET /jobs/i1': () => Response.json(job('genome_import_done', 'i1')),
      'GET /jobs/i2': () => Response.json(job('genome_import_done', 'i2')),
    }))
    await renderApp({ url: '/preparation' })
    let table = within(await within(main()).findByRole('table', { name: WORDS.unrecognised }))
    const box = (name: string) => within(within(section()).getByRole('table', { name: WORDS.unrecognised }))
      .getByRole('textbox', { name: OWN_WORDS.taxidFor(name) })
    const mapped = () => within(section()).getByRole('button', { name: WORDS.importMapped })

    // An accepted Import Mapped empties the boxes it sent.
    fireEvent.change(table.getByRole('textbox', { name: OWN_WORDS.taxidFor('mystery.fna') }), { target: { value: '562' } })
    fireEvent.click(mapped())
    await waitFor(() => expect(requests(fetch, 'POST /preparation/genomes/import-mapped')).toHaveLength(1))
    await waitFor(() => expect(box('mystery.fna')).toHaveValue(''))
    await waitFor(() => expect(mapped()).toBeDisabled())

    // A new import of files of the same names starts with empty boxes.
    fireEvent.change(box('other.fa'), { target: { value: '263' } })
    const folder = group(WORDS.directory)
    fireEvent.change(folder.getByRole('textbox', { name: WORDS.directory }), { target: { value: '/data/genomes' } })
    fireEvent.click(folder.getByRole('button', { name: WORDS.importFromDirectory }))
    await waitFor(() => expect(requests(fetch, 'POST /preparation/genomes/import')).toHaveLength(1))
    await within(importPolite()).findByText(job('genome_import_done', 'i2').outcome_text as string)
    await waitFor(() => expect(box('other.fa')).toHaveValue(''))
    expect(mapped()).toBeDisabled()

    // A list that changed elsewhere (another tab's import), of the same length, keeps no taxid.
    fireEvent.change(box('other.fa'), { target: { value: '263' } })
    current = { ...waiting, files: [{ name: 'third.fna' }, { name: 'other.fa' }] }
    jobs = [{ ...job('genome_import_done', 'x1') }]
    await emit('job.done')
    table = within(await within(section()).findByRole('table', { name: WORDS.unrecognised }))
    await table.findByText('third.fna')
    expect(box('other.fa')).toHaveValue('')
    expect(mapped()).toBeDisabled()
  })
})
