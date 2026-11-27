import { act, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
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
    expect(strip().getAttribute('title')).toBe(`${body.verdict.title} - ${body.verdict.subtitle}`)
  })

  it('names the first pathogen and "+11 more" for action_required_many, with the full subtitle in title', async () => {
    const body = fixture('verdict', 'action_required_many')
    await renderWithData(<VerdictStrip />, { seed: { verdict: body } })
    expect(strip()).toHaveTextContent('Organism 000')
    expect(strip()).toHaveTextContent('+11 more')
    expect(strip()).not.toHaveTextContent('Organism 001')
    expect(strip().getAttribute('title')).toContain(body.verdict.subtitle)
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

  it('is announced politely when it changes, without taking focus', async () => {
    await renderWithData(<VerdictStrip />, { seed: { verdict: fixture('verdict', 'screening') } })
    const region = strip().closest('[aria-live]') as HTMLElement
    expect(region.getAttribute('aria-live')).toBe('polite')
    expect(document.activeElement).toBe(document.body)
  })
})
