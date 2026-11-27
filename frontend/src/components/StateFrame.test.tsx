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

  it('shows the empty text given, never a default', () => {
    renderWithProviders(
      <StateFrame state="empty" emptyText="No samples were detected"><p>content</p></StateFrame>,
    )
    expect(screen.getByText('No samples were detected')).toBeTruthy()
    expect(screen.queryByText('content')).toBeNull()
    const bare = renderWithProviders(<StateFrame state="empty"><p>x</p></StateFrame>)
    expect(bare.container.querySelector('.mantine-Text-root')?.textContent).toBe('')
  })

  it('renders children when ready', () => {
    renderWithProviders(<StateFrame state="ready"><p>content</p></StateFrame>)
    expect(screen.getByText('content')).toBeTruthy()
  })
})
