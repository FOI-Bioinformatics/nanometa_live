import { screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { DashboardNotices, NoticeList } from './NoticeList'

const noticesOf = (name: string) => fixture('notices', name)

describe('NoticeList', () => {
  it('the notice list groups by kind and shows each message verbatim', () => {
    const body = noticesOf('running_with_backlog')
    renderWithProviders(<NoticeList notices={body} />)
    const headings = screen.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)
    expect(headings).toEqual(body.groups.map((g) => g.heading))
    for (const group of body.groups) {
      const list = screen.getByRole('list', { name: group.heading })
      const items = within(list).getAllByRole('listitem')
      expect(items).toHaveLength(group.notices.length)
      group.notices.forEach((n, i) => {
        expect(within(items[i]).getByText(n.message)).toBeInTheDocument()
        expect(within(items[i]).getByText(n.at_text)).toBeInTheDocument()
        expect(items[i].getAttribute('data-level')).toBe(n.level)
        expect(items[i].querySelector('svg')).not.toBeNull()
      })
    }
    // The count badge is the count sent.
    expect(screen.getByTestId('notices-count')).toHaveTextContent(String(body.count))
    // The heading's name keeps the count apart from the title (it read
    // "System Alerts1" on the Phase 5 rehearsal).
    expect(screen.getByRole('heading', { level: 2, name: `System Alerts (${body.count})` })).toBeInTheDocument()
  })

  it('red only for a critical pathogen notice; nothing green', () => {
    const body = noticesOf('running_with_backlog')
    renderWithProviders(<NoticeList notices={body} />)
    const tones = [...document.querySelectorAll('[data-level]')].map((el) => [
      el.getAttribute('data-kind'), el.getAttribute('data-level'), el.getAttribute('data-tone')])
    expect(tones).toEqual([['pathogen', 'critical', 'danger'], ['quality', 'warning', 'caution'], ['system', 'info', 'info']])
    const failed = noticesOf('computation_failed')
    const { container } = renderWithProviders(<NoticeList notices={failed} />)
    const item = container.querySelector('[data-level="critical"]') as HTMLElement
    expect(item.getAttribute('data-kind')).toBe('pipeline')
    expect(item.getAttribute('data-tone')).toBe('caution')
  })

  it("states the pathogen group's hidden notices in the sentence sent", () => {
    const body = noticesOf('pathogens_capped')
    const group = body.groups.find((g) => g.hidden_count > 0)
    expect(group?.hidden_text).toBeTruthy()
    renderWithProviders(<NoticeList notices={body} />)
    const list = screen.getByRole('list', { name: group?.heading })
    expect(within(list).getAllByRole('listitem')).toHaveLength(group?.notices.length as number)
    const hidden = screen.getByTestId('notices-hidden')
    expect(hidden.textContent).toBe(group?.hidden_text)
    expect(list.compareDocumentPosition(hidden) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(screen.getByTestId('notices-count')).toHaveTextContent(String(body.count))
  })

  it('tells a list computed empty from no list computed', () => {
    const none = noticesOf('none_computed')
    const { unmount } = renderWithProviders(<NoticeList notices={none} />)
    expect(screen.getByText('No system alerts have been computed for these results.')).toBeInTheDocument()
    expect(screen.queryByText('System is operating normally')).toBeNull()
    unmount()
    renderWithProviders(<NoticeList notices={{ ...none, computed_at: 1790000000 }} />)
    expect(screen.getByText('No Active Alerts')).toBeInTheDocument()
    expect(screen.getByText('System is operating normally')).toBeInTheDocument()
  })
})

describe('DashboardNotices', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('shows the list from GET /run/notices under the heading System Alerts', async () => {
    const body = noticesOf('run_complete')
    await renderWithData(<DashboardNotices />, { answers: { '/run/notices': () => Response.json(body) } })
    expect(await screen.findByRole('heading', { level: 2, name: /System Alerts/ })).toBeInTheDocument()
    for (const g of body.groups) for (const n of g.notices) expect(screen.getByText(n.message)).toBeInTheDocument()
  })
})
