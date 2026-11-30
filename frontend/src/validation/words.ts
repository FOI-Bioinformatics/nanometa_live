// The fixed words of the Validation page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites. Everything that depends on the data (the scope and
// criteria lines, each diagnosis's title, headline and detail, the BLAST
// state's title and message, the summary's checks, reads and failure lines,
// every card's badge, explanation, figures and detail line, the status
// filter's and the sort's options, the batch choices and the overflow
// sentence, and each state's message) is sent by the API and shown as sent.
// Keep one entry per line: the fence reads line by line.

export const WORDS = {
  /** The page's name, as the current interface's tab names it. */
  // dash: nanometa_live/app/app.py
  page: 'Validation',

  /** The heading and the introduction. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  heading: 'Species Confirmation Results',
  // dash: nanometa_live/app/layouts/validation_layout.py
  intro: 'This page checks whether the organisms identified by the classifier are correct by comparing the DNA sequences against known reference genomes. Species marked \'Confirmed\' have strong evidence; \'Partial\' or \'Low Confidence\' results should be interpreted with caution.',

  /** The scope and criteria banner. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  bannerTitle: 'What you see here vs Dashboard / Organism tabs',
  // dash: nanometa_live/app/layouts/validation_layout.py
  scopeLabel: 'Scope: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  scopeBefore: 'validation runs only for species you have enabled in the ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  scopeTab: 'Watchlist & Preparation',
  // dash: nanometa_live/app/layouts/validation_layout.py
  scopeGenome: ' tab and for which a reference genome has been downloaded ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  scopeSameTab: '(same tab). A Kraken2 hit on the Organisms tab will not ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  scopeAfter: 'appear here unless those two preconditions are met.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  sampleFilterLabel: 'Sample filter: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  sampleFilter: 'the global sample selector at the top of the dashboard applies here too. ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  criteriaLabel: 'Validation status thresholds: ',

  /** The view choice, shown when per-batch files exist. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  view: 'View:',
  // dash: nanometa_live/app/layouts/validation_layout.py
  viewCumulative: 'Cumulative (run so far)',
  // dash: nanometa_live/app/layouts/validation_layout.py
  viewBatch: 'Single batch',
  // dash: nanometa_live/app/layouts/validation_layout.py
  batchPlaceholder: 'Select a batch...',

  /** The sub-tabs. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  tabBlast: 'Sequence Matching',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tabCoverage: 'Genome Coverage',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tabConsensus: 'Consensus',

  /** The summary card and its four counts. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  summaryTitle: 'Validation Summary',
  // dash: nanometa_live/app/layouts/validation_layout.py
  confirmed: 'Confirmed',
  // dash: nanometa_live/app/layouts/validation_layout.py
  partial: 'Partial',
  // dash: nanometa_live/app/layouts/validation_layout.py
  low: 'Low Confidence',
  // dash: nanometa_live/app/layouts/validation_layout.py
  noData: 'No Data',

  /** The card controls and the export. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  filterBy: 'Filter by Status:',
  // dash: nanometa_live/app/layouts/validation_layout.py
  sortBy: 'Sort By:',
  // dash: nanometa_live/app/layouts/validation_layout.py
  exportReport: 'Export Report',
  // dash: nanometa_live/app/tabs/validation_tab.py
  noMatch: (filter: string) => `No BLAST results match the filter: ${filter}`,

  /** A result card's three figures and their hints. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  readsValidated: 'Reads validated',
  // dash: nanometa_live/app/layouts/validation_layout.py
  meanIdentity: 'Mean identity',
  // dash: nanometa_live/app/layouts/validation_layout.py
  identityHint: '95%+ is a strong match',
  // dash: nanometa_live/app/layouts/validation_layout.py
  readAlignment: 'Read Alignment %',
  // dash: nanometa_live/app/layouts/validation_layout.py
  readAlignmentHint: 'Higher = stronger',
  // dash: nanometa_live/app/layouts/validation_layout.py
  sampleLine: (sample: string) => `Sample: ${sample}`,

  /** The footer under the cards, which are capped at 30 until Show all. */
  // dash: nanometa_live/app/tabs/validation_tab_helpers.py
  showing: (shown: number, total: number) => `Showing ${shown} of ${total} results.`,
  // dash: nanometa_live/app/tabs/validation_tab_helpers.py
  showAll: (total: number) => `Show all ${total}`,
  // dash: nanometa_live/app/tabs/validation_tab_helpers.py
  showingAll: (total: number) => `Showing all ${total} results.`,

  /** The help card. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpTitle: 'Understanding This Page',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpStatusHeading: 'What The Status Means',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpConfirmedLabel: 'Confirmed: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpConfirmed: 'Strong match to a known reference genome. High confidence this organism is present.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpPartialLabel: 'Partial: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpPartial: 'Some evidence, but not conclusive. May need more sequencing data or could be a related species.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpLowLabel: 'Low Confidence: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpLow: 'Weak match. The identification may be incorrect - treat with caution.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpNoDataLabel: 'No Data: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpNoData: 'Confirmation check has not run yet or no reference genome is available.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  helpTodoHeading: 'What To Do',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoConfirmedLabel: 'Confirmed species: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoConfirmed: 'Proceed with confidence. Report and act on findings.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoPartialLabel: 'Partial match: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoPartial: 'Continue sequencing for more data, or verify with an alternative method.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoLowLabel: 'Low confidence: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoLow: 'Do not rely on this identification. Re-sequence or use a different detection method before taking action.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoNoDataLabel: 'No data: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  todoNoData: 'Wait for the pipeline to finish, or check that validation is enabled in the Configuration tab.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  importantLabel: 'Important: ',
  // dash: nanometa_live/app/layouts/validation_layout.py
  important: 'Even confirmed results should be interpreted alongside other evidence. Validation reduces false positives but does not replace clinical judgment.',
}

export const OWN_WORDS = {
  // The error of the request this page makes; Dash makes no such request.
  validationError: 'The validation results could not be loaded.',
  // Shown when the server sends no sentence with its 404.
  unknownSample: 'No such sample in the current results.',
  // The server answers 404 for a sample it does not hold; the way back.
  showAllSamples: 'Show All Samples',
  // The accessible name of the sub-tab row, which Dash draws as tabs
  // without a name.
  subTabs: 'Validation methods',
  // The hint of a sub-tab that exists only in the current interface, as the
  // navigation words a page not yet ported.
  inCurrentInterface: 'in the current interface',
  // The accessible name of the view choice's batch select; Dash shows only
  // its placeholder.
  batchChoice: 'Batch',
  // The accessible name of a card's progress bar, which Dash draws without one.
  percentValidated: 'Share of reads validated',
  // The mark on the previous view while the view or batch the operator chose
  // is requested; Dash shows a spinner over the cards instead.
  updating: 'Updating',
}
