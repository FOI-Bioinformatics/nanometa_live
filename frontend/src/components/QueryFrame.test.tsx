import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { useSamples } from '../api/queries'
import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { QueryFrame } from './QueryFrame'

function Samples() {
  const query = useSamples()
  return (
    <QueryFrame
      query={query}
      errorText="The sample list could not be loaded"
      emptyText="No samples in this results folder yet"
      isEmpty={(d) => d.samples.length === 0}
    >
      {(d) => <p>{d.samples.map((s) => s.name).join(',')}</p>}
    </QueryFrame>
  )
}

const two = fixture('samples', 'two')
const ok = (body: unknown) => () => Response.json(body)
const fail = () => new Response('no', { status: 500 })

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

describe('QueryFrame', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('shows a skeleton until the first answer, then the data', async () => {
    installStreamFakes()
    let answer: (r: Response) => void = () => {}
    const { container } = await renderWithData(<Samples />, {
      answers: { '/samples': () => new Promise<Response>((resolve) => { answer = resolve }) },
    })
    expect(container.querySelector('[data-skeleton]')).not.toBeNull()
    await act(async () => answer(Response.json(two)))
    await advance(0)
    expect(screen.getByText('barcode01,barcode02')).toBeInTheDocument()
    expect(container.querySelector('[data-skeleton]')).toBeNull()
  })

  it('shows the empty text for an empty answer', async () => {
    installStreamFakes()
    await renderWithData(<Samples />, { seed: { samples: { ...two, samples: [] } } })
    expect(screen.getByText('No samples in this results folder yet')).toBeInTheDocument()
  })

  it('shows the error text and a Retry that asks again when there is no data', async () => {
    installStreamFakes()
    let calls = 0
    await renderWithData(<Samples />, {
      answers: { '/samples': () => (++calls > 3 ? Response.json(two) : fail()) },
    })
    await advance(10_000)                       // the first request and its two retries
    expect(calls).toBe(3)
    expect(screen.getByText('The sample list could not be loaded')).toBeInTheDocument()
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await advance(0)
    expect(screen.getByText('barcode01,barcode02')).toBeInTheDocument()
  })

  it('disables Retry and shows "Retrying" while the retry is in flight', async () => {
    installStreamFakes()
    let calls = 0
    let answer: (r: Response) => void = () => {}
    await renderWithData(<Samples />, {
      answers: {
        '/samples': () => (++calls > 3 ? new Promise<Response>((resolve) => { answer = resolve }) : fail()),
      },
    })
    await advance(10_000)
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
    await user.click(screen.getByRole('button', { name: 'Retry' }))
    await advance(0)
    const button = screen.getByRole('button', { name: 'Retrying' })
    expect(button).toBeDisabled()
    expect(screen.getByText('The sample list could not be loaded')).toBeInTheDocument()
    await act(async () => answer(Response.json(two)))
    await advance(0)
    expect(screen.getByText('barcode01,barcode02')).toBeInTheDocument()
  })

  it('keeps the last data with a mark giving the time it was received when a refetch failed', async () => {
    installStreamFakes()
    vi.setSystemTime(new Date(2026, 10, 27, 8, 15, 0))
    const { client, container } = await renderWithData(<Samples />, {
      seed: { samples: two },
      answers: { '/samples': fail },
    })
    expect(screen.queryByText('Not current')).toBeNull()
    await act(async () => {
      void client.invalidateQueries()
    })
    await advance(10_000)
    expect(container.querySelector('[data-stale-mark]')).toHaveTextContent(/^Not current, received 08:15:00$/)
    expect(screen.getByText('barcode01,barcode02')).toBeInTheDocument()
  })

  it('keeps the last data with the stale text while the connection is lost, not while polling', async () => {
    installStreamFakes({ sharing: false })
    let healthy = true
    await renderWithData(<Samples />, {
      seed: { samples: two },
      answers: {
        '/health': () => (healthy ? Response.json({ status: 'ok' }) : fail()),
        '/samples': ok(two),
      },
    })
    await advance(0)
    await flushMicrotasks()
    expect(screen.queryByText('Not current')).toBeNull()      // polling: refreshed, not stale
    healthy = false
    await advance(10_000)
    await flushMicrotasks()
    expect(screen.getByText('Not current')).toBeInTheDocument()
    expect(screen.getByText('barcode01,barcode02')).toBeInTheDocument()
  })
})
