import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { WatchedBanner } from './WatchedBanner'

const many = fixture('organisms', 'many').view.watched_banner

describe('WatchedBanner', () => {
  it('renders headline, names, the more-phrase and the footnote verbatim', () => {
    const banner = many!
    renderWithProviders(<WatchedBanner banner={banner} />)
    const text = screen.getByRole('note').textContent as string
    expect(text).toContain(`${banner.headline}${banner.names.join(', ')} ${banner.more as string}`)
    expect(screen.getByText(banner.footnote)).toBeInTheDocument()
    // One name each, none cut.
    for (const name of banner.names) expect(text).toContain(name)
  })

  it('renders no more-phrase when the API sends none', () => {
    const banner = fixture('organisms', 'one_sample').view.watched_banner!
    expect(banner.more).toBeNull()
    renderWithProviders(<WatchedBanner banner={banner} />)
    const text = screen.getByRole('note').textContent as string
    expect(text).toContain(`${banner.headline}${banner.names.join(', ')}`)
    expect(text).not.toContain('more)')
  })

  it('renders nothing without a banner', () => {
    renderWithProviders(<WatchedBanner banner={null} />)
    expect(screen.queryByRole('note')).toBeNull()
    expect(document.querySelector('[data-watched-banner]')).toBeNull()
  })

  it('has no accessibility violations', async () => {
    const { container } = renderWithProviders(<WatchedBanner banner={many} />)
    expect(await axeViolations(container)).toEqual([])
  })
})
