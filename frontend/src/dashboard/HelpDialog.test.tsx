import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { renderWithProviders } from '../test/render'
import { DashboardHelp } from './HelpDialog'
import { OWN_WORDS, WORDS } from './words'

describe('DashboardHelp', () => {
  it('the help texts are the cited Dash words', async () => {
    renderWithProviders(<DashboardHelp />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: WORDS.help }))
    const dialog = await screen.findByRole('dialog', { name: WORDS.helpTitle })
    const shown = (text: string) => expect(within(dialog).getAllByText(text, { exact: true }).length, text).toBeGreaterThan(0)
    for (const text of [
      WORDS.helpVerdictHeading, WORDS.helpVerdictLead, OWN_WORDS.helpVerdictColours,
      WORDS.helpAlertsHeading, WORDS.helpAlerts, WORDS.helpMetricsHeading,
      WORDS.helpSequencesLabel.trim(), WORDS.helpSequences, WORDS.helpQualityLabel.trim(), WORDS.helpQuality,
      WORDS.helpOrganismsLabel.trim(), WORDS.helpOrganisms, WORDS.helpRunTimeLabel.trim(), WORDS.helpRunTime,
      WORDS.sampleDetails, WORDS.helpSampleRow, WORDS.helpThreatHeading, WORDS.helpThreatLead,
      WORDS.threatCritical, WORDS.threatCriticalMeaning, WORDS.threatHigh, WORDS.threatHighMeaning,
      WORDS.threatModerate, WORDS.threatModerateMeaning, WORDS.threatLow, WORDS.threatLowMeaning,
    ]) shown(text)
    // The parts that describe controls this page does not have are left out.
    expect(within(dialog).queryByText(/Refresh/)).toBeNull()
    expect(within(dialog).queryByText(/accordion/)).toBeNull()
    expect(within(dialog).queryByText(/amber \(monitoring or screening in progress\)/)).toBeNull()
    expect(await axeViolations(dialog)).toEqual([])
    await user.click(within(dialog).getByRole('button', { name: WORDS.helpClose }))
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    expect(document.activeElement).toBe(screen.getByRole('button', { name: WORDS.help }))
  })
})
