// The fixed words of the Validation page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites. Everything that depends on the data (the scope and
// criteria lines, each diagnosis's title, headline and detail, the BLAST
// state's title and message, the summary's checks, reads and failure lines,
// every card's badge, explanation, figures and detail line (on the Genome
// Coverage cards also the method metric and the genome breadth), the status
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
  // dash: nanometa_live/app/layouts/validation_layout.py
  readsPlaceholder: 'Select a species to inspect its reads...',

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
  // dash: nanometa_live/app/tabs/validation_render.py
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

  /** The match-quality section and its chart. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  matchTitle: 'Match % Distribution (Advanced)',
  // dash: nanometa_live/app/layouts/validation_layout.py
  matchIntro: 'How closely the sample DNA matches each species\' reference genome. Scores above 95% are strong matches; below 90% should be treated with caution.',
  // dash: nanometa_live/app/tabs/validation_render.py
  chartTitle: 'Match Quality by Species',
  // dash: nanometa_live/app/tabs/validation_render.py
  chartY: 'Match Quality (%)',
  // dash: nanometa_live/app/tabs/validation_render.py
  chartX: 'Species',

  /** The results table: its section, its twelve columns and their tooltips. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  tableTitle: 'Detailed Results Table (Advanced)',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tableIntro: 'Full numerical results for each species checked. Use for reporting or technical review.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colSpecies: 'Species',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colSample: 'Sample',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colTotal: 'Total Seqs',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colConfirmed: 'Confirmed',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colConfirmedPct: 'Confirmed %',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colMatch: 'Match %',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colRange: 'Identity range',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colAlign: 'Mean align (bp)',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colReadAlignment: 'Read Alignment %',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colReference: 'Reference',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colGenome: 'Genome (bp)',
  // dash: nanometa_live/app/layouts/validation_layout.py
  colStatus: 'Status',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipTotal: 'Total sequences classified as this species',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipConfirmed: 'Sequences confirmed by reference comparison',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipConfirmedPct: 'Percentage of sequences confirmed. 80%+ is strong evidence.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipMatch: 'Mean identity. 95%+ is a strong match.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipRange: 'Minimum-maximum per-read identity across the alignments (from blast.tsv).',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipAlign: 'Mean alignment length in base pairs.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipReadAlignment: 'Average percentage of each sequence that aligned to the reference. Higher = stronger matches. Computed per-method: BLAST uses qcovs, minimap2 uses span/qlen.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipReference: 'Reference genome accession the reads were compared against.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  tipGenome: 'Reference genome length in base pairs.',

  /** The per-read detail. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  readsTitle: 'Per-read Detail (Advanced)',
  // dash: nanometa_live/app/layouts/validation_layout.py
  readsIntro: 'Read-level evidence for one organism: the spread of per-read identity, alignment length and bitscore, which reference subjects the reads hit, a derived confidence call, and the individual reads behind it.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  readsChoice: 'Species / Sample:',
  // dash: nanometa_live/app/tabs/validation_tab_helpers.py
  readEntry: (species: string, taxid: number) => `${species} (taxid ${taxid})`,
  // dash: nanometa_live/app/tabs/validation_tab_helpers.py
  readEntryUnnamed: (taxid: number) => `taxid ${taxid}`,
  /** The per-read detail's heading: the result's species and sample, as Dash's match-quality chart labels a bar. */
  // dash: nanometa_live/app/tabs/validation_render.py
  readsHeading: (species: string, sample: string) => `${species} (${sample})`,
  // dash: nanometa_live/app/layouts/validation_layout.py
  exportReads: 'Export reads (TSV)',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  confidenceLabel: 'Classification confidence: ',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  confidenceScore: (score: string) => `(score ${score})`,
  // dash: nanometa_live/app/components/blast_detail_plots.py
  histogramY: 'Reads',
  // dash: nanometa_live/app/layouts/validation_layout.py
  subjectsTitle: 'Reference subjects',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colSubject: 'Reference subject',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colReads: 'Reads',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colMeanIdentity: 'Mean identity (%)',
  // dash: nanometa_live/app/layouts/validation_layout.py
  readsTableTitle: 'Per-read detail',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colRead: 'Read',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colBestHit: 'Best hit',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colIdentity: 'Identity (%)',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colLength: 'Aln length',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colBitscore: 'Bitscore',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colEvalue: 'E-value',
  // dash: nanometa_live/app/components/blast_detail_plots.py
  colQcov: 'Query cov (%)',

  /** The Genome Coverage sub-tab: the result choice, the two numbers and the cards. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  coverageChoice: 'Species / Sample:',
  // dash: nanometa_live/app/layouts/validation_layout.py
  coveragePlaceholder: 'Select a species to view coverage...',
  // dash: nanometa_live/app/layouts/validation_layout.py
  mapqLabel: 'Confidence filter:',
  // dash: nanometa_live/app/layouts/validation_layout.py
  mapqHelp: 'Filter out low-confidence alignments. 0 = show everything, 20+ = show only reliable matches. Increase this value if you see noisy results.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  depthLabel: 'Depth threshold:',
  /** The rest of Dash's tooltip; its first sentence names red, which this page does not use (OWN_WORDS.depthHelpMarked). */
  // dash: nanometa_live/app/layouts/validation_layout.py
  depthHelp: 'The default of 10x is a reasonable starting point for whole-genome data. Lower it (1-5x) for amplicon or low-coverage protocols; raise it (20-50x) for high-depth WGS runs where 10x is below the noise floor.',
  // dash: nanometa_live/app/layouts/validation_layout.py
  viewCoverage: 'View Coverage',
  /** A coverage card's measured genome breadth, named as the coverage statistics name it. */
  // dash: nanometa_live/viewmodels/validation_coverage_statements.py
  genomeCovered: 'Genome Covered',
  /** The depth plot's legend: the line's name (the stretches below the threshold are named by the API). */
  // dash: nanometa_live/app/components/coverage_plots.py
  depthLegend: 'Depth',
  /** The histogram of depth over covered positions (its bins, mean line and note are the API's). */
  // dash: nanometa_live/app/components/coverage_plots.py
  depthHistogramTitle: 'Distribution of coverage depth across covered positions',
  // dash: nanometa_live/app/components/coverage_plots.py
  depthHistogramX: 'Number of overlapping sequences',
  // dash: nanometa_live/app/components/coverage_plots.py
  depthHistogramY: 'Number of covered positions',

  /** The Consensus sub-tab. */
  // dash: nanometa_live/app/layouts/validation_layout.py
  consensusChoice: 'Species / Sample:',
  // dash: nanometa_live/app/layouts/validation_layout.py
  consensusPlaceholder: 'Select a species to view its consensus...',
  // dash: nanometa_live/app/layouts/validation_layout.py
  downloadFasta: 'Download FASTA',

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
  // The error of the Genome Coverage request; Dash makes no such request.
  coverageError: 'The coverage results could not be loaded.',
  // Shown when the server sends no sentence with its 404.
  unknownSample: 'No such sample in the current results.',
  // The server answers 404 for a sample it does not hold; the way back.
  showAllSamples: 'Show All Samples',
  // The accessible name of the sub-tab row, which Dash draws as tabs
  // without a name.
  subTabs: 'Validation methods',
  // The accessible name of the view choice's batch select; Dash shows only
  // its placeholder.
  batchChoice: 'Batch',
  // The accessible name of a card's progress bar, which Dash draws without one.
  percentValidated: 'Share of reads validated',
  // The mark on the previous view while the view or batch the operator chose
  // is requested; Dash shows a spinner over the cards instead.
  updating: 'Updating',
  // Why an export is disabled while the view shown is being replaced: the
  // link would download the view the server holds next. Dash has no such
  // state.
  exportWhileUpdating: 'Updating: the export follows the view once it has loaded.',
  // The per-read choice is two selects (ruling T9-a): Dash has one list
  // under the label "Species / Sample:", which names the pair here.
  readsSample: 'Sample to show',
  // The second select of the per-read choice: one sample's results (T9-a).
  readsOrganism: 'Species in that sample',
  // The error of the per-read request this page makes; Dash parses the file
  // inside its callback and shows nothing on failure.
  readsError: 'The per-read detail could not be loaded.',
  // The position of the per-read page, which the server pages (ruling 3);
  // Dash's grid pages itself in the browser.
  readsPage: (first: string, last: string, total: string) => `Reads ${first} to ${last} of ${total}`,
  // The result the URL names has left the view (a batch without it, or a
  // results change): no other result is shown in its place (final review
  // F1), on the per-read detail and the Genome Coverage sub-tab alike.
  // States no data; Dash's dropdowns simply lose the value.
  resultGone: 'The result chosen is not in this view.',
  // The two selects of the Genome Coverage choice, as the per-read choice
  // (ruling T9-a): one list of every coverage result held an option per
  // result of the run.
  coverageSample: 'Sample to show',
  // The second select of the Genome Coverage choice: one sample's results.
  coverageOrganism: 'Species in that sample',
  // The first sentence of Dash's depth-threshold tooltip names red; this
  // page draws the stretches below the threshold amber (plan 3f ruling 3).
  depthHelpMarked: 'Below this depth (x), regions are marked amber on the depth plot.',
  // Dash applies each number as it is typed; here the two numbers are
  // checked and then applied together.
  apply: 'Apply',
  // Why a confidence filter is refused before Apply; Dash's number input
  // has the same bounds and sends nothing outside them.
  mapqRange: 'Enter a whole number from 0 to 60.',
  // Why a depth threshold is refused before Apply, as above.
  depthRange: 'Enter a whole number from 1 to 1000.',
  // The error of one coverage result's request; Dash reads the PAF inside
  // its callback and draws an empty figure on failure.
  coverageDetailError: 'The coverage plots could not be loaded.',
  // The error of the Consensus request; Dash makes no such request.
  consensusError: 'The consensus results could not be loaded.',
  // The two selects of the Consensus choice, as the Genome Coverage choice
  // (ruling T9-a); Dash has one list under "Species / Sample:".
  consensusSample: 'Sample to show',
  // The second select of the Consensus choice: one sample's results.
  consensusOrganism: 'Species in that sample',
}
