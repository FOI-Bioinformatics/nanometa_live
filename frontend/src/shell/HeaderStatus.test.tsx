import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { HeaderStatus } from './HeaderStatus'

describe('HeaderStatus', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it.each(index.run_status)('renders header.details verbatim for %s', async (name) => {
    const body = fixture('run_status', name)
    await renderWithData(<HeaderStatus />, { seed: { runStatus: body } })
    expect(screen.getByText(body.header.details)).toBeInTheDocument()
  })

  it('wraps long details and never clamps them', async () => {
    const body = fixture('run_status', 'complete_with_skipped_tasks')
    await renderWithData(<HeaderStatus />, { seed: { runStatus: body } })
    const el = screen.getByText(body.header.details)
    expect(el.textContent).toBe(body.header.details)
    for (let node: HTMLElement | null = el; node; node = node.parentElement) {
      const style = getComputedStyle(node)
      expect(style.whiteSpace).not.toBe('nowrap')
      expect(style.textOverflow).not.toBe('ellipsis')
      expect(style.getPropertyValue('-webkit-line-clamp')).toBe('')
      expect(node.getAttribute('data-line-clamp')).toBeNull()
    }
  })
})
