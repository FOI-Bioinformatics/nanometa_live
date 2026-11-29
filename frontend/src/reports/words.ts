// The fixed words of the Reports page. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites. Everything else the page shows (the figures' labels and
// texts, the estimate note, the chart's axis labels, window and note, the
// alerts and the sentence about those not listed, the abundance summary, the
// assembly card's titles, messages, notes, targets and reasons, and each
// pipeline report's label, description and "Not produced") is sent by the API
// and shown as sent. Keep one entry per line: the fence reads line by line.

export const WORDS = {
  /** The page's name, as the current interface's tab names it. */
  // dash: nanometa_live/app/app.py
  page: 'Reports',

  /** The Live Performance card: its title and the qualifier after it. */
  // dash: nanometa_live/app/tabs/reports_helpers.py
  livePerformance: 'Live Performance',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  realtimeRun: ' (realtime run)',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  alerts: 'Alerts',

  /** The standardized abundance card: its title, the summary after it, and the fixed columns. */
  // dash: nanometa_live/app/tabs/reports_helpers.py
  taxpasta: 'Standardized abundance (taxpasta)',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  taxpastaSummary: (summary: string) => ` - ${summary}`,
  // dash: nanometa_live/app/tabs/reports_helpers.py
  columnTaxon: 'Taxon',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  columnTotal: 'Total',

  /** The assembly card and its contig table. */
  // dash: nanometa_live/app/tabs/reports_helpers.py
  assembly: 'Assembly',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  columnContig: 'Contig',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  columnLength: 'Length',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  columnDepth: 'Depth',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  columnCircular: 'Circular',
  /** A contig's circular flag, a boolean the API sends. */
  // dash: nanometa_live/app/tabs/reports_helpers.py
  yes: 'yes',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  no: 'no',
  /** What a value the API sends as null reads in the chart's table. */
  // dash: nanometa_live/app/tabs/reports_helpers.py
  noValue: '--',

  /** The pipeline reports card, its link, and the embedded MultiQC report. */
  // dash: nanometa_live/app/tabs/reports_helpers.py
  pipelineReports: 'Pipeline Reports',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  open: 'Open',
  // dash: nanometa_live/app/tabs/reports_helpers.py
  multiqc: 'MultiQC (embedded)',
}

// Words that the current (Dash) interface does not write; each carries its
// reason. They sit outside WORDS so that the fence, which holds every entry
// of WORDS to a Dash file, does not apply to them.
export const OWN_WORDS = {
  // The error of the request this page makes; Dash makes no such request.
  reportsError: 'The Reports page could not be loaded',
  // The control that shows the chart's numbers as a table; Dash's chart has
  // hover labels and no table, which assistive technology cannot read.
  trendTable: 'The reads of each batch, as a table',
  // The embedded MultiQC report's own link; Dash offers the report's Open
  // link in the card above only.
  openInNewTab: 'Open in a new tab',
}
