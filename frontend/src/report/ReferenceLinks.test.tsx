import { screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData, renderWithProviders } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { ReferenceLinks } from './ReferenceLinks'
import { ReportHost } from './ReportHost'

describe('ReferenceLinks', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => {
    uninstallStreamFakes()
    vi.unstubAllGlobals()
  })

  it('links only the references the API sends, in a new tab, with no external request on open', async () => {
    const body = fixture('pathogen_report', 'alert_with_negative_control')
    const { container } = await renderWithData(<ReportHost />, {
      url: '/?report=alert:263',
      answers: {
        '/health': () => Response.json({ status: 'ok', version: 'test', api: 'v1' }),
        '/alerts/263/report': () => Response.json(body),
      },
    })
    const dialog = await screen.findByRole('dialog')
    await within(dialog).findByText(body.report.threat_label)
    // The one link of this interface, to its Validation page, stands beside them.
    const links = within(dialog).getAllByRole('link').filter((a) => !a.getAttribute('href')!.startsWith('/v2/'))
    expect(links.map((a) => [a.textContent, a.getAttribute('href')])).toEqual(
      body.report.references.map((l) => [l.label, l.url]))
    for (const a of links) {
      expect(a).toHaveAttribute('target', '_blank')
      expect(a).toHaveAttribute('rel', 'noopener noreferrer')
    }
    // Every request went to this origin's API; nothing in the page loads from elsewhere.
    const fetched = (globalThis.fetch as ReturnType<typeof vi.fn>).mock.calls.map((c) => String(c[0]))
    expect(fetched.length).toBeGreaterThan(0)
    for (const url of fetched) expect(url.startsWith('/api/v1/'), url).toBe(true)
    const root = container.ownerDocument
    for (const el of root.querySelectorAll('[src], link[href], iframe, object, embed')) {
      expect(el.getAttribute('src') ?? el.getAttribute('href') ?? '', el.outerHTML).not.toMatch(/^(https?:)?\/\//)
    }
  })

  it('shows the References heading only above links the API sends', () => {
    const one = [{ label: 'Select Agents (FSAP)', url: 'https://www.selectagents.gov/sat/list.htm' }]
    const { unmount } = renderWithProviders(<ReferenceLinks links={one} />)
    expect(screen.getByText('References')).toBeInTheDocument()
    expect(screen.getAllByRole('link').map((a) => a.getAttribute('href'))).toEqual([one[0].url])
    unmount()
    renderWithProviders(<ReferenceLinks links={[]} />)
    expect(screen.queryByText('References')).toBeNull()
    expect(screen.queryByRole('link')).toBeNull()
  })
})
