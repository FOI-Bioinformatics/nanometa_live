import { act, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'

import { fixture } from '../test/fixtures'
import { renderWithData } from '../test/render'
import { installStreamFakes, uninstallStreamFakes } from '../test/streamFakes'
import { toneStyle } from '../theme/tone'
import { keys } from '../api/queries'
import { AlertPanel, DashboardAlerts } from './AlertPanel'

const panelOf = (name: string) => fixture('alerts', name).panel
const cards = () => screen.getAllByRole('listitem', { name: /./ })

describe('AlertPanel', () => {
  beforeEach(() => installStreamFakes())
  afterEach(() => uninstallStreamFakes())

  it('renders nothing for an empty panel without an error', async () => {
    const { container } = await renderWithData(<div data-testid="host"><AlertPanel panel={panelOf('empty')} /></div>)
    expect(screen.getByTestId('host')).toBeEmptyDOMElement()
    expect(container).not.toHaveTextContent('threshold')
  })

  it('shows the total heading only when more than one organism is detected', async () => {
    const { unmount } = await renderWithData(<AlertPanel panel={panelOf('mixed_tiers')} />)
    expect(screen.getByRole('heading', { level: 3, name: '3 WATCHED ORGANISMS DETECTED' })).toBeInTheDocument()
    unmount()
    await renderWithData(<AlertPanel panel={panelOf('validated')} />)
    expect(screen.queryByText(/WATCHED ORGANISMS DETECTED/)).toBeNull()
    expect(cards()).toHaveLength(1)
  })

  it('renders 30 cards and the row "...and 99 more watched organisms above threshold" for capped_129', async () => {
    await renderWithData(<AlertPanel panel={panelOf('capped_129')} />)
    expect(cards()).toHaveLength(30)
    expect(screen.getByRole('heading', { level: 3, name: '129 WATCHED ORGANISMS DETECTED' })).toBeInTheDocument()
    const overflow = screen.getByTestId('alert-overflow')
    expect(overflow.textContent).toBe(
      '...and 99 more watched organisms above threshold (Organism 030, Organism 031, Organism 032, ...). '
        + 'The exported report lists every detection.')
  })

  it('places critical and high cards, then the overflow row, then the watched group, as the current interface does', async () => {
    // The capped fixture shows critical and high cards only (threat order);
    // its last shown card is made a watched one to see the three parts together.
    const capped = panelOf('capped_129')
    const cardsShown = [...capped.cards.slice(0, 29), { ...capped.cards[29], tier: 'watched' as const, recommendation: null, confidence: null }]
    await renderWithData(<AlertPanel panel={{ ...capped, cards: cardsShown }} />)
    const overflow = screen.getByTestId('alert-overflow')
    const watchedHeading = screen.getByRole('heading', { level: 3, name: 'Watched Species (79)' })
    for (const li of cards()) {
      const tier = li.querySelector('[data-tier]')?.getAttribute('data-tier')
      const after = (el: Element) => (el.compareDocumentPosition(li) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0
      expect(after(overflow), `${li.getAttribute('aria-label')}`).toBe(tier === 'watched')
      expect(after(watchedHeading)).toBe(tier === 'watched')
    }
  })

  it('groups watched-tier cards under "Watched Species (N)"', async () => {
    await renderWithData(<AlertPanel panel={panelOf('mixed_tiers')} />)
    const group = screen.getByRole('group', { name: 'Watched Species (1)' })
    const inGroup = within(group).getAllByRole('listitem', { name: /./ })
    expect(inGroup).toHaveLength(1)
    expect(inGroup[0]).toHaveTextContent('Escherichia coli')
  })

  it('shows panel.error verbatim and says the verdict above is unaffected for panel_error', async () => {
    const panel = panelOf('panel_error')
    await renderWithData(<AlertPanel panel={panel} />)
    const error = screen.getByTestId('alert-panel-error')
    expect(error).toHaveTextContent(panel.error as string)
    expect(within(error).getByText(panel.error as string).textContent).toBe(panel.error)
    expect(error).toHaveTextContent('The verdict above is not affected by this error.')
    expect(error.getAttribute('data-tone')).toBe('caution')
    expect(error.getAttribute('style')).toContain(toneStyle('caution').bg)
    expect(screen.queryAllByRole('listitem', { name: /./ })).toHaveLength(0)
  })

  it('shows the error and the cards for attribution_error', async () => {
    const panel = panelOf('attribution_error')
    await renderWithData(<AlertPanel panel={panel} />)
    expect(screen.getByTestId('alert-panel-error')).toHaveTextContent(panel.error as string)
    expect(cards()).toHaveLength(3)
  })

  it('marks a stale panel and keeps its cards', async () => {
    await renderWithData(<AlertPanel panel={panelOf('mixed_tiers')} stale />)
    expect(screen.getByText('Not current')).toBeInTheDocument()
    expect(cards()).toHaveLength(3)
  })

  it('keeps an opened sample list open when a refetch inserts a card above its card', async () => {
    const body = fixture('alerts', 'capped_129')
    const second = body.panel.cards[1]
    const rows = { epoch: 7, taxid: second.attribution_taxid, samples: second.samples }
    const { client } = await renderWithData(<DashboardAlerts />, {
      seed: { alerts: body },
      answers: { [`/alerts/${second.attribution_taxid as number}/samples`]: () => Response.json(rows) },
    })
    const cardOf = (name: string) => screen.getByRole('listitem', { name })
    await userEvent.click(within(cardOf(second.name)).getByRole('button', { name: '+91 more' }))
    await screen.findByRole('region', { name: /All 5 samples/ })
    const inserted = { ...body.panel.cards[0], name: 'Inserted organism', taxid: 99, attribution_taxid: 99 }
    await act(async () => {
      client.setQueryData(keys.alerts, { ...body, epoch: body.epoch + 1,
        panel: { ...body.panel, cards: [inserted, ...body.panel.cards.slice(0, 29)] } })
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    expect(screen.getAllByRole('listitem', { name: /./ })[0]).toHaveAccessibleName('Inserted organism')
    expect(within(cardOf(second.name)).getByRole('button', { name: '+91 more' })).toHaveAttribute('aria-expanded', 'true')
    expect(within(cardOf(second.name)).getByRole('region', { name: /All 5 samples/ })).toBeInTheDocument()
  })
})
