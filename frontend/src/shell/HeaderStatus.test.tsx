import { screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { HeaderStatus } from './HeaderStatus'
import shellCss from './shell.css?raw'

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

  it('has no truncation rule in shell.css except the strip\'s one-line text', () => {
    const rules = [...shellCss.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^}]*)\}/g)]
      .map((m) => ({ selector: m[1].trim(), body: m[2] }))
    expect(rules.length).toBeGreaterThan(10)
    const offenders = rules.filter(({ selector, body }) => selector !== '.nm-strip-text' && (
      /line-clamp/.test(body)
      || /text-overflow/.test(body)
      || (/max-height/.test(body) && /overflow(-[xy])?\s*:\s*hidden/.test(body))
    ))
    expect(offenders).toEqual([])
    expect(rules.find((r) => r.selector === '.nm-strip-text')?.body).toMatch(/text-overflow:\s*ellipsis/)
  })
})
