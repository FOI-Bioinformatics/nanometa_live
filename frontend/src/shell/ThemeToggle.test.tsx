import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ThemeToggle } from './ThemeToggle'

describe('ThemeToggle', () => {
  beforeEach(() => {
    localStorage.clear()
    installStreamFakes()
  })
  afterEach(() => uninstallStreamFakes())

  it('switches between light and dark and remembers the choice under nanometa-color-scheme', async () => {
    await renderWithData(<ThemeToggle />)
    expect(document.documentElement.getAttribute('data-mantine-color-scheme')).toBe('light')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to the dark theme' }))
    expect(document.documentElement.getAttribute('data-mantine-color-scheme')).toBe('dark')
    expect(localStorage.getItem('nanometa-color-scheme')).toBe('dark')
    await userEvent.click(screen.getByRole('button', { name: 'Switch to the light theme' }))
    expect(localStorage.getItem('nanometa-color-scheme')).toBe('light')
  })
})
