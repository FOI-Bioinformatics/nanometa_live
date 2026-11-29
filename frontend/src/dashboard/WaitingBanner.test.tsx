import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { WaitingBanner } from './WaitingBanner'

describe('WaitingBanner', () => {
  it('the waiting banner shows the sentence only when the API sends one', () => {
    const waiting = fixture('dashboard', 'waiting_for_first_batch').view.waiting as string
    expect(waiting).toBeTruthy()
    const { unmount } = renderWithProviders(<WaitingBanner sentence={waiting} />)
    const banner = screen.getByRole('status')
    expect(banner).toHaveTextContent(waiting)
    expect(banner).toHaveTextContent('Typically 30 to 90 seconds; depends on input throughput and Kraken2 database load.')
    expect(banner.getAttribute('data-tone')).toBe('info')
    unmount()
    const quiet = fixture('dashboard', 'all_samples').view.waiting
    expect(quiet).toBeNull()
    const { container } = renderWithProviders(<div data-testid="host"><WaitingBanner sentence={quiet} /></div>)
    expect(screen.getByTestId('host')).toBeEmptyDOMElement()
    expect(container).not.toHaveTextContent('Typically')
  })
})
