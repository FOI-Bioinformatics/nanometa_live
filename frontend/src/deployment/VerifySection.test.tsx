import { fireEvent, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { JobView } from '../api/client'
import {
  bundleField, detail, emit, job, krakenField, show, started, verifyAssertive, verifyButton, verifyPolite, view,
} from '../test/deployment'
import { json, requests } from '../test/serve'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

const BUNDLE = '/data/bundles/field.tar.gz'
const toneOf = (el: HTMLElement) => el.closest('[data-tone]')?.getAttribute('data-tone')

describe('VerifySection', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  it("verify states safe, importable with warnings, or not importable, with the detail's lists", async () => {
    const outcomes = ['bundle_verify_safe', 'bundle_verify_warnings', 'bundle_verify_blocked']
    const details = ['verify_safe', 'verify_warnings', 'verify_blocked']
    let n = 0
    const { fetch } = await show(view('default'), {
      'POST /deployment/verify': () => { n += 1; return Response.json(started('bundle_verify', `v${n}`), { status: 202 }) },
      'GET /jobs/v1': () => Response.json(job(outcomes[0], 'v1')),
      'GET /jobs/v2': () => Response.json(job(outcomes[1], 'v2')),
      'GET /jobs/v3': () => Response.json(job(outcomes[2], 'v3')),
      'GET /deployment/jobs/v1': json(detail(details[0])),
      'GET /deployment/jobs/v2': json(detail(details[1])),
      'GET /deployment/jobs/v3': json(detail(details[2])),
    })
    // Verify needs a bundle; the Kraken2 folder is optional for it.
    expect(verifyButton()).toBeDisabled()
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.change(krakenField(), { target: { value: '' } })
    expect(verifyButton()).not.toBeDisabled()

    // Safe: the outcome, plain (green is reserved), and no list.
    fireEvent.click(verifyButton())
    await waitFor(() => expect(requests(fetch, 'POST /deployment/verify').map((r) => r.body))
      .toEqual([{ bundle: BUNDLE, kraken_db: null }]))
    const safe = await within(verifyPolite()).findByText(job(outcomes[0], 'v1').outcome_text as string)
    await waitFor(() => expect(toneOf(safe)).toBe('neutral'))
    expect(within(verifyPolite()).queryByRole('list')).toBeNull()

    // Importable with warnings: Dash's heading and the warnings, a caution.
    fireEvent.click(verifyButton())
    const warned = await within(verifyPolite()).findByText(job(outcomes[1], 'v2').outcome_text as string)
    await within(verifyPolite()).findByText(WORDS.importableWithWarnings)
    const warnings = within(within(verifyPolite()).getByRole('list', { name: OWN_WORDS.bundleWarnings }))
    for (const w of detail(details[1]).warnings) expect(warnings.getByText(w)).toBeInTheDocument()
    expect(toneOf(warned)).toBe('caution')

    // Not importable: Dash's heading, the problems, its advice, and the warnings beside them.
    fireEvent.click(verifyButton())
    const blocked = await within(verifyPolite()).findByText(job(outcomes[2], 'v3').outcome_text as string)
    await within(verifyPolite()).findByText(WORDS.notImportable)
    const problems = within(within(verifyPolite()).getByRole('list', { name: OWN_WORDS.verifyBlockers }))
    for (const b of detail(details[2]).blockers) expect(problems.getByText(b)).toBeInTheDocument()
    expect(within(verifyPolite()).getByText(WORDS.fixIssues)).toBeInTheDocument()
    for (const w of detail(details[2]).warnings) {
      expect(within(within(verifyPolite()).getByRole('list', { name: OWN_WORDS.bundleWarnings })).getByText(w))
        .toBeInTheDocument()
    }
    expect(toneOf(blocked)).toBe('caution')
    expect(within(verifyPolite()).queryByText(WORDS.importableWithWarnings)).toBeNull()
  })

  it('a verification shows progress and Cancel, and states its cancel', async () => {
    let current: JobView = { ...job('bundle_verify_safe', 'v1'), state: 'running', ended_at: null,
      outcome_text: null, progress_text: 'SENTINEL extracting' }
    const { fetch } = await show(view('default'), {
      'POST /deployment/verify': () => Response.json(started('bundle_verify', 'v1'), { status: 202 }),
      'GET /jobs/v1': () => Response.json(current),
      'POST /jobs/v1/cancel': () => Response.json(current, { status: 202 }),
    })
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.click(verifyButton())
    await within(verifyPolite()).findByText('SENTINEL extracting')
    // One deployment job at a time: Import and Verify wait while it runs.
    expect(verifyButton()).toBeDisabled()
    fireEvent.click(within(verifyPolite()).getByRole('button', { name: WORDS.cancel }))
    await waitFor(() => expect(requests(fetch, 'POST /jobs/v1/cancel')).toHaveLength(1))
    current = { ...current, state: 'cancelled', ended_at: '2026-12-01T08:00:31+00:00', progress_text: null,
      outcome_text: 'SENTINEL verification cancelled' }
    await emit('job.done')
    await within(verifyPolite()).findByText('SENTINEL verification cancelled')
    expect(within(verifyAssertive()).queryByText('SENTINEL verification cancelled')).toBeNull()
    await waitFor(() => expect(verifyButton()).not.toBeDisabled())
  })

  it('the outcome names the bundle and folder checked, and goes when either field changes', async () => {
    const safe = job('bundle_verify_safe', 'v1').outcome_text as string
    await show(view('default'), {
      'POST /deployment/verify': () => Response.json(started('bundle_verify', 'v1'), { status: 202 }),
      'GET /jobs/v1': () => Response.json(job('bundle_verify_safe', 'v1')),
      'GET /deployment/jobs/v1': json({ ...detail('verify_safe'), path: BUNDLE }),
    })
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.change(krakenField(), { target: { value: '/data/db' } })
    for (const [field, value] of [[bundleField, '/data/bundles/other.tar.gz'], [krakenField, '/data/other']] as const) {
      fireEvent.click(verifyButton())
      await within(verifyPolite()).findByText(safe)
      await within(verifyPolite()).findByText(BUNDLE)
      expect(within(verifyPolite()).getByText('/data/db')).toBeInTheDocument()
      const was = (field() as HTMLInputElement).value
      fireEvent.change(field(), { target: { value } })
      await waitFor(() => expect(within(verifyPolite()).queryByText(safe)).toBeNull())
      fireEvent.change(field(), { target: { value: was } })
    }
  })

  it('a verification that ends after the fields changed names what it checked', async () => {
    let current: JobView = { ...job('bundle_verify_safe', 'v1'), state: 'running', ended_at: null,
      outcome_text: null, progress_text: 'SENTINEL extracting' }
    await show(view('default'), {
      'POST /deployment/verify': () => Response.json(started('bundle_verify', 'v1'), { status: 202 }),
      'GET /jobs/v1': () => Response.json(current),
      'GET /deployment/jobs/v1': json({ ...detail('verify_safe'), path: BUNDLE }),
    })
    fireEvent.change(bundleField(), { target: { value: BUNDLE } })
    fireEvent.change(krakenField(), { target: { value: '' } })
    fireEvent.click(verifyButton())
    await within(verifyPolite()).findByText('SENTINEL extracting')
    fireEvent.change(bundleField(), { target: { value: '/data/bundles/other.tar.gz' } })
    expect(within(verifyPolite()).getByText('SENTINEL extracting')).toBeInTheDocument()
    current = job('bundle_verify_safe', 'v1')
    await emit('job.done')
    await within(verifyPolite()).findByText(BUNDLE)
    expect(within(verifyPolite()).getByText(OWN_WORDS.noFolderChecked)).toBeInTheDocument()
  })
})
