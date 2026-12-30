import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import type { ValidationConsensusResponse } from '../api/client'
import { COALESCE_MS } from '../api/refresh'
import { fixture } from '../test/fixtures'
import { renderApp, type Answers } from '../test/render'
import { FakeEventSource, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { OWN_WORDS, WORDS } from './words'

type View = ValidationConsensusResponse['consensus']
type Row = View['rows'][number]

const populated = fixture('validation_consensus', 'populated')

function answers(extra: Answers): Answers {
  return {
    '/run/status': () => Response.json(fixture('run_status', 'running_batch')),
    '/verdict': () => Response.json(fixture('verdict', 'action_required')),
    '/samples': () => Response.json(fixture('samples', 'two')),
    '/alerts': () => Response.json(fixture('alerts', 'empty')),
    '/run/readiness': () => Response.json(fixture('readiness', 'ready')),
    '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
    ...extra,
  }
}

const main = () => screen.getByRole('main')
const count = (url: string) => vi.mocked(fetch).mock.calls.filter((c) => String(c[0]) === url).length
const part = () => main().querySelector('[data-val-part="consensus"]') as HTMLElement
const options = (el: HTMLElement) => [...el.querySelectorAll('option:not([disabled])')].map((o) => [o.getAttribute('value'), o.textContent])

async function emit(type: string) {
  await act(async () => {
    FakeEventSource.instances[0].emit(type)
    await vi.advanceTimersByTimeAsync(COALESCE_MS)
  })
}

function withView(fields: Partial<View>, base: ValidationConsensusResponse = populated): ValidationConsensusResponse {
  return { ...base, consensus: { ...base.consensus, ...fields } }
}

/** The style attribute of `el` and of every element inside it. */
function styles(el: HTMLElement): string {
  return [el, ...el.querySelectorAll<HTMLElement>('[style]')].map((n) => n.getAttribute('style') ?? '').join(' ')
}

describe('Consensus tab', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    uninstallStreamFakes()
    vi.useRealTimers()
  })

  it('the Consensus tab lists results by sample, defaults to the first with a sequence, and shows the badges, levels and caption verbatim', async () => {
    const rows: Row[] = populated.consensus.rows.map((r) => ({
      ...r,
      label: `SENTINEL ${r.label}`,
      caption: r.caption ? `SENTINEL caption ${r.key}` : '',
      badges: r.badges.map((b) => ({ ...b, label: `SENTINEL ${b.label}`, text: `SENTINEL ${b.text}` })),
      caution_text: r.caution_text ? 'SENTINEL caution sentence' : null,
    }))
    const body = withView({
      rows,
      groups: populated.consensus.groups.map((g) => ({ ...g, label: `SENTINEL ${g.label}` })),
      // Python's default, not the browser's: the second sample's caution row.
      default_key: 'barcode02|1639',
    })
    const { router } = await renderApp({
      url: '/validation?tab=consensus', answers: answers({ '/validation/consensus': () => Response.json(body) }),
    })
    const sampleSelect = await within(main()).findByRole('combobox', { name: OWN_WORDS.consensusSample })
    const organism = within(main()).getByRole('combobox', { name: OWN_WORDS.consensusOrganism })
    expect(within(main()).getByRole('group', { name: WORDS.consensusChoice })).toBeInTheDocument()
    expect(options(sampleSelect)).toEqual(body.consensus.groups.map((g) => [g.sample, g.label]))
    expect(sampleSelect).toHaveValue('barcode02')
    expect(organism).toHaveValue('barcode02|1639')
    expect(options(organism)).toEqual(rows.filter((r) => r.sample_id === 'barcode02').map((r) => [r.key, r.label]))
    // The badges in Python's order with Python's levels; a caution says so in words.
    const shown = rows.find((r) => r.key === 'barcode02|1639')!
    const badges = [...part().querySelectorAll('[data-consensus-badge]')]
    expect(badges.map((b) => [b.getAttribute('data-level'), b.textContent])).toEqual(
      shown.badges.map((b) => [b.level, `${b.text}${b.label}`]))
    const caution = badges.find((b) => b.getAttribute('data-level') === 'caution') as HTMLElement
    expect(caution.getAttribute('data-tone')).toBe('caution')
    expect(caution).toHaveAccessibleDescription('SENTINEL caution sentence')
    expect(within(part()).getByText('SENTINEL caution sentence')).toBeInTheDocument()
    expect(within(part()).getByText('SENTINEL caption barcode02|1639')).toBeInTheDocument()
    expect(styles(part())).not.toMatch(/tone-(ok|danger)/)
    // Choosing a sample chooses its first result, in Python's order.
    await userEvent.selectOptions(sampleSelect, 'barcode04')
    await waitFor(() => expect((router.state.location.search as Record<string, unknown>).consensus).toBe('barcode04|1392'))
    expect(organism).toHaveValue('barcode04|1392')
    // A chosen result that has left the view is stated; nothing is shown in its place.
    await act(async () => {
      await router.navigate({ to: '/validation', search: { tab: 'consensus', consensus: 'barcode09|1' } })
    })
    expect(within(main()).getByText(OWN_WORDS.resultGone)).toBeInTheDocument()
    expect(part().querySelectorAll('[data-consensus-badge]')).toHaveLength(0)
  })

  it("a result without a consensus shows Python's warning and no download", async () => {
    const rows = populated.consensus.rows.map((r) => (r.key === 'barcode03|562' ? { ...r, warning: 'SENTINEL no consensus warning' }
      : r.key === 'barcode02|263' ? { ...r, fasta_note: 'SENTINEL not on disk' } : r))
    const body = withView({ rows })
    const { unmount } = await renderApp({
      url: '/validation?tab=consensus&consensus=barcode03%7C562',
      answers: answers({ '/validation/consensus': () => Response.json(body) }),
    })
    const warning = await within(main()).findByText('SENTINEL no consensus warning')
    expect(warning.closest('[data-tone]')?.getAttribute('data-tone')).toBe('caution')
    expect(part().querySelectorAll('[data-consensus-badge]')).toHaveLength(0)
    expect(within(main()).queryByRole('link', { name: new RegExp(`^${WORDS.downloadFasta}`) })).toBeNull()
    unmount()
    // A sequence whose FASTA is not on disk: Python's sentence, no download.
    await renderApp({
      url: '/validation?tab=consensus&consensus=barcode02%7C263',
      answers: answers({ '/validation/consensus': () => Response.json(body) }),
    })
    expect(await within(main()).findByText('SENTINEL not on disk')).toBeInTheDocument()
    expect(part().querySelectorAll('[data-consensus-badge]').length).toBeGreaterThan(0)
    expect(within(main()).queryByRole('link', { name: new RegExp(`^${WORDS.downloadFasta}`) })).toBeNull()
  })

  it('the FASTA download link names the organism', async () => {
    const one = fixture('validation_consensus', 'one_sample')
    // A sample whose name needs encoding as a path segment.
    const body = withView({
      rows: one.consensus.rows.map((r) => ({ ...r, sample_id: 'bar code/2', key: `bar code/2|${r.taxid}` })),
      groups: one.consensus.groups.map((g) => ({ ...g, sample: 'bar code/2' })),
      default_key: `bar code/2|${one.consensus.rows[0].taxid}`,
    }, one)
    await renderApp({
      url: '/validation?tab=consensus&sample=bar%20code%2F2',
      answers: answers({ '/samples/bar%20code%2F2/validation/consensus': () => Response.json(body) }),
    })
    const row = body.consensus.rows[0]
    const link = await within(main()).findByRole('link', { name: `${WORDS.downloadFasta}: ${row.label}` })
    expect(link.getAttribute('href')).toBe(`/api/v1/samples/bar%20code%2F2/validation/${row.taxid}/consensus.fasta`)
    expect(link).toHaveAttribute('download')
  })

  it('the consensus empty states follow the diagnosis', async () => {
    for (const name of ['disabled', 'no_folder']) {
      const body = fixture('validation_consensus', name)
      const diagnosis = body.consensus.diagnosis!
      const { unmount } = await renderApp({
        url: '/validation?tab=consensus', answers: answers({ '/validation/consensus': () => Response.json(body) }),
      })
      const title = await within(main()).findByText(diagnosis.title)
      expect(title.closest('[data-diagnosis]')?.getAttribute('data-diagnosis'), name).toBe(diagnosis.code)
      expect(title.closest('[data-diagnosis]'), name).toHaveTextContent(diagnosis.headline)
      expect(within(main()).queryByRole('combobox', { name: OWN_WORDS.consensusSample }), name).toBeNull()
      unmount()
    }
    for (const name of ['not_generated', 'sample_without_results']) {
      const base = fixture('validation_consensus', name)
      const body = withView({ consensus_title: `SENTINEL title ${name}`, consensus_message: `SENTINEL message ${name}` }, base)
      const sample = base.consensus.sample
      const path = sample === 'All Samples' ? '/validation/consensus' : `/samples/${sample}/validation/consensus`
      const url = sample === 'All Samples' ? '/validation?tab=consensus' : `/validation?tab=consensus&sample=${sample}`
      const { unmount } = await renderApp({ url, answers: answers({ [path]: () => Response.json(body) }) })
      const title = await within(main()).findByText(`SENTINEL title ${name}`)
      const box = title.closest('[data-consensus-state]') as HTMLElement
      expect(box.getAttribute('data-consensus-state'), name).toBe(base.consensus.consensus_state)
      expect(box, name).toHaveTextContent(`SENTINEL message ${name}`)
      expect(styles(box), name).not.toMatch(/tone-(ok|danger)/)
      unmount()
    }
    const error = withView({ message: 'SENTINEL consensus error' }, fixture('validation_consensus', 'error'))
    await renderApp({ url: '/validation?tab=consensus', answers: answers({ '/validation/consensus': () => Response.json(error) }) })
    expect(await within(main()).findByRole('alert')).toHaveTextContent('SENTINEL consensus error')
  })

  it('the Consensus tab reads only its own route: the banner comes from it', async () => {
    const body = withView({ scope_text: 'SENTINEL consensus scope', criteria_text: 'SENTINEL consensus criteria' })
    await renderApp({ url: '/validation?tab=consensus', answers: answers({ '/validation/consensus': () => Response.json(body) }) })
    const banner = await within(main()).findByRole('region', { name: WORDS.bannerTitle })
    await waitFor(() => expect(banner).toHaveTextContent('SENTINEL consensus scope'))
    expect(banner).toHaveTextContent('SENTINEL consensus criteria')
    const tabs = within(main()).getByRole('group', { name: OWN_WORDS.subTabs })
    expect(tabs.querySelector('[aria-current="page"]')).toHaveTextContent(WORDS.tabConsensus)
    // The consensus is of the run so far: no view choice is offered.
    expect(within(main()).queryByRole('radio', { name: WORDS.viewBatch })).toBeNull()
    for (const type of ['results.changed', 'config.changed', 'samples.changed', 'run.status']) await emit(type)
    expect(vi.mocked(fetch).mock.calls.map((c) => String(c[0])).filter((u) => /\/validation(\/coverage)?(\?|$)/.test(u))).toEqual([])
  })

  it("under the single-batch view the consensus states the API's run-so-far sentence", async () => {
    const body = withView({ horizon_note: 'SENTINEL run so far' })
    await renderApp({
      url: '/validation?tab=consensus&view=batch&batch=2',
      answers: answers({
        '/validation/consensus': () => Response.json(populated),
        '/validation/consensus?view=batch': () => Response.json(body),
      }),
    })
    expect(await within(main()).findByText('SENTINEL run so far')).toBeInTheDocument()
    // The view alone is asked for: the rows are the run so far in either view.
    expect(count('/api/v1/validation/consensus?view=batch')).toBe(1)
    expect(count('/api/v1/validation/consensus')).toBe(0)
    expect(options(within(main()).getByRole('combobox', { name: OWN_WORDS.consensusOrganism }))).not.toEqual([])
  })

  it('results.changed, config.changed, samples.changed and run.status refetch the consensus', async () => {
    await renderApp({ url: '/validation?tab=consensus', answers: answers({ '/validation/consensus': () => Response.json(populated) }) })
    await within(main()).findByRole('combobox', { name: OWN_WORDS.consensusSample })
    expect(count('/api/v1/validation/consensus')).toBe(1)
    let n = 1
    for (const type of ['results.changed', 'config.changed', 'samples.changed', 'run.status']) {
      await emit(type)
      n += 1
      expect(count('/api/v1/validation/consensus'), type).toBe(n)
    }
    await emit('verdict.changed')
    expect(count('/api/v1/validation/consensus')).toBe(n)
  })
})
