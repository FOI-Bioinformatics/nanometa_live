// The fixed words of the Dashboard page. Words that the current (Dash)
// interface writes are reproduced exactly, each with the place it is written;
// a change there is a change here. Everything else the page shows (titles,
// subtitles, attribution phrases, notes, error texts, the validation badge's
// label and detail line) is sent by the API and shown as sent.

import type { components } from '../api/schema'

type Tier = components['schemas']['AlertCardView']['tier']

export const WORDS = {
  /** The page heading. */
  page: 'Dashboard',
  /** Accessible name of the banner: it describes every sample. */
  banner: 'Verdict for all samples',
  /** Section headings (the page's own). */
  alerts: 'Alerts',
  samples: 'Samples',

  /**
   * dashboard_helpers._make_banner_content: html.Strong("Above threshold: ")
   * before the triggering pathogens, joined with ", ". Dash shows the first
   * five and "(+N more)"; this page shows every name.
   */
  aboveThreshold: 'Above threshold:',
  /** dashboard_helpers.render_alert_panel: the heading above more than one hit. */
  total: (n: number) => `${n} WATCHED ORGANISMS DETECTED`,
  /** dashboard_helpers.render_alert_panel: the watched-tier group heading. */
  watchedGroup: (n: number) => `Watched Species (${n})`,
  /** dashboard_helpers._overflow_row. */
  overflow: (count: number, names: string[]) =>
    `...and ${count} more watched organisms above threshold (${names.join(', ')}, ...). `
    + 'The exported report lists every detection.',
  /** The page's own: the panel error does not touch the verdict, which is computed apart from it. */
  panelErrorNote: 'The verdict above is not affected by this error.',
  alertsError: 'The alert panel could not be loaded',
  verdictError: 'The verdict could not be loaded',
  samplesError: 'The sample list could not be loaded',
  alertSamplesError: 'The samples of this detection could not be loaded',
  /** The page's own, for a 404 from GET /alerts/{taxid}/samples. */
  alertSamplesGone: 'This list is no longer available: the detection has changed since the page was loaded.',

  /**
   * pathogen_alert.py: the tier label is THREAT_LEVELS[level]["alias"]
   * (core/config/threat_levels.py), and the critical card follows it with
   * " - PATHOGEN DETECTED". Every watched-tier card is drawn by
   * WatchedSpeciesAlert with the "moderate" level's alias.
   */
  tier: { critical: 'CRITICAL - PATHOGEN DETECTED', high: 'HIGH RISK', watched: 'MODERATE' } satisfies Record<Tier, string>,
  /** pathogen_alert.py: "{reads:,} DNA matches" (critical, high), " - {reads:,} matches" (watched). */
  matches: { critical: 'DNA matches', high: 'DNA matches', watched: 'matches' } satisfies Record<Tier, string>,
  /** pathogen_alert.py: "{abundance_pct:.2f}% of sample". */
  ofSample: '% of sample',
  /** pathogen_alert.CriticalPathogenAlert: "Recommended Action: " before the text sent. */
  recommendation: 'Recommended Action:',
  /** attribution._render_sample_attribution: the row label. */
  detectedIn: 'DETECTED IN:',
  /** Accessible name of the attribution row. */
  detectedInName: 'Detected in',
  /** attribution._render_sample_attribution: the pill. */
  more: (n: number) => `+${n} more`,
  /** The page's own, where the full list cannot be fetched (attribution_taxid null). */
  inAll: (n: number) => `${n} samples in all`,
  /** attribution._build_lazy_attribution_popover: the popover header. */
  allSamples: (n: number) => `All ${n} samples (sorted by read count)`,
  /** attribution._render_sample_attribution: a chip's title. */
  chipTitle: (reads: string, abundance: string, rank: number) =>
    `${reads} reads | ${abundance}% of sample | #${rank} by read count`,
  reads: 'reads',
  /** Column headings of the full sample list. */
  columns: { rank: '#', sample: 'Sample', reads: 'Reads' },

  /** The page's foot. */
  footLead: 'More of the dashboard is in the',
  footLink: 'current interface',
}

/** A percentage with two decimals, as Dash writes "{x:.2f}". */
export const percentText = (x: number) => x.toFixed(2)
