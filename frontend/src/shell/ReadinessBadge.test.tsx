import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture, index } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { readinessStyle } from '../theme/tone'
import { ReadinessBadge } from './ReadinessBadge'

async function open(name: string, url = '/') {
  const body = fixture('readiness', name)
  const { router } = await renderWithData(<ReadinessBadge />, { seed: { readiness: body }, url })
  const button = screen.getByRole('button', { name: /readiness/i })
  await userEvent.click(button)
  return { body, button, router, panel: screen.getByRole('dialog') }
}

describe('ReadinessBadge', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it.each(index.readiness)('shows badge.label verbatim, coloured by badge.level, and no passed/total for %s', async (name) => {
    const body = fixture('readiness', name)
    await renderWithData(<ReadinessBadge />, { seed: { readiness: body } })
    const button = screen.getByRole('button', { name: /readiness/i })
    expect(button).toHaveTextContent(body.badge.label)
    expect(button.getAttribute('style')).toContain(readinessStyle(body.badge.level).bg)
    expect(button).not.toHaveTextContent(`${body.summary.passed}/${body.summary.total}`)
    for (const word of ['Not ready', 'Not checked']) expect(button).not.toHaveTextContent(word)
  })

  it('shows the note and the gate message for not_checked', async () => {
    const { body, button, panel } = await open('not_checked')
    expect(button).toHaveTextContent('Checking...')
    expect(within(panel).getByText(body.badge.note as string)).toBeInTheDocument()
    expect(within(panel).getByText(body.blocks_start[0])).toBeInTheDocument()
  })

  it('names what is wrong and lists every failed check with its message for critical_failure', async () => {
    const { body, button, panel } = await open('critical_failure')
    expect(button).toHaveTextContent('2 blocking')
    const failed = body.checks.filter((c) => !c.passed)
    expect(failed).toHaveLength(3)
    const items = within(panel).getAllByRole('listitem').filter((li) => li.hasAttribute('data-check'))
    expect(items).toHaveLength(failed.length)
    failed.forEach((check, i) => {
      expect(items[i]).toHaveTextContent(check.name)
      expect(items[i]).toHaveTextContent(check.message)
      expect(items[i]).toHaveTextContent(check.severity === 'critical' ? 'Critical' : 'Warning')
    })
    // A passed check is not listed as a failure.
    expect(within(panel).queryByText(body.checks[2].message)).toBeNull()
  })

  it('lists blocks_start verbatim', async () => {
    const { body, panel } = await open('critical_failure')
    const heading = within(panel).getByRole('heading', { name: 'What blocks Start' })
    const list = heading.nextElementSibling as HTMLElement
    const lines = within(list).getAllByRole('listitem').map((li) => li.textContent)
    expect(lines).toEqual(body.blocks_start)
  })

  it('sends to the Preparation page, where checks are run, and closes', async () => {
    const { button, panel, router } = await open('ready', '/?sample=barcode03')
    expect(button).toHaveTextContent('Ready')
    expect(panel).not.toHaveTextContent(/current interface/i)
    expect(within(panel).queryByRole('button')).toBeNull()
    await userEvent.click(within(panel).getByRole('link', { name: 'Preparation page' }))
    expect(router.state.location.pathname).toBe('/preparation')
    expect(router.state.location.search).toEqual({ sample: 'barcode03' })
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('shows the note naming the error for check_error', async () => {
    const failed = await open('check_error')
    expect(failed.button).toHaveTextContent('Unknown')
    expect(within(failed.panel).getByText(failed.body.badge.note as string)).toBeInTheDocument()
    expect(within(failed.panel).getByText(failed.body.blocks_start[0])).toBeInTheDocument()
  })

  it('shows the note for unconfigured', async () => {
    const { body, button, panel } = await open('unconfigured')
    expect(button).toHaveTextContent('Not configured')
    expect(within(panel).getByText(body.badge.note as string)).toBeInTheDocument()
  })

  it('opens its panel from the keyboard', async () => {
    await renderWithData(<ReadinessBadge />, { seed: { readiness: fixture('readiness', 'critical_failure') } })
    const user = userEvent.setup()
    await user.tab()
    const button = screen.getByRole('button', { name: /readiness/i })
    expect(button).toHaveFocus()
    expect(screen.queryByRole('dialog')).toBeNull()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('makes the scrolling panel reachable from the keyboard and puts the line on running checks first', async () => {
    const { panel } = await open('critical_failure')
    const region = within(panel).getByRole('region', { name: 'Readiness details' })
    expect(region.getAttribute('tabindex')).toBe('0')
    const readOnly = within(region).getByText(/checks are run on the/i)
    const blocks = within(region).getByRole('heading', { name: 'What blocks Start' })
    expect(readOnly.compareDocumentPosition(blocks) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })
})
