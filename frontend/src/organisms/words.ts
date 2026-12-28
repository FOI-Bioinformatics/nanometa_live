// The fixed words of the Organisms page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites, so a change of wording on one side is a change on the
// other. Everything the API sends (state titles and messages, notes, the depth
// caveat, the banner, status, threat and rank words, abundance text,
// read-support and validation words) is shown as sent and is not written here.
// Keep one entry per line: the fence reads line by line.

export const WORDS = {
  /** The summary card's heading. */
  // dash: nanometa_live/app/components/organism_components.py
  summaryHeading: 'Organism Analysis Summary',
  // dash: nanometa_live/app/components/organism_components.py
  organismsFound: 'Organisms Found',
  // dash: nanometa_live/app/components/organism_components.py
  sequencesAnalyzed: 'DNA Sequences Analyzed',
  // dash: nanometa_live/app/components/organism_components.py
  sequencesIdentified: 'Sequences Identified',
  // dash: nanometa_live/app/components/organism_components.py
  sequencesIdentifiedTooltip: 'Percentage of DNA sequences that could be matched to a known organism. Higher is better. Values below 50% may indicate database limitations or novel organisms.',
  // dash: nanometa_live/app/components/organism_components.py
  mostAbundant: 'Most Abundant:',
  // dash: nanometa_live/app/components/organism_components.py
  notAvailable: 'N/A',

  /** The watched section's heading and its detected/total badge. */
  // dash: nanometa_live/app/layouts/main_layout.py
  watchedHeading: 'Watched Organisms',
  // dash: nanometa_live/app/tabs/organisms_render.py
  watchedCount: (detected: number, total: number) => `${detected}/${total}`,
  // dash: nanometa_live/app/tabs/organisms_render.py
  detectedHeading: (n: number) => `Detected (${n})`,
  // dash: nanometa_live/app/tabs/organisms_render.py
  notDetectedToggle: (n: number) => `Not Detected (${n})`,

  /** The headings of the other sections of the page (Task 9). */
  // dash: nanometa_live/app/layouts/main_layout.py
  organismResults: 'Organism Results',
  // dash: nanometa_live/app/layouts/main_layout.py
  topOrganisms: 'Top Organisms Found',

  /** The cards. */
  // dash: nanometa_live/app/components/organism_components.py
  ofAllSequences: (text: string) => `${text} of all DNA sequences`,
  // dash: nanometa_live/app/components/organism_components.py
  sequencesIdentifiedAfter: 'DNA sequences identified',
  // dash: nanometa_live/app/components/organism_components.py
  identifiedAt: (rank: string) => `Identified at ${rank} level`,
  // dash: nanometa_live/app/components/organism_components.py
  notDetected: 'Not detected',
  // dash: nanometa_live/app/components/organism_components.py
  notDetectedInSample: 'Not detected in this sample',
  /** The card's control that opens the Pathogen Report. */
  // dash: nanometa_live/app/components/organism_components.py
  details: 'Details',
  /** The card's control that opens the validation dialog. */
  // dash: nanometa_live/app/components/organism_components.py
  validate: 'Validate',

  /** The on-demand validation's dialog. The organism a template names is the server's or the card's. */
  // dash: nanometa_live/app/layouts/main_layout.py
  validateTitle: 'On-Demand BLAST Validation',
  // dash: nanometa_live/app/layouts/main_layout.py
  validateMethod: 'Validation Method:',
  // dash: nanometa_live/app/layouts/main_layout.py
  validateStart: 'Start Validation',
  // dash: nanometa_live/app/layouts/main_layout.py
  validateCancel: 'Cancel validation',
  // dash: nanometa_live/app/layouts/main_layout.py
  validateClose: 'Close',
  // dash: nanometa_live/app/layouts/main_layout.py
  validateLeaves: 'Closing this dialog leaves the validation running.',
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateTaxid: (taxid: number) => `Taxid: ${taxid}`,
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateReads: (reads: string) => `${reads} reads`,
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateSample: (sample: string) => `Sample: ${sample}`,
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateReady: 'Ready to start validation. Click \'Start Validation\' to begin.',
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateStarting: 'Starting the validation...',
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateRunning: (organism: string) => `An on-demand validation of ${organism} is running. One validation runs at a time.`,
  /** One taken up from another tab, until the server has named its organism. */
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateRunningUnnamed: 'An on-demand validation is starting or ending.',
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateCancelling: 'Cancelling...',
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  leftRunningTitle: 'Validation still running',
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  leftRunning: (organism: string) => `The validation of ${organism} continues. Press Validate on an organism to see it or to cancel it.`,
  /** The name of the notices on the page. */
  // dash: nanometa_live/app/tabs/on_demand_dialog.py
  validateNotices: 'On-demand validation',

  /** The overflow controls and the nouns they name. */
  // dash: nanometa_live/app/tabs/organisms_render.py
  showMore: (n: number, noun: string) => `Show ${n} more ${noun}`,
  // dash: nanometa_live/app/tabs/main_tab.py
  showFewerWatched: 'Show fewer watched organisms',
  // dash: nanometa_live/app/tabs/organisms_render.py
  watchedNoun: 'watched organisms',
  // dash: nanometa_live/app/tabs/organisms_render.py
  organismsNoun: 'organisms',

  /** The watched section's information tooltip and its empty watchlist. */
  // dash: nanometa_live/app/layouts/main_layout.py
  blastInfoLabel: 'BLAST validation information',
  // dash: nanometa_live/app/layouts/main_layout.py
  blastInfoPrefix: 'When BLAST validation is enabled, watched species are verified against reference genomes.',
  // dash: nanometa_live/app/layouts/main_layout.py
  noWatchedTitle: 'No Watched Organisms',

  /** The export menu. */
  // dash: nanometa_live/app/layouts/main_layout.py
  exportMenu: 'Export',
  // dash: nanometa_live/app/layouts/main_layout.py
  exportTxt: 'Export Report (TXT)',
  // dash: nanometa_live/app/layouts/main_layout.py
  exportCsv: 'Export Data (CSV)',
  // dash: nanometa_live/app/layouts/main_layout.py
  exportXlsx: 'Export Excel (XLSX)',

  /** The top organisms section. */
  // dash: nanometa_live/app/layouts/main_layout.py
  topHint: 'See Taxonomy tab for charts',
  // dash: nanometa_live/app/tabs/main_tab.py
  showFewerOrganisms: 'Show fewer organisms',

  /** The filters. */
  // dash: nanometa_live/app/layouts/main_layout.py
  filtersHeading: 'Advanced Filters (Optional)',
  // dash: nanometa_live/app/layouts/main_layout.py
  showTop: 'Show Top:',
  // dash: nanometa_live/app/layouts/main_layout.py
  showTopHelp: 'Display top N organisms by abundance',
  // dash: nanometa_live/app/layouts/main_layout.py
  minAbundance: 'Minimum Abundance (%):',
  // dash: nanometa_live/app/layouts/main_layout.py
  minAbundanceHelp: 'Hide organisms below this abundance (%); 0 shows all',
  // dash: nanometa_live/app/layouts/main_layout.py
  taxRank: 'Taxonomic Rank:',

  /** The table. */
  // dash: nanometa_live/app/layouts/main_layout.py
  tableHeading: 'Detailed Data Table (Advanced)',
  // dash: nanometa_live/app/layouts/main_layout.py
  tableIntro: 'This table shows all technical details from the analysis. Most operators can use the visual cards above for easier interpretation.',
  // dash: nanometa_live/app/layouts/main_layout.py
  columnName: 'Organism Name',
  // dash: nanometa_live/app/layouts/main_layout.py
  columnRank: 'Classification Level',
  // dash: nanometa_live/app/layouts/main_layout.py
  columnReads: 'DNA Sequences',
  // dash: nanometa_live/app/layouts/main_layout.py
  columnAbundance: 'Abundance (%)',

  /** The help card (_main_help_card). */
  // dash: nanometa_live/app/layouts/main_layout.py
  helpHeading: 'Need Help?',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpLead: 'Understanding Your Results:',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpWatchedLabel: 'Watched Organisms: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpWatched: 'Species you\'ve added to your watchlist appear in the highlighted section',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpAbundanceLabel: 'Abundance bar: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpAbundance: 'Shows what % of total DNA sequences belong to this organism',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpSequencesLabel: 'DNA Sequences: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpSequences: 'Higher numbers indicate more confident identification',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpSupportLabel: 'Read support: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpSupport: 'High at 100 or more classified reads, moderate at 20 to 99, low below that. It counts reads only and does not confirm the identification; the Validation tab does',
  // dash: nanometa_live/app/layouts/main_layout.py
  helpBlastLabel: 'BLAST Validation: ',
  /** Followed by the legend the API sends (filters.validation_legend), in place of Dash's colour legend. */
  // dash: nanometa_live/app/layouts/main_layout.py
  helpBlast: 'When enabled, verifies watched species against reference genomes.',
  // dash: nanometa_live/app/layouts/main_layout.py
  viewGuide: 'View Full Operator Guide',

  /** The operator guide (_main_operator_guide_modal), the parts that describe this interface. */
  // dash: nanometa_live/app/layouts/main_layout.py
  guideTitle: 'Operator Quick Reference Guide',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideWorkflow: 'Basic Workflow',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideConfigureLabel: '1. Configure: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideConfigure: 'Set input directory and Kraken2 database in Configuration tab',
  // dash: nanometa_live/app/layouts/main_layout.py
  guidePrepareLabel: '2. Prepare: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  guidePrepare: 'Select organisms to monitor and download reference genomes in the Watchlist & Preparation tab',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideStartLabel: '3. Start: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideStart: 'Click \'Start Analysis\' to begin processing',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideMonitorLabel: '4. Monitor: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideMonitor: 'Watch Dashboard for pathogen alerts and status',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideReviewLabel: '5. Review: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideReview: 'Check Organisms tab for detailed results',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideExportLabel: '6. Export: ',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideExport: 'Download reports using Export menu',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideTips: 'Tips',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideTipSelector: 'Use the sample selector dropdown to filter by barcode',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideTipSort: 'Click column headers in tables to sort data',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideTipHover: 'Hover over elements for additional information',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideTipBlast: 'Enable BLAST validation for high-confidence pathogen detection',
  // dash: nanometa_live/app/layouts/main_layout.py
  guideClose: 'Close',

  /** A card's star, off and on. */
  // dash: nanometa_live/app/components/organism_components.py
  watch: 'Watch',

  /** The answers to the question before a star ends a present alert. */
  // dash: nanometa_live/app/components/watch_confirm.py
  keepWatching: 'Keep watching',
  // dash: nanometa_live/app/components/watch_confirm.py
  switchOff: 'Switch off',

  /** The freshness row's per-sample title. */
  // dash: nanometa_live/app/components/freshness_pill.py
  sinceLastData: (sample: string, label: string) => `${sample}: ${label} since last data`,
}

