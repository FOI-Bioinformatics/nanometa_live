// The fixed words of the Dashboard page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites, so a change of wording on one side is a change on the
// other. Everything else the page shows (titles, subtitles, attribution
// phrases, notes, error texts, the validation badge's label and detail line,
// the state titles and messages of the tiles, the quality word, the status
// and grade words of the table, the number texts, the general alerts'
// headings, messages and times, and the waiting sentence) is sent by the API
// and shown as sent. Keep one entry per line: the fence reads line by line.

import type { components } from '../api/schema'

type Tier = components['schemas']['AlertCardView']['tier']

export const WORDS = {
  /** The verdict banner: the label before the triggering pathogens, joined with ", ". */
  // dash: nanometa_live/app/tabs/dashboard_helpers.py
  aboveThreshold: 'Above threshold:',
  /** The alert panel: the heading above more than one hit, and the watched-tier group heading. */
  // dash: nanometa_live/app/tabs/dashboard_helpers.py
  total: (n: number) => `${n} WATCHED ORGANISMS DETECTED`,
  // dash: nanometa_live/app/tabs/dashboard_helpers.py
  watchedGroup: (n: number) => `Watched Species (${n})`,
  /** The alert panel's overflow row (viewmodels/alerts.py overflow_sentence). */
  // dash: nanometa_live/viewmodels/alerts.py
  overflow: (count: number, names: string[]) => `...and ${count} more watched organisms above threshold (${names.join(', ')}, ...). The exported report lists every detection.`,

  /** The tier label is THREAT_LEVELS[level]["alias"]; the critical card follows it with " - PATHOGEN DETECTED". */
  // dash: nanometa_live/core/config/threat_levels.py
  criticalAlias: 'CRITICAL',
  // dash: nanometa_live/app/components/pathogen_alert.py
  pathogenDetected: ' - PATHOGEN DETECTED',
  // dash: nanometa_live/core/config/threat_levels.py
  highAlias: 'HIGH RISK',
  /** Every watched-tier card is drawn by WatchedSpeciesAlert with the "moderate" level's alias. */
  // dash: nanometa_live/core/config/threat_levels.py
  moderateAlias: 'MODERATE',
  /** "{reads:,} DNA matches" (critical, high), " - {reads:,} matches" (watched). */
  // dash: nanometa_live/app/components/pathogen_alert.py
  dnaMatches: 'DNA matches',
  // dash: nanometa_live/app/components/pathogen_alert.py
  matches: 'matches',
  /** "{abundance_pct:.2f}% of sample". */
  // dash: nanometa_live/app/components/pathogen_alert.py
  ofSample: '% of sample',
  /** CriticalPathogenAlert: "Recommended Action: " before the text sent. */
  // dash: nanometa_live/app/components/pathogen_alert.py
  recommendation: 'Recommended Action:',
  /** The attribution row's label, its "+N more" pill, the popover header and a chip's title. */
  // dash: nanometa_live/app/components/attribution.py
  detectedIn: 'DETECTED IN:',
  /** The attribution row's accessible name, the pathogen report's word for the same list. */
  // dash: nanometa_live/app/tabs/dashboard_helpers.py
  detectedInName: 'Detected in',
  // dash: nanometa_live/app/components/attribution.py
  more: (n: number) => `+${n} more`,
  // dash: nanometa_live/app/components/attribution.py
  allSamples: (n: number) => `All ${n} samples (sorted by read count)`,
  // dash: nanometa_live/app/components/attribution.py
  chipTitle: (reads: string, abundance: string, rank: number) => `${reads} reads | ${abundance}% of sample | #${rank} by read count`,
  // dash: nanometa_live/app/components/attribution.py
  reads: 'reads',

  /** The tiles and the quality card. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  sequencesAnalyzed: 'Sequences Analyzed',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  sampleQuality: 'Sample Quality',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  organismsFound: 'Organisms Found',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  runTime: 'Run Time',
  /** What a tile shows in place of a number that was not measured. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  noValue: '--',

  /** The last-updated badge (LastUpdatedBadge). */
  // dash: nanometa_live/app/components/modern_components.py
  noDataYet: 'No data yet',
  // dash: nanometa_live/app/components/modern_components.py
  updated: (time: string) => `Updated: ${time}`,

  /** The waiting banner's second line and its time since the start; the sentence itself is sent. */
  // dash: nanometa_live/app/components/waiting_banner.py
  waitingDetail: 'Typically 30 to 90 seconds; depends on input throughput and Kraken2 database load.',
  // dash: nanometa_live/app/tabs/dashboard_tab.py
  elapsed: (time: string) => `elapsed: ${time}`,

  /** The sample table: its section title, count, hint and columns with their tooltips. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  sampleDetails: 'Sample Details',
  // dash: nanometa_live/app/tabs/dashboard_tab.py
  sampleCount: (n: number) => `${n} samples`,
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  selectHint: 'Select a row to view sample details in other tabs',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnSample: 'Sample',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnSampleTip: 'Click a row to filter all tabs to this sample',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnStatus: 'Status',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnStatusTip: 'Sample processing status',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnQuality: 'Sample Quality',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnQualityTip: 'Data quality assessment',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnReads: 'Sequences Analyzed',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnReadsTip: 'Number of DNA sequence fragments analyzed',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnSpecies: 'Species',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnSpeciesTip: 'Number of distinct species detected',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnBases: 'Data Size',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnBasesTip: 'Total amount of DNA data in this sample',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnN50: 'Read Length',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnN50Tip: 'Typical DNA read length (N50)',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnMatchRate: 'Match Rate',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  columnMatchRateTip: 'Percentage of sequences matched to a known organism',

  /** The general alerts: the section title and the words of an empty list. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  systemAlerts: 'System Alerts',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  noActiveAlerts: 'No Active Alerts',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  operatingNormally: 'System is operating normally',
}

/** The tier label of each alert card, from the words above. */
export const TIER_WORDS = {
  critical: `${WORDS.criticalAlias}${WORDS.pathogenDetected}`,
  high: WORDS.highAlias,
  watched: WORDS.moderateAlias,
} satisfies Record<Tier, string>

/** The word after an alert card's read count. */
export const MATCHES_WORDS = {
  critical: WORDS.dnaMatches,
  high: WORDS.dnaMatches,
  watched: WORDS.matches,
} satisfies Record<Tier, string>

// Words that the current (Dash) interface does not write; each carries its
// reason. They sit outside WORDS so that the fence, which holds every entry
// of WORDS to a Dash file, does not apply to them.
export const OWN_WORDS = {
  // The page heading, for assistive technology (Dash names the tab, not the page).
  page: 'Dashboard',
  // Accessible name of the banner: it describes every sample.
  banner: 'Verdict for all samples',
  // Section headings of this page; Dash places these parts without a heading.
  alerts: 'Alerts',
  samples: 'Samples',
  // The panel error does not touch the verdict, which is computed apart from it.
  panelErrorNote: 'The verdict above is not affected by this error.',
  // Accessible name of the figures' section; Dash's strip has no heading.
  figures: 'Figures',
  // Error texts of requests this page makes; Dash makes no such requests.
  alertsError: 'The alert panel could not be loaded',
  verdictError: 'The verdict could not be loaded',
  samplesError: 'The sample list could not be loaded',
  alertSamplesError: 'The samples of this detection could not be loaded',
  tilesError: 'The Dashboard figures could not be loaded',
  sampleTableError: 'The sample table could not be loaded',
  runTimeError: 'The run time could not be loaded',
  noticesError: 'The system alerts could not be loaded',
  // The answer to a 404 from GET /alerts/{taxid}/samples.
  alertSamplesGone: 'This list is no longer available: the detection has changed since the page was loaded.',
  // Where the full list cannot be fetched (attribution_taxid null).
  inAll: (n: number) => `${n} samples in all`,
  // Column headings of the full sample list of a detection; Dash's popover has none.
  columnRank: '#',
  columnPopoverReads: 'Reads',
  // An answer with computed_at null: no list was computed for these results.
  // Dash shows "System is operating normally" there, which claims a check
  // that was not made.
  noticesNotComputed: 'No system alerts have been computed for these results.',
  // A sample table without rows; Dash shows an empty grid.
  noSamplesInTable: 'No samples in this results folder yet',
  // The table's page controls; Dash's grid draws its own.
  rowsPerPage: 'Rows per page',
  previousPage: 'Previous page',
  nextPage: 'Next page',
  pageOf: (page: number, pages: number) => `Page ${page} of ${pages}`,
  // The bands of the freshness badge have no word in Dash; a screen reader needs one.
  bandFresh: 'recent',
  bandAgeing: 'ageing',
  bandOld: 'old',
  bandUnknown: 'age unknown',
  // Accessible name of the freshness badge.
  freshnessName: 'When the results last changed',
  // The page's foot.
  footLead: 'More of the dashboard is in the',
  footLink: 'current interface',
}

/** A percentage with two decimals, as Dash writes "{x:.2f}". */
export const percentText = (x: number) => x.toFixed(2)
