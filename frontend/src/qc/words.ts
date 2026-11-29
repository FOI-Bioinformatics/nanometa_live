// The fixed words of the Quality Control page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites. Everything that depends on the data (the stage strip's
// headings, counts, notes, subtitles and rates, the guidance's lead, items and
// body, every figure, band word and note of the two cards, the source heading
// beside "After filtering", the ten statistic lines, and each state's title
// and message) is sent by the API and shown as sent. Keep one entry per line:
// the fence reads line by line.

export const WORDS = {
  /** The page's name, as the current interface's tab names it. */
  // dash: nanometa_live/app/app.py
  page: 'Quality Control',

  /** The stage strip before any data exists, or without a results folder. */
  // dash: nanometa_live/app/tabs/qc_tab_helpers.py
  waitingForData: 'Waiting for data...',

  /** The heading above the two cards; the API names the source beside it. */
  // dash: nanometa_live/app/layouts/qc_layout.py
  afterFiltering: 'Read Quality — After filtering',

  /** The Base Quality card. */
  // dash: nanometa_live/app/components/organism_components.py
  baseQuality: 'Base Quality',
  // dash: nanometa_live/app/components/organism_components.py
  baseQualityQuestion: ' - How accurate is each letter of the DNA sequence?',
  // dash: nanometa_live/app/components/organism_components.py
  q20: 'Q20+',
  // dash: nanometa_live/app/components/organism_components.py
  q20Accuracy: ' (99% accurate)',
  // dash: nanometa_live/app/components/organism_components.py
  q30: 'Q30+',
  // dash: nanometa_live/app/components/organism_components.py
  q30Accuracy: ' (99.9% accurate)',
  // dash: nanometa_live/app/components/organism_components.py
  totalBases: 'Total Bases',
  /** The sparkline's reference lines. */
  // dash: nanometa_live/app/components/organism_components.py
  refQ20: 'Q20',
  // dash: nanometa_live/app/components/organism_components.py
  refQ30: 'Q30',

  /** The Read Statistics card. */
  // dash: nanometa_live/app/components/organism_components.py
  readStatistics: 'Read Statistics',
  // dash: nanometa_live/app/components/organism_components.py
  readStatisticsQuestion: ' - How long are the DNA sequences?',
  // dash: nanometa_live/app/components/organism_components.py
  meanLength: 'Mean Length',
  // dash: nanometa_live/app/components/organism_components.py
  n50: 'N50',
  // dash: nanometa_live/app/components/organism_components.py
  n50Metric: ' (length metric)',
  // dash: nanometa_live/app/components/organism_components.py
  gcContent: 'GC Content',

  /** A card the view holds no data for (null), in an "ok" view. */
  // dash: nanometa_live/app/tabs/qc_tab.py
  noBaseQualityTitle: 'No Quality Data',
  // dash: nanometa_live/app/tabs/qc_tab.py
  noBaseQualityMessage: 'Base quality metrics will appear here once data is loaded',
  // dash: nanometa_live/app/tabs/qc_tab.py
  noReadStatisticsTitle: 'No Read Statistics',
  // dash: nanometa_live/app/tabs/qc_tab.py
  noReadStatisticsMessage: 'Read statistics will appear here once data is loaded',

  /** The technical statistics: the section's title, its lead and the four groups. */
  // dash: nanometa_live/app/layouts/qc_layout.py
  technicalTitle: 'Technical Statistics (Advanced)',
  // dash: nanometa_live/app/layouts/qc_layout.py
  technicalLead: 'These are technical statistics from the analysis pipeline. Most operators won\'t need these - use the visual indicators above.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  groupFiltering: 'Quality Filtering',
  // dash: nanometa_live/app/layouts/qc_layout.py
  groupRemoval: 'Removal Reasons (Technical)',
  // dash: nanometa_live/app/layouts/qc_layout.py
  removalNote: '(percentages of total removed sequences)',
  // dash: nanometa_live/app/layouts/qc_layout.py
  groupClassification: 'Organism Classification',
  // dash: nanometa_live/app/layouts/qc_layout.py
  groupFiles: 'File Processing',

  /** The help card. */
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpHeading: 'Understanding This Page',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpColumns: 'Sample Breakdown columns:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpCumulReadsLabel: 'Cumulative — Filtered reads:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpCumulReads: 'Reads that passed quality filtering, summed across every batch since the run started. Sourced from the Kraken2 cumulative report.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpCumulRateLabel: 'Cumulative — Classification rate:',
  /** Dash goes on to give its cell colours; this page tells the bands apart by word (QC-78). */
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpCumulRate: 'Fraction of filtered reads that Kraken2 assigned to a taxon, across the whole run.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpLatestLabel: 'Latest batch — Filtered reads / Classification rate:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpLatest: 'Same two metrics restricted to the most recent batch report. In batch-mode runs these equal the cumulative values.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpQLabel: 'Avg. Q score:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpQ: 'Mean Phred quality per post-filter read (SeqKit). For nanopore data a mean Q ≥ 15 is typical; values below Q10 suggest a degraded flow cell.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpInterpreting: 'Interpreting the values:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpLowRateLabel: 'Cumulative classification rate below 50%:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpLowRate: 'Most reads did not match the reference database. Confirm the correct Kraken2 database is configured and check sample purity.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpMidRateLabel: 'Cumulative classification rate 50–79%:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpMidRate: 'Partial coverage of the sample by the database. Results are usable but review the unclassified fraction before drawing conclusions.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpDivergeLabel: 'Latest batch rate diverges from cumulative:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpDiverge: 'The most recent batch differs from the run so far — useful for spotting contamination appearing late in a run.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpLowQLabel: 'Low mean Q score:',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpLowQ: 'Consider flow-cell health and library quality. Downstream identification can still be informative; cross-check with the Validation tab.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  helpButton: 'View Full Technical Details',

  /** The QC Help dialog (correction C9: what the charts and lines measure). */
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogTitle: 'QC Help',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogSources: 'The charts read fastp\'s reports when they exist, else SeqKit\'s statistics, else the Kraken2 reports. fastp and SeqKit count the reads that passed the read filter; Kraken2 counts the reads it classified or left unclassified. The charts cover all samples, whatever sample is selected.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogOverTime: 'In the two upper charts each point is one sample, placed at the time its output was last written, with the reads and base pairs of that sample and of every sample before it. They do not show a sample\'s progress batch by batch.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogPerSample: 'The lower two charts show the reads and base pairs of each sample.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogFiltering: 'QUALITY FILTERING states the reads counted before the read filter, the reads that passed it and the reads it removed. The filter is the read filter configured for the run (QC tool, minimum read length and minimum mean quality in the Configuration tab). A count before filtering is recorded by fastp and by chopper; where the read filter recorded none, the lines state that the count was not recorded.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogRemoval: 'REMOVAL REASONS (too low quality, too short, too low complexity) are recorded by fastp only, each as a share of the reads removed.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogClassification: 'ORGANISM CLASSIFICATION states the reads Kraken2 classified and left unclassified, each as a share of all reads Kraken2 processed.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogFiles: 'FILE PROCESSING states the number of input files processed and the number still waiting in the input folder.',
  // dash: nanometa_live/app/layouts/qc_layout.py
  dialogClose: 'Close',
}

export const OWN_WORDS = {
  // The error of the request this page makes; Dash makes no such request.
  qcError: 'The quality data could not be loaded.',
  // Shown when the server sends no sentence with its 404.
  unknownSample: 'No such sample in the current results.',
  // The server answers 404 for a sample it does not hold; the way back.
  showAllSamples: 'Show All Samples',
  // The accessible name of the stage strip, which Dash draws without one.
  stripName: 'Processing stages',
  // The direction of the mean length's change, which Dash shows by an arrow's
  // colour alone; read by assistive technology in place of the arrow.
  longerThanRaw: 'longer than the raw reads',
  // The same, for a shorter mean length.
  shorterThanRaw: 'shorter than the raw reads',
}
