import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { headerColor, runColor } from '../theme/tone'
import { RunStateBadge } from './RunStateBadge'

describe('RunStateBadge', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it.each(index.run_status)('shows the run state word and header text for %s', async (name) => {
    const body = fixture('run_status', name)
    const { container } = await renderWithData(<RunStateBadge />, { seed: { runStatus: body } })
    const badge = container.querySelector('[data-run-state]') as HTMLElement
    expect(badge).toHaveTextContent(body.run.run_state)
    expect(badge.getAttribute('style')).toContain(runColor(body.run.color).bg)
    const text = container.querySelector('[data-header-text]') as HTMLElement
    expect(text).toHaveTextContent(body.header.text)
    const dot = container.querySelector('[data-header-dot]') as HTMLElement
    expect(dot.getAttribute('style')).toContain(headerColor(body.header.color))
    expect(dot.getAttribute('aria-hidden')).toBe('true')
    expect(screen.queryByText('Not current')).toBeNull()
  })
})
