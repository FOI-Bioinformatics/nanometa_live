import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobView } from '../api/client'
import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { json, requests } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { emitEvent, jobAs, showWatchlist, watchlistMain as main, watchlistView as view } from '../test/watchlist'
import { OWN_WORDS, WORDS } from './words'

const polite = () => screen.getByRole('status', { name: OWN_WORDS.importNotices })
const assertive = () => screen.getByRole('alert', { name: OWN_WORDS.importNotices })

async function openFiles() {
  fireEvent.click(within(main()).getByRole('button', { name: WORDS.filesTitle }))
  return within(main()).getByRole('region', { name: WORDS.filesTitle })
}

/** The import's file input (its label is Dash's "Import YAML Watchlist"). */
const fileInput = (files: HTMLElement) => within(files).getByLabelText(WORDS.importYaml) as HTMLInputElement

function choose(input: HTMLInputElement, file: File) {
  fireEvent.change(input, { target: { files: [file] } })
}

/** The init of every POST /watchlist/imports, with its URL. */
function imports(fetch: ReturnType<typeof vi.fn>) {
  return fetch.mock.calls
    .filter(([input, init]) => (init as RequestInit | undefined)?.method === 'POST' && String(input).startsWith('/api/v1/watchlist/imports'))
    .map(([input, init]) => ({ url: new URL(String(input), 'http://127.0.0.1'), init: init as RequestInit }))
}

const started = (id: string) => ({ job: { ...fixture('watchlist_job_started', 'import').job, id } })

describe('Import YAML Watchlist', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it('Import sends the file as the body and follows the job; an existing name offers Replace', async () => {
    const exists = fixture('watchlist_job_refusal', 'exists')
    const running: JobView = { ...jobAs('watchlist_import_done', 'imp1'), state: 'running', ended_at: null, outcome_text: null }
    let job = running
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/imports': (url) => (url.searchParams.get('replace') === 'true'
        ? Response.json(started('imp1'), { status: 202 })
        : Response.json(exists, { status: 409 })),
      'GET /jobs/imp1': () => Response.json(job),
    })
    const files = await openFiles()
    const file = new File(['version: "2.0"\npathogens: []\n'], 'imported_survey.yaml', { type: 'application/x-yaml' })
    choose(fileInput(files), file)

    await waitFor(() => expect(imports(fetch)).toHaveLength(1))
    const first = imports(fetch)[0]
    expect(first.url.pathname).toBe('/api/v1/watchlist/imports')
    expect(first.url.searchParams.get('name')).toBe('imported_survey.yaml')
    expect(first.url.searchParams.has('replace')).toBe(false)
    // The file's bytes are the body, sent as they are.
    expect(first.init.body).toBe(file)
    expect((first.init.headers as Record<string, string>)['Content-Type']).toBe('application/x-yaml')

    // The offer: the server's title and sentence (ruling L: decided in
    // Python, naming the file as the server would write it, no folder).
    await waitFor(() => expect(within(assertive()).getByText(exists.title)).toBeInTheDocument())
    expect(within(assertive()).getByText(exists.detail)).toBeInTheDocument()
    expect(exists.detail).toContain("'imported_survey.yaml'")
    expect(exists.detail).not.toContain('/')
    fireEvent.click(within(assertive()).getByRole('button', { name: WORDS.replaceExisting }))

    await waitFor(() => expect(imports(fetch)).toHaveLength(2))
    expect(imports(fetch)[1].url.searchParams.get('replace')).toBe('true')
    expect(imports(fetch)[1].url.searchParams.get('name')).toBe('imported_survey.yaml')
    expect(imports(fetch)[1].init.body).toBe(file)
    await waitFor(() => expect(within(polite()).getByText(running.progress_text as string)).toBeInTheDocument())
    expect(within(assertive()).queryByText(exists.title)).toBeNull()
    // The import cannot be cancelled: no Cancel is offered, and no second import while it runs.
    expect(within(polite()).queryByRole('button', { name: WORDS.cancel })).toBeNull()
    expect(fileInput(files)).toBeDisabled()

    const pageReads = requests(fetch, 'GET /watchlist').length
    job = jobAs('watchlist_import_done', 'imp1')
    await emitEvent('job.done')
    await waitFor(() => expect(within(polite()).getByText(job.outcome_text as string)).toBeInTheDocument())
    // The page is read again once the job ended.
    await waitFor(() => expect(requests(fetch, 'GET /watchlist').length).toBeGreaterThan(pageReads))
    expect(fileInput(files)).not.toBeDisabled()
  })

  it('Cancel on the replace offer sends nothing more', async () => {
    const { fetch } = await showWatchlist(view('default'), {
      'POST /watchlist/imports': json(fixture('watchlist_job_refusal', 'exists'), 409),
    })
    const files = await openFiles()
    choose(fileInput(files), new File(['x'], 'imported_survey.yaml'))
    await waitFor(() => expect(within(assertive()).getByRole('button', { name: WORDS.replaceExisting })).toBeInTheDocument())
    fireEvent.click(within(assertive()).getByRole('button', { name: WORDS.cancel }))
    expect(within(assertive()).queryByRole('button', { name: WORDS.replaceExisting })).toBeNull()
    expect(imports(fetch)).toHaveLength(1)
  })

  it.each(['too_large', 'builtin_collision', 'invalid_name'])('a refusal (%s) states its title and sentence', async (code) => {
    const refusal = fixture('watchlist_job_refusal', code)
    await showWatchlist(view('default'), { 'POST /watchlist/imports': json(refusal, 409) })
    const files = await openFiles()
    choose(fileInput(files), new File(['x'], 'clinical_pathogens.yaml'))
    await waitFor(() => expect(within(assertive()).getByText(refusal.detail)).toBeInTheDocument())
    expect(within(assertive()).getByText(refusal.title)).toBeInTheDocument()
    expect(within(assertive()).queryByRole('button', { name: WORDS.replaceExisting })).toBeNull()
  })

  it('a failed import states the outcome assertively', async () => {
    const failed = jobAs('watchlist_import_invalid', 'imp2')
    await showWatchlist(view('default'), {
      'POST /watchlist/imports': json(started('imp2'), 202),
      'GET /jobs/imp2': json(failed),
    })
    const files = await openFiles()
    choose(fileInput(files), new File(['x'], 'broken.yaml'))
    await waitFor(() => expect(within(assertive()).getByText(failed.outcome_text as string)).toBeInTheDocument())
  })

  it('a 403 offers Reload only when reload is true', async () => {
    await showWatchlist(view('default'), {
      'POST /watchlist/imports': json({ detail: 'Refused: restart.', code: 'restart', reload: true }, 403),
    })
    const files = await openFiles()
    choose(fileInput(files), new File(['x'], 'a.yaml'))
    await waitFor(() => expect(within(assertive()).getByText('Refused: restart.')).toBeInTheDocument())
    expect(within(assertive()).getByRole('button', { name: 'Reload' })).toBeInTheDocument()
    expect(await axeViolations(files)).toEqual([])
  })
})
