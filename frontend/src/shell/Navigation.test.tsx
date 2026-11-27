import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { Navigation } from './Navigation'

const LATER = { Monitoring: ['Organisms', 'Taxonomy', 'Quality Control', 'Validation', 'Reports'],
  'Set-up': ['Configuration', 'Watchlist', 'Preparation', 'Deployment'] }

describe('Navigation', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('links the Dashboard and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/catalogue?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(nav).getByRole('link', { name: 'Dashboard' })
    expect(link.getAttribute('href')).toBe('/v2/?sample=barcode02')
  })

  it('shows the other pages as disabled controls with the hint visible', async () => {
    await renderWithData(<Navigation />)
    const nav = screen.getByRole('navigation')
    for (const [group, names] of Object.entries(LATER)) {
      const section = within(nav).getByRole('group', { name: group })
      for (const name of names) {
        const control = within(section).getByRole('button', { name: new RegExp(`^${name}`) })
        expect(control).toBeDisabled()
        expect(control).toHaveAccessibleDescription('in the current interface')
        expect(within(control).getByText('in the current interface')).toBeVisible()
      }
    }
  })

  it('reaches the Dashboard link from the keyboard', async () => {
    await renderWithData(<Navigation />)
    const user = userEvent.setup()
    await user.tab()
    expect(screen.getByRole('link', { name: 'Dashboard' })).toHaveFocus()
  })
})
