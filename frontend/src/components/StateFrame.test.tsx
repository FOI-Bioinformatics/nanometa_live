import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { renderWithProviders } from '../test/render'
import { StateFrame } from './StateFrame'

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

  it('keeps children visible and adds the stale text when stale', () => {
    renderWithProviders(
      <StateFrame state="stale" staleText="Showing the last answer"><p>content</p></StateFrame>,
    )
    expect(screen.getByText('content')).toBeTruthy()
    expect(screen.getByText('Showing the last answer')).toBeTruthy()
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
      <StateFrame state="stale" staleText="Not current" inline><span>content</span></StateFrame>,
    )
    const text = screen.getByText('Not current')
    const row = text.parentElement as HTMLElement
    expect(row.className).toContain('mantine-Group-root')
    expect(row).toHaveTextContent('Not currentcontent')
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
        {/* @ts-expect-error staleText is required when state is "stale" */}
        <StateFrame state="stale"><p>x</p></StateFrame>
      </>
    )
    expect(typeof compileOnly).toBe('function')
  })
})
