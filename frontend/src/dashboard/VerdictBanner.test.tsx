import { act, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { keys } from '../api/queries'
import { FLASH_MS } from '../components/useFlashOnChange'
import { fixture, index } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { toneStyle } from '../theme/tone'
import { DashboardVerdict, VerdictBanner } from './VerdictBanner'

const banner = () => screen.getByRole('region', { name: 'Verdict for all samples' })

async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

describe('VerdictBanner', () => {
  it.each(index.verdict)('renders title and subtitle verbatim for %s', (name) => {
    const { verdict } = fixture('verdict', name)
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe(verdict.title)
    expect(within(banner()).getByText(verdict.subtitle, { normalizer: (s) => s }).textContent).toBe(verdict.subtitle)
  })

  it.each(index.verdict)('uses the tone Python sent for %s', (name) => {
    const { verdict } = fixture('verdict', name)
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    expect(banner().getAttribute('data-tone')).toBe(verdict.tone)
    expect(banner().getAttribute('style')).toContain(toneStyle(verdict.tone).bg)
  })

  it('renders every attribution phrase verbatim for action_required', () => {
    const { verdict } = fixture('verdict', 'action_required')
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    const phrases = verdict.attribution.map((a) => a.phrase).filter((p): p is string => p !== null)
    expect(phrases.length).toBeGreaterThan(0)
    const items = within(banner()).getAllByRole('listitem')
    expect(items.map((li) => li.textContent)).toEqual(phrases)
  })

  it('writes the label Python sends before the attribution phrases', () => {
    const { verdict } = fixture('verdict', 'action_required')
    expect(verdict.attribution_label).toBe('Triggered by:')
    renderWithProviders(<VerdictBanner verdict={{ ...verdict, attribution_label: 'Label as sent:' }} stale={null} />)
    const label = within(banner()).getByText('Label as sent:')
    expect(label.compareDocumentPosition(within(banner()).getByRole('list')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(banner()).not.toHaveTextContent('Triggered by:')
  })

  it('shows the negative-control clause for action_required_negative_control', () => {
    const { verdict } = fixture('verdict', 'action_required_negative_control')
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    const phrase = verdict.attribution[0].phrase as string
    expect(phrase).toContain('also in negative control barcode16 (6 reads, 0.11% of positives)')
    expect(within(banner()).getByRole('listitem').textContent).toBe(phrase)
  })

  it('shows attribution_note when one is sent', () => {
    const { verdict } = fixture('verdict', 'action_required_unreadable_reports')
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    const note = verdict.attribution_note as string
    expect(note).toBe('1 sample not readable this poll, so not screened: barcode05.')
    expect(within(banner()).getByText(note).textContent).toBe(note)
  })

  it('shows attribution_failed_note when attribution failed, in the caution tone with its icon', () => {
    const { verdict } = fixture('verdict', 'action_required_attribution_failed')
    const note = verdict.attribution_failed_note as string
    expect(note).toBe('Sample attribution unavailable \u2014 see the Organisms tab for per-sample counts.')
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    const line = within(banner()).getByText(note).closest('[data-tone]') as HTMLElement
    expect(line).not.toBe(banner())
    expect(line.getAttribute('data-tone')).toBe('caution')
    expect(line.getAttribute('style')).toContain(toneStyle('caution').bg)
    expect(line.querySelector('svg[aria-hidden="true"]')).not.toBeNull()
    expect(line.textContent).toBe(note)
  })

  it('composes no sentence of its own: the text is the sent fields, in Dash order', () => {
    for (const name of index.verdict) {
      const { verdict } = fixture('verdict', name)
      const { unmount } = renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
      const expected = [
        verdict.title, verdict.subtitle,
        ...(verdict.triggering_pathogens.length > 0 ? [`Above threshold: ${verdict.triggering_pathogens.join(', ')}`] : []),
        ...(verdict.attribution_label ? [verdict.attribution_label] : []),
        ...verdict.attribution.map((a) => a.phrase).filter((p): p is string => p !== null),
        ...(verdict.attribution_failed_note ? [verdict.attribution_failed_note] : []),
        ...(verdict.attribution_note ? [verdict.attribution_note] : []),
      ]
      expect(within(banner()).getByTestId('verdict-text').textContent, name).toBe(expected.join(''))
      unmount()
    }
  })

  it('shows both notes when both are sent', () => {
    const { verdict } = fixture('verdict', 'action_required_attribution_failed')
    const both = { ...verdict, attribution_note: '1 sample not readable this poll, so not screened: barcode05.' }
    renderWithProviders(<VerdictBanner verdict={both} stale={null} />)
    const text = within(banner()).getByTestId('verdict-text').textContent as string
    const failedAt = text.indexOf(both.attribution_failed_note as string)
    expect(failedAt).toBeGreaterThan(-1)
    expect(failedAt).toBeLessThan(text.indexOf(both.attribution_note))
  })

  it('names every triggering pathogen after "Above threshold:" when attribution failed, beside the failed-attribution sentence', () => {
    const { verdict } = fixture('verdict', 'action_required_attribution_failed')
    expect(verdict.triggering_pathogens).toEqual(['Bacillus anthracis'])
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    const line = within(banner()).getByTestId('verdict-pathogens')
    expect(line.textContent).toBe('Above threshold: Bacillus anthracis')
    expect(within(line).getByText('Above threshold:').tagName).toBe('STRONG')
    expect(banner()).toHaveTextContent(verdict.attribution_failed_note as string)
  })

  it('names all 12 triggering pathogens of action_required_many, joined as Dash joins them, none cut', () => {
    const { verdict } = fixture('verdict', 'action_required_many')
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    const line = within(banner()).getByTestId('verdict-pathogens')
    expect(verdict.triggering_pathogens).toHaveLength(12)
    expect(line.textContent).toBe(`Above threshold: ${verdict.triggering_pathogens.join(', ')}`)
    expect(line.textContent).not.toContain('more')
  })

  it('has no names line for a verdict without triggering pathogens', () => {
    for (const name of index.verdict) {
      const { verdict } = fixture('verdict', name)
      if (verdict.triggering_pathogens.length > 0) continue
      const { unmount } = renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
      expect(within(banner()).queryByTestId('verdict-pathogens'), name).toBeNull()
      expect(banner(), name).not.toHaveTextContent('Above threshold:')
      unmount()
    }
  })

  it('renders all 12 pathogens of action_required_many without truncation', () => {
    const { verdict } = fixture('verdict', 'action_required_many')
    renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
    const items = within(banner()).getAllByRole('listitem')
    expect(items).toHaveLength(12)
    expect(items.map((li) => li.textContent)).toEqual(verdict.attribution.map((a) => a.phrase))
    for (const name of verdict.triggering_pathogens) expect(banner()).toHaveTextContent(name)
    expect(banner().textContent).not.toContain('…')
  })

  it('has an icon and a word for every tone, so it does not rely on colour', () => {
    for (const name of index.verdict) {
      const { verdict } = fixture('verdict', name)
      const { unmount } = renderWithProviders(<VerdictBanner verdict={verdict} stale={null} />)
      expect(banner().querySelector('svg[aria-hidden="true"]')).not.toBeNull()
      expect(within(banner()).getByText(toneStyle(verdict.tone).word)).toBeInTheDocument()
      unmount()
    }
  })

  it('leads a stale verdict with the "Not current" mark, keeps its tone and dashes its thin border', () => {
    const { verdict } = fixture('verdict', 'action_required')
    const receivedAt = new Date(2026, 10, 27, 7, 45, 1).getTime()
    renderWithProviders(<VerdictBanner verdict={verdict} stale={{ receivedAt }} />)
    const mark = banner().querySelector('[data-stale-mark]') as HTMLElement
    expect(mark).toHaveTextContent(/^Not current, received 07:45:01$/)
    const title = screen.getByRole('heading', { level: 2 })
    expect(mark.compareDocumentPosition(title) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(banner().getAttribute('data-tone')).toBe('danger')
    expect(banner().style.borderTopStyle).toBe('dashed')
    expect(banner().style.borderLeftStyle).toBe('solid')
    expect(banner().querySelector('[aria-live]')).toBeNull()
  })
})

describe('DashboardVerdict', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    installStreamFakes()
  })
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('keeps the last verdict and marks it when a refetch fails', async () => {
    const body = fixture('verdict', 'action_required')
    const { client } = await renderWithData(<DashboardVerdict />, {
      seed: { verdict: body },
      answers: { '/verdict': () => new Response('no', { status: 500 }) },
    })
    expect(banner().querySelector('[data-stale-mark]')).toBeNull()
    await act(async () => {
      void client.invalidateQueries({ queryKey: keys.verdict })
    })
    await advance(10_000)
    expect(banner().querySelector('[data-stale-mark]')).not.toBeNull()
    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('ACTION REQUIRED')
    expect(banner()).toHaveTextContent(body.verdict.subtitle)
  })

  it('shows a skeleton before the first answer, never a default verdict', async () => {
    await renderWithData(<DashboardVerdict />, { answers: { '/verdict': () => new Promise<Response>(() => {}) } })
    expect(document.querySelector('[data-skeleton]')).not.toBeNull()
    expect(screen.queryByRole('heading')).toBeNull()
    expect(screen.queryByRole('region', { name: 'Verdict for all samples' })).toBeNull()
    for (const tone of ['danger', 'caution', 'ok', 'info', 'neutral'] as const) {
      expect(screen.queryByText(toneStyle(tone).word)).toBeNull()
    }
  })

  it('flashes once when the state changes and not when only the epoch changes', async () => {
    const screening = fixture('verdict', 'screening')
    const { client } = await renderWithData(<DashboardVerdict />, { seed: { verdict: screening } })
    expect(banner().hasAttribute('data-flash')).toBe(false)
    await act(async () => {
      client.setQueryData(keys.verdict, { ...screening, epoch: screening.epoch + 1 })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(banner().hasAttribute('data-flash')).toBe(false)
    await act(async () => {
      client.setQueryData(keys.verdict, fixture('verdict', 'action_required'))
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(screen.getByRole('heading', { level: 2 }).textContent).toBe('ACTION REQUIRED')
    expect(banner().hasAttribute('data-flash')).toBe(true)
    await advance(FLASH_MS)
    expect(banner().hasAttribute('data-flash')).toBe(false)
  })
})
