// The fixed words of the Pathogen Report dialog. Words that the current (Dash)
// interface writes are reproduced exactly, each under a line
// `// dash: <file>` naming the file that writes it;
// tests/test_frontend_words_match_dash.py fails when an entry's text is not in
// the file it cites. Everything about the organism (the threat label and its
// meaning, name, common name, annotation, category, biosafety level, the
// abundance text, the read-support word and its explanation, the action,
// the notes, the name check, the sample texts, the lineage, the validation
// badge, the reference labels and the time) is sent by the API and shown as
// sent. Keep one entry per line: the fence reads line by line.

export const WORDS = {
  /** The dialog's title. */
  // dash: nanometa_live/app/app.py
  title: 'Pathogen Report',
  /** Under the read count. */
  // dash: nanometa_live/app/app.py
  sequencesDetected: 'sequences detected',
  /** The biosafety-level badge's title. */
  // dash: nanometa_live/app/app.py
  bslTitle: 'Biosafety containment level required for handling this organism (BSL-1 = low risk, BSL-4 = highest risk)',
  /** The detection details card. */
  // dash: nanometa_live/app/app.py
  detectionDetails: 'Detection Details',
  // dash: nanometa_live/app/app.py
  abundance: 'Abundance',
  // dash: nanometa_live/app/app.py
  readSupport: 'Read support',
  // dash: nanometa_live/app/app.py
  taxonomyId: 'Taxonomy ID',
  /** What a figure the report does not carry reads (no reads, no taxid). */
  // dash: nanometa_live/app/tabs/dashboard_render.py
  notAvailable: 'N/A',
  /** The action alert's heading. */
  // dash: nanometa_live/app/app.py
  recommendedAction: 'Recommended Action',
  /** The notes card and the rows of its detection metadata. */
  // dash: nanometa_live/app/app.py
  additionalInformation: 'Additional Information',
  /** The time the report was built (parity row DASH-28: Dash labelled it "Reported"). */
  // dash: nanometa_live/app/tabs/dashboard_render.py
  reportGenerated: 'Report generated',
  // dash: nanometa_live/app/tabs/dashboard_render.py
  nameCheck: 'Name check',
  // dash: nanometa_live/app/tabs/dashboard_render.py
  detectedIn: 'Detected in',
  // dash: nanometa_live/app/tabs/dashboard_render.py
  acrossSamples: 'Across samples',
  // dash: nanometa_live/app/tabs/dashboard_render.py
  lineage: 'Lineage',
  // dash: nanometa_live/app/tabs/dashboard_render.py
  gtdbLineage: 'GTDB lineage',
  /** One sample as the "Detected in" text names it (a negative control is named so, with its mark). */
  // dash: nanometa_live/viewmodels/pathogen_report.py
  sampleReads: (name: string, reads: string) => `${name} (${reads} reads)`,
  /** The references' label. */
  // dash: nanometa_live/app/tabs/dashboard_render.py
  references: 'References',
  /** The footer's controls. */
  // dash: nanometa_live/app/app.py
  goToValidation: 'View in Validation',
  // dash: nanometa_live/app/app.py
  printReport: 'Print Report',
  // dash: nanometa_live/app/app.py
  close: 'Close',
}

// Words that the current (Dash) interface does not write; each carries its
// reason. They sit outside WORDS so that the fence, which holds every entry
// of WORDS to a Dash file, does not apply to them.
export const OWN_WORDS = {
  // The confirmatory BLAST/minimap2 badge the alert card shows; Dash's dialog
  // shows no validation (the view carries it since plan 3b Task 5).
  validation: 'Confirmatory validation',
  // Which sample the read count is of. Dash's count follows the selected
  // sample without saying so, beside samples listed over all of them.
  sampleOf: (sample: string) => `Sample: ${sample}`,
  // Error texts of the request this dialog makes; Dash makes no request.
  loadError: 'The pathogen report could not be loaded',
  // The answer to a 404 that carries no sentence of its own.
  gone: 'This report is no longer available.',
}
