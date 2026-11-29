import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { axeViolations } from '../test/axe'
import { fixture, index } from '../test/fixtures'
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

  it('adds no banner landmark beside the page\'s own while it is open', async () => {
    // The dialog's title row is a <header> in a portal at the end of <body>;
    // unmarked it is a second banner landmark (axe: landmark-no-duplicate-banner,
    // found in the browser test of the open Pathogen Report).
    renderWithProviders(<><header>Page banner</header><DashboardHelp /></>)
    await userEvent.setup().click(screen.getByRole('button', { name: WORDS.help }))
    await screen.findByRole('dialog', { name: WORDS.helpTitle })
    expect(screen.getAllByRole('banner')).toHaveLength(1)
  })

  it("the colour sentence names each verdict state's tone as the API sends it", () => {
    // The tone each colour word names (theme/tokens.ts): red only for danger,
    // green only for ok, blue info, amber caution, grey neutral.
    const COLOUR_TONE: Record<string, string> = { green: 'ok', red: 'danger', blue: 'info', amber: 'caution', grey: 'neutral' }
    // VERDICT_TONE, as the API sends it with every verdict fixture.
    const tones = new Map<string, string>()
    for (const name of index.verdict) {
      const { state, tone } = fixture('verdict', name).verdict
      tones.set(state, tone)
    }
    expect(tones.size).toBeGreaterThanOrEqual(10)
    const named = new Map<string, string>()   // state -> tone the sentence gives it
    const unnamedTones: string[] = []
    for (const m of OWN_WORDS.helpVerdictColours.matchAll(/(green|red|blue|amber|grey) \(([^)]*)\)/g)) {
      for (const phrase of m[2].split(/, or /)) {
        const state = [...tones.keys()].find((s) => phrase.startsWith(s.toLowerCase().replace(/_/g, ' ')))
        if (state === undefined) unnamedTones.push(COLOUR_TONE[m[1]])
        else named.set(state, COLOUR_TONE[m[1]])
      }
    }
    expect([...named.keys()].sort()).toEqual(['ACTION_REQUIRED', 'ALL_CLEAR', 'MONITORING', 'SCREENING', 'STANDBY'])
    for (const [state, tone] of named) expect(tone, state).toBe(tones.get(state))
    // Every state the sentence does not name falls under its unnamed phrase.
    for (const [state, tone] of tones) {
      if (!named.has(state)) expect(unnamedTones, state).toContain(tone)
    }
  })
})
