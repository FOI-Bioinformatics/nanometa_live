import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { Navigation } from './Navigation'

const LATER = { 'Set-up': ['Preparation', 'Deployment'] }

describe('Navigation', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('links the Dashboard and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/catalogue?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(nav).getByRole('link', { name: 'Dashboard' })
    expect(link.getAttribute('href')).toBe('/v2/?sample=barcode02')
  })

  it('Organisms is a link and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(nav).getByRole('link', { name: 'Organisms' })
    expect(link.getAttribute('href')).toBe('/v2/organisms?sample=barcode02')
    expect(within(nav).queryByRole('button', { name: /^Organisms/ })).toBeNull()
  })

  it('Reports is a link after the pages still in the current interface, and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const section = within(screen.getByRole('navigation')).getByRole('group', { name: 'Monitoring' })
    const link = within(section).getByRole('link', { name: 'Reports' })
    expect(link.getAttribute('href')).toBe('/v2/reports?sample=barcode02')
    // In the order of the current interface's tabs.
    const names = [...section.querySelectorAll('.nm-nav-item')].map((el) => el.firstChild?.textContent ?? el.textContent)
    expect(names).toEqual(['Dashboard', 'Organisms', 'Taxonomy', 'Quality Control', 'Validation', 'Reports'])
  })

  it('Quality Control is a link between Taxonomy and Validation, and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(nav).getByRole('link', { name: 'Quality Control' })
    expect(link.getAttribute('href')).toBe('/v2/qc?sample=barcode02')
    expect(within(nav).queryByRole('button', { name: /^Quality Control/ })).toBeNull()
  })

  it('Taxonomy is a link between Organisms and Quality Control, and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(nav).getByRole('link', { name: 'Taxonomy' })
    expect(link.getAttribute('href')).toBe('/v2/taxonomy?sample=barcode02')
    expect(within(nav).queryByRole('button', { name: /^Taxonomy/ })).toBeNull()
  })

  it('Validation is a link between Quality Control and Reports, and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const link = within(nav).getByRole('link', { name: 'Validation' })
    expect(link.getAttribute('href')).toBe('/v2/validation?sample=barcode02')
    expect(within(nav).queryByRole('button', { name: /^Validation/ })).toBeNull()
  })

  it('Configuration is the first link under Set-up, and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const section = within(screen.getByRole('navigation')).getByRole('group', { name: 'Set-up' })
    const link = within(section).getByRole('link', { name: 'Configuration' })
    expect(link.getAttribute('href')).toBe('/v2/configuration?sample=barcode02')
    expect(within(section).queryByRole('button', { name: /^Configuration/ })).toBeNull()
    expect(section.querySelector('.nm-nav-item')).toBe(link)
  })

  it('Watchlist is the link after Configuration under Set-up, and keeps the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const section = within(screen.getByRole('navigation')).getByRole('group', { name: 'Set-up' })
    const link = within(section).getByRole('link', { name: 'Watchlist' })
    expect(link.getAttribute('href')).toBe('/v2/watchlist?sample=barcode02')
    expect(within(section).queryByRole('button', { name: /^Watchlist/ })).toBeNull()
    const names = [...section.querySelectorAll('.nm-nav-item')].map((el) => el.firstChild?.textContent ?? el.textContent)
    expect(names).toEqual(['Configuration', 'Watchlist', 'Preparation', 'Deployment'])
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

  it('links the component catalogue once, from the foot of the navigation, keeping the selected sample', async () => {
    await renderWithData(<Navigation />, { url: '/?sample=barcode02' })
    const nav = screen.getByRole('navigation')
    const links = within(nav).getAllByRole('link', { name: 'Component catalogue' })
    expect(links).toHaveLength(1)
    expect(links[0].getAttribute('href')).toBe('/v2/catalogue?sample=barcode02')
    // After the page groups, not among them.
    expect(nav.lastElementChild?.contains(links[0])).toBe(true)
    for (const group of within(nav).getAllByRole('group')) expect(group.contains(links[0])).toBe(false)
  })
})
