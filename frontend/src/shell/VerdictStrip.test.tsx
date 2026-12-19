import { act, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { keys } from '../api/queries'
import { renderWithData } from '../test/render'
import { flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { toneStyle } from '../theme/tone'
import { VerdictStrip } from './VerdictStrip'

const strip = () => screen.getByRole('link', { name: /verdict/i })

describe('VerdictStrip', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it.each(index.verdict)('shows the title and the tone word for %s', async (name) => {
    const body = fixture('verdict', name)
    await renderWithData(<VerdictStrip />, { seed: { verdict: body } })
    const style = toneStyle(body.verdict.tone)
    expect(strip()).toHaveTextContent(body.verdict.title)
    expect(strip()).toHaveTextContent(style.word)
    expect(strip().getAttribute('style')).toContain(style.bg)
    const pathogens = body.verdict.triggering_pathogens
    expect(strip().getAttribute('title')).toBe(
      [body.verdict.title, ...(pathogens.length ? [pathogens.join(', ')] : []), body.verdict.subtitle].join(' - '))
  })

  it('names the first pathogen and "+11 more" for action_required_many, with the full subtitle in title', async () => {
    const body = fixture('verdict', 'action_required_many')
    await renderWithData(<VerdictStrip />, { seed: { verdict: body } })
    expect(strip()).toHaveTextContent('Organism 000')
    expect(strip()).toHaveTextContent('+11 more')
    expect(strip()).not.toHaveTextContent('Organism 001')
    const title = strip().getAttribute('title') as string
    expect(title).toContain(body.verdict.subtitle)
    for (const name of body.verdict.triggering_pathogens) expect(title).toContain(name)
  })

  it('does not change when the selected sample changes', async () => {
    const body = fixture('verdict', 'action_required')
    // No fetch is stubbed: a request would fail and mark the strip stale.
    const { router } = await renderWithData(<VerdictStrip />, { seed: { verdict: body }, url: '/?sample=barcode01' })
    const before = { text: strip().textContent, title: strip().getAttribute('title') }
    await act(async () => {
      await router.navigate({ to: '/', search: { sample: 'barcode02' } })
    })
    expect(router.state.location.search).toEqual({ sample: 'barcode02' })
    expect({ text: strip().textContent, title: strip().getAttribute('title') }).toEqual(before)
    expect(screen.queryByText('Not current')).toBeNull()
  })

  it('links to the Dashboard', async () => {
    await renderWithData(<VerdictStrip />, { seed: { verdict: fixture('verdict', 'all_clear') }, url: '/catalogue' })
    expect(strip().getAttribute('href')).toBe('/v2/')
  })

  it('announces a change of the verdict title only, and does not take focus', async () => {
    const { client } = await renderWithData(
      <><button type="button">elsewhere</button><VerdictStrip /></>,
      { seed: { verdict: fixture('verdict', 'screening') } },
    )
    const live = document.querySelectorAll('[aria-live]')
    expect(live).toHaveLength(1)
    expect(live[0].textContent).toBe('SCREENING IN PROGRESS')
    const elsewhere = screen.getByRole('button', { name: 'elsewhere' })
    await userEvent.click(elsewhere)
    expect(elsewhere).toHaveFocus()
    await act(async () => {
      client.setQueryData(keys.verdict, fixture('verdict', 'action_required'))
      await new Promise((resolve) => setTimeout(resolve, 0))    // TanStack notifies observers on a timeout
    })
    expect(strip()).toHaveTextContent('ACTION REQUIRED')
    expect(document.querySelectorAll('[aria-live]')[0]).toBe(live[0])     // the same region, updated in place
    expect(live[0].textContent).toBe('ACTION REQUIRED')
    expect(elsewhere).toHaveFocus()
  })

  it('leads a stale verdict with a caution mark at the title size, and dashes its border', async () => {
    uninstallStreamFakes()
    installStreamFakes({ sharing: false })
    await renderWithData(<VerdictStrip />, { seed: { verdict: fixture('verdict', 'all_clear') }, answers: {} })
    await act(async () => flushMicrotasks())                     // the health probe fails: lost
    const mark = strip().querySelector('[data-stale-mark]') as HTMLElement
    expect(mark).not.toBeNull()
    expect(mark.getAttribute('data-tone')).toBe('caution')
    expect(mark.getAttribute('data-size')).toBe('lg')
    expect(mark).toHaveTextContent('Not current')
    const title = screen.getByText('ALL CLEAR', { selector: '.nm-strip-title' })
    expect(mark.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    // The thin border is dashed; the thick left edge stays solid.
    expect(strip().style.borderTopStyle).toBe('dashed')
    expect(strip().style.borderRightStyle).toBe('dashed')
    expect(strip().style.borderBottomStyle).toBe('dashed')
    expect(strip().style.borderLeftStyle).toBe('solid')
    // The tone stays: an ALL CLEAR keeps its colour, and the mark says it is not current.
    expect(strip().getAttribute('style')).toContain(toneStyle('ok').bg)
  })

  it('announces the first verdict and each change through one region mounted before any data', async () => {
    let answer: (r: Response) => void = () => {}
    const { client, container } = await renderWithData(<VerdictStrip />, {
      answers: { '/verdict': () => new Promise<Response>((resolve) => { answer = resolve }) },
    })
    const regions = () => container.querySelectorAll('[aria-live]')
    expect(regions()).toHaveLength(1)
    const region = regions()[0] as HTMLElement
    expect(region.getAttribute('aria-live')).toBe('polite')
    expect(region.getAttribute('aria-atomic')).toBe('true')
    expect(region).toBeEmptyDOMElement()                         // loading: present and empty
    await act(async () => {
      answer(Response.json(fixture('verdict', 'action_required')))
    })
    expect(await screen.findByRole('link', { name: /verdict/i })).toHaveTextContent('ACTION REQUIRED')
    expect(regions()).toHaveLength(1)
    expect(regions()[0]).toBe(region)
    expect(region.textContent).toBe('ACTION REQUIRED')
    await act(async () => {
      client.setQueryData(keys.verdict, fixture('verdict', 'all_clear'))
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    expect(regions()[0]).toBe(region)
    expect(region.textContent).toBe('ALL CLEAR')
    // The visible title is not a second live region.
    expect(screen.getByText('ALL CLEAR', { selector: '.nm-strip-title' }).closest('[aria-live]')).toBeNull()
  })

  it('keeps the region empty while the verdict failed with no data', async () => {
    const { container } = await renderWithData(<VerdictStrip />, {
      seed: {},
      answers: { '/verdict': () => new Response('no', { status: 500 }) },
    })
    const region = container.querySelector('[aria-live]') as HTMLElement
    expect(region).not.toBeNull()
    expect(region).toBeEmptyDOMElement()
  })
})
