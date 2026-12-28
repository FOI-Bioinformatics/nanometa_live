import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobCancelRefusal, JobView } from '../api/client'
import { keys } from '../api/queries'
import { WORDS as FOLDER_WORDS, OWN_WORDS as FOLDER_OWN } from '../components/folderWords'
import { axeViolations } from '../test/axe'
import {
  bundleField, defaults, detail, emit, folders, importAssertive, importButton, importPolite, importSection,
  job, krakenField, main, show, started, verifyButton, view,
} from '../test/deployment'
import { fixture } from '../test/fixtures'
import { json, requests } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const BUNDLE = '/data/bundles/field.tar.gz'
/** An import that runs and may still be cancelled (before its copy). */
const checking = (id: string): JobView => ({
  ...job('bundle_import_copying', id), cancellable: true, progress_text: 'SENTINEL checking the bundle',
})

describe('ImportSection', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('Verify and Import take the bundle from the bundle browser and the Kraken2 folder from the folder browser', async () => {
    const { fetch } = await show(view('default'), {
      'GET /config/folders': (url) => Response.json(url.searchParams.get('mode') === 'bundle'
        ? folders('/data/bundles', [{ name: 'field.tar.gz', path: BUNDLE }])
        : folders('/data/db')),
      'POST /deployment/verify': () => Response.json(started('bundle_verify', 'v1'), { status: 202 }),
      'GET /jobs/v1': () => Response.json(job('bundle_verify_safe', 'v1')),
      'GET /deployment/jobs/v1': json(detail('verify_safe')),
      'POST /deployment/import': () => Response.json(started('bundle_import', 'i1'), { status: 202 }),
      'GET /jobs/i1': () => Response.json(job('bundle_import_done', 'i1')),
      'GET /deployment/jobs/i1': json(detail('import_done')),
    })
    // The Kraken2 folder starts at the configuration's database; the bundle is chosen.
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    expect(bundleField()).toHaveValue('')
    expect(importButton()).toBeDisabled()
    expect(within(main()).getByText(WORDS.krakenNote)).toBeInTheDocument()
    expect(importSection().getByText(WORDS.importHelp)).toBeInTheDocument()

    const browseBundle = importSection().getByRole('button', { name: WORDS.browseBundle })
    fireEvent.click(browseBundle)
    let dialog = await screen.findByRole('dialog', { name: FOLDER_OWN.bundleTitle })
    fireEvent.click(await within(dialog).findByRole('button', { name: 'field.tar.gz' }))
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(bundleField()).toHaveValue(BUNDLE))
    expect(requests(fetch, 'GET /config/folders')[0].url.searchParams.get('mode')).toBe('bundle')
    await waitFor(() => expect(document.activeElement).toBe(browseBundle))

    const browseKraken = importSection().getByRole('button', { name: WORDS.browseKraken })
    fireEvent.click(browseKraken)
    dialog = await screen.findByRole('dialog', { name: FOLDER_WORDS.folderTitle })
    await within(dialog).findByText('old')
    // The listing starts at the folder in the field, and lists folders only.
    const krakenList = requests(fetch, 'GET /config/folders').at(-1)
    expect(krakenList?.url.searchParams.get('path')).toBe(defaults.kraken_db)
    expect(krakenList?.url.searchParams.get('mode')).toBeNull()
    fireEvent.click(within(dialog).getByRole('button', { name: FOLDER_WORDS.folderSelect }))
    await waitFor(() => expect(krakenField()).toHaveValue('/data/db'))
    await waitFor(() => expect(document.activeElement).toBe(browseKraken))

    fireEvent.click(verifyButton())
    await waitFor(() => expect(requests(fetch, 'POST /deployment/verify').map((r) => r.body))
      .toEqual([{ bundle: BUNDLE, kraken_db: '/data/db' }]))
    await screen.findByText(job('bundle_verify_safe', 'v1').outcome_text as string)

    fireEvent.click(importSection().getByRole('checkbox', { name: WORDS.force }))
    fireEvent.click(importButton())
    await waitFor(() => expect(requests(fetch, 'POST /deployment/import').map((r) => r.body))
      .toEqual([{ bundle: BUNDLE, kraken_db: '/data/db', force: true }]))
    await within(importPolite()).findByText(job('bundle_import_done', 'i1').outcome_text as string)
    // A completed import states its notes, the restart note and the next steps.
    const done = detail('import_done')
    await within(importPolite()).findByText(done.restart_note as string)
    for (const note of done.notes) expect(within(importPolite()).getByText(note.sentence)).toBeInTheDocument()
    expect(within(importPolite()).getByText(WORDS.nextStepsLabel.trim())).toBeInTheDocument()
    expect(await axeViolations(main())).toEqual([])
  })

  it('Import shows progress; Cancel is offered until the copy and then the not-cancellable sentence', async () => {
    let current: JobView = checking('i1')
    const { fetch } = await show(view('default'), {
      'POST /deployment/import': () => Response.json(started('bundle_import', 'i1'), { status: 202 }),
      'GET /jobs/i1': () => Response.json(current),
      'POST /jobs/i1/cancel': json(fixture('jobs', 'cancel_refused_copying'), 409),
      'GET /deployment/jobs/i1': json(detail('import_done')),
    })
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.click(importButton())
    await within(importPolite()).findByText('SENTINEL checking the bundle')
    // While it runs no second deployment job can be asked for.
    expect(importButton()).toBeDisabled()
    expect(verifyButton()).toBeDisabled()
    const cancel = within(importPolite()).getByRole('button', { name: WORDS.cancel })

    // The copy began between the page's last read and the click: the cancel is refused with its sentence.
    const copying = job('bundle_import_copying', 'i1')
    current = copying
    fireEvent.click(cancel)
    const refused = fixture('jobs', 'cancel_refused_copying') as JobCancelRefusal
    await within(importAssertive()).findByText(refused.detail)
    await waitFor(() => expect(requests(fetch, 'POST /jobs/i1/cancel')).toHaveLength(1))
    // From the copy on, the progress says so and no Cancel is offered.
    await emit('job.progress')
    await within(importPolite()).findByText(copying.progress_text as string)
    expect(within(importPolite()).queryByRole('button', { name: WORDS.cancel })).toBeNull()

    current = job('bundle_import_done', 'i1')
    await emit('job.done')
    await within(importPolite()).findByText(current.outcome_text as string)
    await waitFor(() => expect(importButton()).not.toBeDisabled())
  })

  it("an import's action items are listed; a database mismatch links to the Preparation page's index and mapping stages", async () => {
    const acted = detail('import_to_act_on')
    const { router } = await show(view('default'), {
      'POST /deployment/import': () => Response.json(started('bundle_import', 'i1'), { status: 202 }),
      'GET /jobs/i1': () => Response.json(job('bundle_import_to_act_on', 'i1')),
      'GET /deployment/jobs/i1': json(acted),
      'GET /preparation': json(fixture('preparation', 'default')),
      'GET /preparation/genomes/unrecognised': json(fixture('preparation_unrecognised', 'none')),
    }, '/deployment?sample=barcode02')
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.click(importButton())
    const outcome = await within(importPolite()).findByText(job('bundle_import_to_act_on', 'i1').outcome_text as string)
    // Items to act on: a caution, never drawn as done.
    expect(outcome.closest('[data-tone]')).toHaveAttribute('data-tone', 'caution')
    const items = within(await within(importPolite()).findByRole('list', { name: OWN_WORDS.actionItems }))
    for (const item of acted.action_items) expect(items.getByText(item)).toBeInTheDocument()
    expect(within(importPolite()).getByText(WORDS.actionRequired.trim())).toBeInTheDocument()
    const warnings = within(within(importPolite()).getByRole('list', { name: OWN_WORDS.bundleWarnings }))
    for (const w of acted.warnings) expect(warnings.getByText(w)).toBeInTheDocument()
    expect(within(importPolite()).getByText(acted.restart_note as string)).toBeInTheDocument()

    // One link per stage, with the label the server sends, to its item on the Preparation page.
    expect(acted.stage_links.map((l) => l.stage)).toEqual(['build_index', 'generate_mappings'])
    for (const l of acted.stage_links) {
      const link = within(importPolite()).getByRole('link', { name: l.label })
      expect(link.getAttribute('href')).toBe(`/v2/preparation?sample=barcode02#prep-stage-${l.stage}`)
    }
    fireEvent.click(within(importPolite()).getByRole('link', { name: acted.stage_links[1].label }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/preparation'))
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
    // The stage the link names takes the focus once the page has drawn it.
    await waitFor(() => expect(document.activeElement).toBe(document.getElementById('prep-stage-generate_mappings')))
  })

  it('an import whose only item to act on is a warning note is a caution', async () => {
    const note = { sentence: 'SENTINEL the configuration of the bundle was not adopted', level: 'warning' }
    const body = { ...detail('import_done'), notes: [note] }
    await show(view('default'), {
      'POST /deployment/import': () => Response.json(started('bundle_import', 'i1'), { status: 202 }),
      'GET /jobs/i1': () => Response.json({ ...job('bundle_import_to_act_on', 'i1'),
        outcome_text: 'Imported with 1 item to act on.' }),
      'GET /deployment/jobs/i1': json(body),
    })
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.click(importButton())
    // No action items and no warnings: the note alone is what the server counted.
    expect(body.action_items).toEqual([])
    expect(body.warnings).toEqual([])
    await within(importPolite()).findByText(note.sentence)
    const outcome = within(importPolite()).getByText('Imported with 1 item to act on.')
    expect(outcome.closest('[data-tone]')).toHaveAttribute('data-tone', 'caution')
  })

  it("import is refused during a run with the server's sentence", async () => {
    const body = view('refused')
    let shown = body
    const { client } = await show(body, {
      'GET /deployment': () => Response.json(shown),
      'POST /deployment/import': json(fixture('deployment_refusal', 'running'), 409),
    })
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    // The view says why before Import is pressed, and Import waits; Verify does not.
    expect(importSection().getByText(body.import_refused as string)).toBeInTheDocument()
    expect(importButton()).toBeDisabled()
    expect(verifyButton()).not.toBeDisabled()

    // Allowed when the page was read, refused by the server: its sentence is stated.
    shown = view('default')
    await act(async () => { await client.invalidateQueries({ queryKey: keys.deploymentAll }) })
    await waitFor(() => expect(importButton()).not.toBeDisabled())
    fireEvent.click(importButton())
    const refusal = fixture('deployment_refusal', 'running')
    await within(importAssertive()).findByText(refusal.detail)
    expect(within(importAssertive()).getByText(refusal.title)).toBeInTheDocument()
  })

  it("an import that the job refuses because a run started ends failed with the server's sentence", async () => {
    const failed = job('bundle_import_during_run', 'i1')
    await show(view('default'), {
      'POST /deployment/import': () => Response.json(started('bundle_import', 'i1'), { status: 202 }),
      'GET /jobs/i1': () => Response.json(failed),
      'GET /deployment/jobs/i1': json({ ...detail('import_failed'), warnings: [] }),
    })
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.click(importButton())
    const text = await within(importAssertive()).findByText(failed.outcome_text as string)
    expect(text.closest('[data-tone]')).toHaveAttribute('data-tone', 'caution')
  })

  it('a failed import states the reasons the checks gave', async () => {
    const failed = detail('import_failed')
    await show(view('default'), {
      'POST /deployment/import': () => Response.json(started('bundle_import', 'i1'), { status: 202 }),
      'GET /jobs/i1': () => Response.json(job('bundle_import_failed', 'i1')),
      'GET /deployment/jobs/i1': json(failed),
    })
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.click(importButton())
    await within(importAssertive()).findByText(job('bundle_import_failed', 'i1').outcome_text as string)
    const reasons = within(await within(importAssertive()).findByRole('list', { name: OWN_WORDS.bundleWarnings }))
    for (const w of failed.warnings) expect(reasons.getByText(w)).toBeInTheDocument()
    // No next steps after an import that did not happen.
    expect(within(importAssertive()).queryByText(WORDS.nextStepsLabel.trim())).toBeNull()
  })

  it('an interrupted import is stated at the top of the page', async () => {
    const body = view('interrupted')
    await show(body)
    const sentence = within(main()).getByText((body.interrupted as NonNullable<typeof body.interrupted>).sentence)
    // Above the sections, as a danger, not inside the import's notices.
    const firstSection = within(main()).getAllByRole('region')[0]
    expect(sentence.compareDocumentPosition(firstSection) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(sentence.closest('[data-tone]')).toHaveAttribute('data-tone', 'caution')
    expect(within(importPolite()).queryByText((body.interrupted as NonNullable<typeof body.interrupted>).sentence)).toBeNull()
  })

  it('after an import the Preparation, Watchlist and Configuration pages are read again', async () => {
    let current: JobView = checking('i1')
    const { client } = await show(view('default'), {
      'POST /deployment/import': () => Response.json(started('bundle_import', 'i1'), { status: 202 }),
      'GET /jobs/i1': () => Response.json(current),
      'GET /deployment/jobs/i1': json(detail('import_done')),
    })
    const pages = [keys.config, keys.preparation(''), keys.watchlist('')]
    for (const key of pages) client.setQueryData(key, {})
    await waitFor(() => expect(krakenField()).toHaveValue(defaults.kraken_db))
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.click(importButton())
    await within(importPolite()).findByText('SENTINEL checking the bundle')
    expect(pages.map((key) => client.getQueryState(key)?.isInvalidated)).toEqual([false, false, false])
    current = job('bundle_import_done', 'i1')
    // The page reads its job again on its own; no event is needed for the pages to be marked.
    client.invalidateQueries({ queryKey: keys.job('i1') })
    await within(importPolite()).findByText(current.outcome_text as string)
    await waitFor(() => expect(pages.map((key) => client.getQueryState(key)?.isInvalidated)).toEqual([true, true, true]))
  })
})