// Words that the current (Dash) interface does not write. They name controls
// that exist only in this page, so no citation can exist; each carries its
// reason. They sit outside WORDS so that the fence, which holds every entry of
// WORDS to a Dash file, does not apply to them.
export const OWN_WORDS = {
  // Dash applies filters with "Apply Filters"; this page applies them at once,
  // so the control that remains is the return to the defaults.
  reset: 'Reset',
  // Dash has the freshness pills in an unlabelled status region; a group
  // needs a name for assistive technology.
  freshnessGroup: 'Age of the last data of each sample',
  // Dash's sentence points to its "Watchlist & Preparation" tab; this
  // interface has a Watchlist page, and the star of a card adds a species.
  noWatchedMessage: 'Add species on the Watchlist page, or with the star of an organism.',
  // The three bands of the freshness row have no word in Dash (its colours
  // carry them); a screen reader needs one for each.
  bandFresh: 'recent',
  bandAgeing: 'ageing',
  bandOld: 'old',
  bandUnknown: 'age unknown',
  // Above FRESHNESS_PILLS samples the pills are behind a button: 96 of them pushed the results off the screen.
  freshnessSummary: (parts: readonly string[]) => `Last data by sample: ${parts.join(', ')}`,
  freshnessShow: (n: number) => `Show all ${n} samples`,
  freshnessHide: 'Hide samples',
  // Shown when the server sends no sentence with its 404.
  unknownSample: 'No such sample in the current results.',
  // The server answers 404 for a sample it does not hold; the way back.
  showAllSamples: 'Show All Samples',
  // Whether a validation is possible could not be read; Dash reads it in process.
  validateOfferError: 'Whether a validation is possible could not be read from the server.',
  validateTryAgain: 'Try again',
  // A validation this server's jobs do not hold (Dash's, or an earlier session's), named by the sentence above it.
  // Dash says the same of one started here ("cancel it there"), in the sentence that names its organism.
  validateNotHere: 'It was not started from this interface, so it cannot be cancelled here.',
  // The outcome's link. Dash's sentence ("The result is on the Validation tab.") names the tab without leading to it.
  validateResult: 'Show the result on the Validation page',
  // The same where no one result is to be shown.
  validatePage: 'Open the Validation page',
  // The live regions of a star's answer (the Watchlist page's are its own); Dash states it in a toast.
  watchNotices: 'Watch notices',
  // No answer to a star's request; Dash changes the watchlist in process.
  watchFailed: 'The request could not be completed. The cards show what the server now holds.',
  // No answer, or an answer that is neither a job nor a refusal; Dash starts the validation in process.
  validateRequestFailed: 'The request could not be completed. If a validation was started, the Organisms page shows it.',
}
