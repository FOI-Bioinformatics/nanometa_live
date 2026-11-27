import { act, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { renderWithData } from '../test/render'
import { flushMicrotasks, installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ConnectionNotice } from './ConnectionNotice'

const LOST = 'Connection to the server lost'
const POLLING = 'Refreshing every 10 s'

describe('ConnectionNotice', () => {
  afterEach(() => {
    vi.useRealTimers()
    uninstallStreamFakes()
  })

  it('is absent when live, says "Connection to the server lost" when lost, and "Refreshing every 10 s" when polling', async () => {
    installStreamFakes()
    const live = await renderWithData(<ConnectionNotice />)
    expect(screen.queryByText(LOST)).toBeNull()
    expect(screen.queryByText(POLLING)).toBeNull()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()     // present, so a later change is announced
    live.unmount()
    uninstallStreamFakes()

    installStreamFakes({ sharing: false })
    const polling = await renderWithData(<ConnectionNotice />, { answers: { '/health': () => Response.json({ status: 'ok' }) } })
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent(POLLING)
    polling.unmount()
    uninstallStreamFakes()

    installStreamFakes({ sharing: false })
    await renderWithData(<ConnectionNotice />, { answers: {} })
    await act(async () => flushMicrotasks())
    expect(screen.getByRole('status')).toHaveTextContent(LOST)
  })
})
