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
  /** The control that opens the Pathogen Report: "View Report" (critical), "Report" (high), "Details" (watched). */
  // dash: nanometa_live/app/components/pathogen_alert.py
  viewReport: 'View Report',
  // dash: nanometa_live/app/components/pathogen_alert.py
  report: 'Report',
  // dash: nanometa_live/app/components/pathogen_alert.py
  details: 'Details',
  /** The attribution row's label, its "+N more" pill, the popover header and a chip's title. */
  // dash: nanometa_live/app/components/attribution.py
  detectedIn: 'DETECTED IN:',
  /** The attribution row's accessible name, the pathogen report's word for the same list. */
  // dash: nanometa_live/app/tabs/dashboard_render.py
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
  // dash: nanometa_live/viewmodels/dashboard.py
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

  /** The help dialog (dashboard-help-modal), the parts that describe this page. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  help: 'Help',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpTitle: 'Dashboard Help',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpVerdictHeading: 'Clinical Verdict Banner',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpVerdictLead: 'The banner at the top shows the overall clinical conclusion.',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpAlertsHeading: 'Pathogen Alerts',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpAlerts: 'When a monitored pathogen is detected, alert cards appear below the verdict banner. Each card shows the organism, read count, and recommended action.',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpMetricsHeading: 'Supporting Metrics',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpSequencesLabel: 'Sequences Analyzed: ',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpSequences: 'Total DNA fragments processed.',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpQualityLabel: 'Sample Quality: ',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpQuality: 'Overall data quality based on Q-score.',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpOrganismsLabel: 'Organisms Found: ',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpOrganisms: 'Species with reads, plus organisms identified only to genus (same count as the Organisms tab).',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpRunTimeLabel: 'Run Time: ',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpRunTime: 'Elapsed time since analysis started.',
  /** The second sentence of "Sample Details"; the first names an accordion this page does not have. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpSampleRow: 'Click a row to filter other tabs to that sample.',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpThreatHeading: 'Threat Levels',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpThreatLead: 'Each watched organism carries a threat level set by its watchlist entry:',
  /** The legend under it (threat_legend_block): each level's label and meaning. */
  // dash: nanometa_live/core/config/threat_levels.py
  threatCritical: 'Critical',
  // dash: nanometa_live/core/config/threat_levels.py
  threatCriticalMeaning: 'Highest-risk organisms: select agents and BSL-3+ pathogens. A detection calls for immediate notification and action per local protocol.',
  // dash: nanometa_live/core/config/threat_levels.py
  threatHigh: 'High risk',
  // dash: nanometa_live/core/config/threat_levels.py
  threatHighMeaning: 'High-risk pathogens, such as BSL-2 organisms with resistance or invasiveness concerns. A detection warrants prompt review and follow-up.',
  // dash: nanometa_live/core/config/threat_levels.py
  threatModerate: 'Moderate',
  // dash: nanometa_live/core/config/threat_levels.py
  threatModerateMeaning: 'Common clinical or environmental pathogens. Detections are informational and worth monitoring in context.',
  // dash: nanometa_live/core/config/threat_levels.py
  threatLow: 'Low',
  // dash: nanometa_live/core/config/threat_levels.py
  threatLowMeaning: 'Low-virulence or commensal organisms. Logged for completeness; no immediate action is expected from a detection.',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  helpClose: 'Close',

  /** The general alerts: the section title and the words of an empty list. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  systemAlerts: 'System Alerts',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  noActiveAlerts: 'No Active Alerts',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  operatingNormally: 'System is operating normally',

  /** The Export Results control and its dialog (report-export-modal). */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  exportResults: 'Export Results',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  outputDirectory: 'Output Directory',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  outputPlaceholder: 'Path to export directory...',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  includeRaw: 'Include raw data files (kraken2, fastp, validation)',
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  generateReport: 'Generate Report',
  /** Closes the dialog before an export; cancels the export while it runs, as Dash's export-cancel-btn does. */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  exportCancel: 'Cancel',
  /** Closes the dialog once an export ended (Dash's dialogs close with this word). */
  // dash: nanometa_live/app/layouts/dashboard_layout.py
  exportClose: 'Close',
  /** The folder browser's control beside the folder box, as the configuration's path fields write it. */
  // dash: nanometa_live/app/components/config_form.py
  browse: 'Browse',
}

/** The tier label of each alert card, from the words above. */
export const TIER_WORDS = {
  critical: `${WORDS.criticalAlias}${WORDS.pathogenDetected}`,
  high: WORDS.highAlias,
  watched: WORDS.moderateAlias,
} satisfies Record<Tier, string>

/** The label of each alert card's report control, as each Dash card writes it. */
export const REPORT_CONTROL_WORDS = {
  critical: WORDS.viewReport,
  high: WORDS.report,
  watched: WORDS.details,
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
  // Accessible name of the two regions that announce the answer to Acknowledge; Dash shows a toast.
  acknowledgeNotices: 'Acknowledgement notices',
  // Acknowledge came back with no answer, or none the page can read: whether it was recorded is not known.
  acknowledgeFailed: 'No usable answer arrived. Once the alerts are read again, they show whether it was recorded.',
  // The sample table's column of watched organisms; Dash's table has none.
  columnWatched: 'Watched',
  columnWatchedTip: 'Alerts of the run in this sample: watched organisms that reach their alert threshold in this sample alone, most reads first',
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
  // The bands of the freshness badge have no word in Dash; a screen reader needs one.
  bandFresh: 'recent',
  bandAgeing: 'ageing',
  bandOld: 'old',
  bandUnknown: 'age unknown',
  // Accessible name of the freshness badge.
  freshnessName: 'When the results last changed',
  // The help dialog's colour sentence. Dash's reads "amber (monitoring or
  // screening in progress)"; this page shows screening in progress in blue
  // (the verdict's tone is info) and every state that needs attention in
  // amber, and names each state in words (a correction, parity row DASH-34).
  helpVerdictColours: 'Background color indicates urgency: green (all clear), red (action required), blue (screening in progress), amber (monitoring, or a result that needs attention) and grey (standby). Each state is also named in words.',
  // The export's report.html, downloaded through the browser; Dash writes the folder only (decision C of plan 4c).
  downloadReport: 'Download report.html',
  // Accessible name of the export dialog's notice regions; Dash's message area has none.
  exportNotices: 'Export notices',
  // GET /exports/defaults failed without a sentence; Dash fills no default folder.
  exportDefaultsError: 'The default export folder could not be read.',
  // A write that got no answer (or none within 30 s); Dash runs its export in process.
  exportRequestFailed: 'The request could not be completed, so it is not known whether an export started.',
  // A 403 without a sentence of its own; Dash has no write guard.
  exportDenied: 'The export was refused by the server. Reload the page to continue.',
  // Offered under a 403 whose body says a reload can help; Dash's message offers none.
  exportReload: 'Reload',
  // GET /jobs/{id} failed without a sentence; Dash reads its progress in process.
  exportJobUnreadable: 'The progress of this export could not be read.',
  // GET /exports/{id} failed without a sentence; Dash states its outcome in process.
  exportStatusUnreadable: 'The outcome of this export could not be read.',
}

/** A percentage with two decimals, as Dash writes "{x:.2f}". */
export const percentText = (x: number) => x.toFixed(2)
