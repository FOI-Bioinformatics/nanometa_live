import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ReadinessBadge } from './ReadinessBadge'

async function open(name: string) {
  const body = fixture('readiness', name)
  await renderWithData(<ReadinessBadge />, { seed: { readiness: body } })
  const button = screen.getByRole('button', { name: /readiness/i })
  await userEvent.click(button)
  return { body, button, panel: screen.getByRole('dialog') }
}

describe('ReadinessBadge', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('says "Not checked" with the gate message for not_checked', async () => {
    const { body, button, panel } = await open('not_checked')
    expect(button).toHaveTextContent('Not checked')
    expect(within(panel).getByText(body.blocks_start[0])).toBeInTheDocument()
  })

  it('shows passed/total and lists every failed check with its message for critical_failure', async () => {
    const { body, button, panel } = await open('critical_failure')
    expect(button).toHaveTextContent('Not ready')
    expect(button).toHaveTextContent(`${body.summary.passed}/${body.summary.total}`)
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

  it('says Ready for a ready checklist, and that checks are run from the current interface', async () => {
    const { body, button, panel } = await open('ready')
    expect(button).toHaveTextContent('Ready')
    expect(button).not.toHaveTextContent('Not ready')
    expect(button).toHaveTextContent(`${body.summary.passed}/${body.summary.total}`)
    expect(within(panel).getByText(/checks are run from the current interface/i)).toBeInTheDocument()
    expect(within(panel).queryByRole('button')).toBeNull()       // read-only in this phase
  })

  it('states that the check itself failed for check_error', async () => {
    const { body, panel } = await open('check_error')
    expect(within(panel).getByText(body.error as string)).toBeInTheDocument()
    expect(within(panel).getByText(body.blocks_start[0])).toBeInTheDocument()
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
})
