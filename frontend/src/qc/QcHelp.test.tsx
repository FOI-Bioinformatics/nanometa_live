import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { renderWithProviders } from '../test/render'
import { QcHelp } from './QcHelp'
import { WORDS } from './words'

const items = (list: HTMLElement) => within(list).getAllByRole('listitem').map((li) => li.textContent)

describe('QcHelp', () => {
  it('the help card and dialog are the cited Dash words', async () => {
    renderWithProviders(<QcHelp />)
    const card = screen.getByRole('region', { name: WORDS.helpHeading })
    expect(within(card).getByText(WORDS.helpColumns)).toBeInTheDocument()
    expect(within(card).getByText(WORDS.helpInterpreting)).toBeInTheDocument()
    const [columns, interpreting] = within(card).getAllByRole('list')
    expect(items(columns)).toEqual([
      `${WORDS.helpCumulReadsLabel} ${WORDS.helpCumulReads}`,
      `${WORDS.helpCumulRateLabel} ${WORDS.helpCumulRate}`,
      `${WORDS.helpLatestLabel} ${WORDS.helpLatest}`,
      `${WORDS.helpQLabel} ${WORDS.helpQ}`,
    ])
    expect(items(interpreting)).toEqual([
      `${WORDS.helpLowRateLabel} ${WORDS.helpLowRate}`,
      `${WORDS.helpMidRateLabel} ${WORDS.helpMidRate}`,
      `${WORDS.helpDivergeLabel} ${WORDS.helpDiverge}`,
      `${WORDS.helpLowQLabel} ${WORDS.helpLowQ}`,
    ])
    // The card names no colour: this page tells the bands apart by word.
    expect(card.textContent).not.toMatch(/\b(green|amber|red)\b/i)
    // The dialog is not in the document until it is opened.
    expect(screen.queryByText(WORDS.dialogSources)).toBeNull()

    const user = userEvent.setup()
    await user.click(within(card).getByRole('button', { name: WORDS.helpButton }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.dialogTitle })
    const paragraphs = [...dialog.querySelectorAll('p')].map((p) => p.textContent)
    expect(paragraphs).toEqual([WORDS.dialogSources, WORDS.dialogOverTime, WORDS.dialogPerSample,
      WORDS.dialogFiltering, WORDS.dialogRemoval, WORDS.dialogClassification, WORDS.dialogFiles])
    // C9: what the charts measure, and the filter is the configured one.
    expect(dialog).toHaveTextContent('each point is one sample')
    expect(dialog).toHaveTextContent('the read filter configured for the run')
    expect(dialog).not.toHaveTextContent(/pre-filtered|15 bp|30% complexity/)
    expect(await axeViolations(dialog)).toEqual([])
    await user.click(within(dialog).getByRole('button', { name: WORDS.dialogClose }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  })
})
