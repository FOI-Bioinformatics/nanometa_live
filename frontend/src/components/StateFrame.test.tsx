import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../test/render'
import { StaleMark, StateFrame } from './StateFrame'

/** 14:32:05 local time on 27 November 2026. */
const AT = new Date(2026, 10, 27, 14, 32, 5).getTime()

describe('StateFrame', () => {
  it('shows a skeleton while loading and no spinner', () => {
    const { container } = renderWithProviders(
      <StateFrame state="loading"><p>content</p></StateFrame>,
    )
    expect(container.querySelector('[data-skeleton]')).not.toBeNull()
    expect(container.querySelector('.mantine-Loader-root')).toBeNull()
    expect(screen.queryByRole('progressbar')).toBeNull()
    expect(screen.queryByText('content')).toBeNull()
  })

  it('keeps children visible behind a stale mark that is as prominent as the content', () => {
    const { container } = renderWithProviders(
      <StateFrame state="stale" receivedAt={AT}><p>content</p></StateFrame>,
    )
    expect(screen.getByText('content')).toBeTruthy()
    const mark = container.querySelector('[data-stale-mark]') as HTMLElement
    // The time its own data was received, local 24-hour.
    expect(mark).toHaveTextContent(/^Not current, received 14:32:05$/)
    // A caution with its icon, at body size, not muted, and not a live region of its own.
    expect(mark.getAttribute('data-tone')).toBe('caution')
    expect(mark.getAttribute('style')).toContain('--nm-tone-caution-fg')
    expect(mark.getAttribute('style') ?? '').not.toContain('--nm-text-muted')
    expect(mark.querySelector('svg')).not.toBeNull()
    expect(mark.getAttribute('data-size')).not.toBe('sm')
    expect(mark.closest('[role], [aria-live]')).toBeNull()
    expect(mark.compareDocumentPosition(screen.getByText('content')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('has a compact stale mark: an icon named and titled with the same words, no visible text', () => {
    const { container } = renderWithProviders(
      <StateFrame state="stale" receivedAt={AT} staleMark="compact" inline><span>content</span></StateFrame>,
    )
    const mark = screen.getByRole('img', { name: 'Not current, received 14:32:05' })
    expect(mark.textContent).toBe('')
    expect(mark.getAttribute('title')).toBe('Not current, received 14:32:05')
    expect(mark.getAttribute('data-tone')).toBe('caution')
    expect(mark.querySelector('svg')).not.toBeNull()
    expect(container.querySelector('[data-stale-mark]')).toBe(mark)
  })

  it.each(['md', 'lg'] as const)('draws the %s mark as one phrase: the icon, then the words as one flex item', (size) => {
    // The mark is a flex row with a gap; a comma in a flex item of its own
    // was drawn as "Not current , received". Only the icon and one element
    // holding the whole phrase may be flex items.
    const { container } = renderWithProviders(<StaleMark receivedAt={AT} size={size} />)
    const mark = container.querySelector('[data-stale-mark]') as HTMLElement
    const items = [...mark.childNodes].filter((n) => n.nodeType === Node.ELEMENT_NODE
      || (n.textContent ?? '').trim() !== '')
    expect(items).toHaveLength(2)
    expect((items[0] as Element).tagName.toLowerCase()).toBe('svg')
    const words = items[1] as HTMLElement
    expect(words.textContent).toBe('Not current, received 14:32:05')
    // The bold word is an inline child of that one element, and the comma
    // follows it as text in the same element.
    expect([...words.children].map((c) => c.tagName.toLowerCase())).toEqual(['strong'])
    expect(words.querySelector('strong')?.textContent).toBe('Not current')
    expect(mark.textContent).toBe('Not current, received 14:32:05')
  })

  it('keeps the compact mark unchanged: the icon alone, named with the phrase', () => {
    const { container } = renderWithProviders(<StaleMark receivedAt={AT} mark="compact" />)
    const mark = container.querySelector('[data-stale-mark]') as HTMLElement
    expect(mark.getAttribute('aria-label')).toBe('Not current, received 14:32:05')
    expect(mark.getAttribute('title')).toBe('Not current, received 14:32:05')
    expect([...mark.children].map((c) => c.tagName.toLowerCase())).toEqual(['svg'])
  })

  it('uses the prominent mark when no size is given', () => {
    renderWithProviders(<StateFrame state="stale" receivedAt={AT}><p>content</p></StateFrame>)
    expect(screen.getByText('Not current')).toBeVisible()
    expect(screen.queryByRole('img', { name: /^Not current/ })).toBeNull()
  })

  it('disables Retry and says so while a retry is in flight', () => {
    renderWithProviders(
      <StateFrame state="error" errorText="The server did not answer" onRetry={() => {}} retrying>
        <p>content</p>
      </StateFrame>,
    )
    const button = screen.getByRole('button', { name: 'Retrying' })
    expect(button).toBeDisabled()
  })

  it('shows the error text and a retry button', async () => {
    const retry = vi.fn()
    renderWithProviders(
      <StateFrame state="error" errorText="The server did not answer" onRetry={retry}>
        <p>content</p>
      </StateFrame>,
    )
    expect(screen.getByText('The server did not answer')).toBeTruthy()
    await userEvent.click(screen.getByRole('button', { name: /retry/i }))
    expect(retry).toHaveBeenCalledOnce()
    expect(screen.queryByText('content')).toBeNull()
  })

  it('keeps Retry outside the alert, so a retry does not change the alert text', () => {
    const { container } = renderWithProviders(
      <StateFrame state="error" errorText="The server did not answer" onRetry={() => {}}><p>x</p></StateFrame>,
    )
    const alert = container.querySelector('[role="alert"]') as HTMLElement
    expect(alert).toHaveTextContent('The server did not answer')
    expect(alert.contains(screen.getByRole('button', { name: 'Retry' }))).toBe(false)
  })

  it('shows the empty text given', () => {
    renderWithProviders(
      <StateFrame state="empty" emptyText="No samples were detected"><p>content</p></StateFrame>,
    )
    expect(screen.getByText('No samples were detected')).toBeTruthy()
    expect(screen.queryByText('content')).toBeNull()
  })

  it('states a failed request as a caution with an icon and a word, never red', () => {
    const { container } = renderWithProviders(
      <StateFrame state="error" errorText="The server did not answer"><p>x</p></StateFrame>,
    )
    expect(screen.getByText('Caution')).toBeTruthy()
    expect(container.querySelector('svg')).not.toBeNull()
    const frame = container.querySelector('[role="alert"]') as HTMLElement
    expect(frame.getAttribute('style') ?? '').toContain('--nm-tone-caution')
    expect(frame.getAttribute('data-mantine-color') ?? '').not.toContain('red')
  })

  it('keeps the error word and its icon whole in a narrow box (they do not shrink)', () => {
    const { container } = renderWithProviders(
      <StateFrame state="error" errorText="The server did not answer">{null}</StateFrame>,
    )
    expect(screen.getByText('Caution').style.flexShrink).toBe('0')
    expect((container.querySelector('[role="alert"] svg') as SVGElement).style.flexShrink).toBe('0')
  })

  it('renders children when ready', () => {
    renderWithProviders(<StateFrame state="ready"><p>content</p></StateFrame>)
    expect(screen.getByText('content')).toBeTruthy()
  })

  it('lays out on one line when inline: one skeleton line, the stale text beside the content', () => {
    const { container, unmount } = renderWithProviders(
      <StateFrame state="loading" inline><p>content</p></StateFrame>,
    )
    const skeleton = container.querySelector('[data-skeleton]') as HTMLElement
    expect(skeleton).not.toBeNull()
    expect(skeleton.querySelectorAll('.mantine-Skeleton-root')).toHaveLength(1)
    unmount()
    const stale = renderWithProviders(
      <StateFrame state="stale" receivedAt={AT} inline><span>content</span></StateFrame>,
    )
    const mark = stale.container.querySelector('[data-stale-mark]') as HTMLElement
    const row = mark.parentElement as HTMLElement
    expect(row.className).toContain('mantine-Group-root')
    expect(row).toHaveTextContent('Not current, received 14:32:05content')
    stale.unmount()
  })

  it('requires the text for the empty, error and stale states (checked by tsc)', () => {
    // These lines are compiled, not run: each omits a required text.
    const compileOnly = () => (
      <>
        {/* @ts-expect-error emptyText is required when state is "empty" */}
        <StateFrame state="empty"><p>x</p></StateFrame>
        {/* @ts-expect-error errorText is required when state is "error" */}
        <StateFrame state="error"><p>x</p></StateFrame>
        {/* @ts-expect-error receivedAt is required when state is "stale" */}
        <StateFrame state="stale"><p>x</p></StateFrame>
      </>
    )
    expect(typeof compileOnly).toBe('function')
  })
})
