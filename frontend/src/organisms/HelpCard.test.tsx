import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture } from '../test/fixtures'
import { renderWithProviders } from '../test/render'
import { HelpCard } from './HelpCard'
import { WORDS } from './words'

const legend = fixture('organisms', 'all_samples').filters.validation_legend

describe('HelpCard', () => {
  it('the help texts are the cited Dash words', async () => {
    renderWithProviders(<HelpCard validationLegend={legend} />)
    const card = screen.getByRole('region', { name: WORDS.helpHeading })
    const shown = (root: HTMLElement, text: string) =>
      expect(within(root).getAllByText(text, { exact: true }).length, text).toBeGreaterThan(0)
    for (const text of [
      WORDS.helpLead, WORDS.helpWatchedLabel.trim(), WORDS.helpWatched, WORDS.helpAbundanceLabel.trim(),
      WORDS.helpAbundance, WORDS.helpSequencesLabel.trim(), WORDS.helpSequences, WORDS.helpSupportLabel.trim(),
      WORDS.helpSupport, WORDS.helpBlastLabel.trim(), `${WORDS.helpBlast} ${legend}`,
    ]) shown(card, text)
    // The colour legend of the current interface is replaced by the one the API sends in words.
    expect(within(card).queryByText(/Green = /)).toBeNull()

    const user = userEvent.setup()
    const opener = within(card).getByRole('button', { name: WORDS.viewGuide })
    await user.click(opener)
    const guide = await screen.findByRole('dialog', { name: WORDS.guideTitle })
    for (const text of [
      WORDS.guideWorkflow, WORDS.guideConfigureLabel.trim(), WORDS.guideConfigure, WORDS.guidePrepareLabel.trim(),
      WORDS.guidePrepare, WORDS.guideStartLabel.trim(), WORDS.guideStart, WORDS.guideMonitorLabel.trim(),
      WORDS.guideMonitor, WORDS.guideReviewLabel.trim(), WORDS.guideReview, WORDS.guideExportLabel.trim(),
      WORDS.guideExport, WORDS.guideTips, WORDS.guideTipSelector, WORDS.guideTipSort, WORDS.guideTipHover,
      WORDS.guideTipBlast,
    ]) shown(guide, text)
    // The colour key and the shortcut describe what this page does not have.
    expect(within(guide).queryByText('Status Indicators')).toBeNull()
    expect(within(guide).queryByText('Keyboard Shortcuts')).toBeNull()
    expect(await axeViolations(guide)).toEqual([])
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(document.activeElement).toBe(opener)
  })
})
