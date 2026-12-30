// What a tick of the clock draws again on the Quality Control page: the age
// of the stage strip, not the cards or the table of every sample.

import { act, screen, within } from '@testing-library/react'
import { Profiler, type ComponentType } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderApp } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { WORDS } from './words'

const drawn = vi.hoisted(() => ({ table: 0, cards: 0 }))

/** The component inside a Profiler that counts each commit in which it was drawn. */
function counted<P extends object>(name: keyof typeof drawn, Part: ComponentType<P>) {
  return (props: P) => <Profiler id={name} onRender={() => { drawn[name] += 1 }}><Part {...props} /></Profiler>
}
vi.mock('./QcSampleTable', async (original) => {
  const m = await original<typeof import('./QcSampleTable')>()
  return { ...m, QcSampleBreakdown: counted('table', m.QcSampleBreakdown) }
})
vi.mock('./QualityCards', async (original) => {
  const m = await original<typeof import('./QualityCards')>()
  return { ...m, QualityCards: counted('cards', m.QualityCards) }
})

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  installStreamFakes()
})
afterEach(() => {
  uninstallStreamFakes()
  vi.useRealTimers()
})

it('five seconds of the clock advance the age and draw neither the table nor the cards again', async () => {
  const body = fixture('qc', 'all_samples')
  const samples = { ...fixture('samples', 'two'), server_time: (body.view.stage?.data_changed_at as number) + 10 }
  await renderApp({
    url: '/qc',
    seed: { samples },
    answers: {
      '/qc': () => Response.json(body),
      '/qc/samples': () => Response.json(fixture('qc_samples', 'every_status')),
      '/samples': () => Response.json(samples),
      '/verdict': () => Response.json(fixture('verdict', 'all_clear')),
    },
  })
  const main = within(screen.getByRole('main'))
  await main.findByRole('heading', { name: WORDS.breakdownTitle })
  await main.findByRole('region', { name: WORDS.baseQuality })
  await act(async () => { await vi.advanceTimersByTimeAsync(5_000) })   // the first load and its retries are over
  const seconds = () => Number(/^(\d+)s$/.exec(document.querySelector('.nm-qc-strip [data-band]')?.textContent ?? '')?.[1])
  const before = seconds()
  expect(drawn.table).toBeGreaterThan(0)
  expect(drawn.cards).toBeGreaterThan(0)
  drawn.table = 0
  drawn.cards = 0
  for (let i = 0; i < 5; i++) await act(async () => { await vi.advanceTimersByTimeAsync(1_000) })
  expect(seconds()).toBeGreaterThanOrEqual(before + 5)
  expect(drawn).toEqual({ table: 0, cards: 0 })
})
