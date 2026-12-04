// Fixed words of the Preparation page that the current (Dash) interface
// writes, each under a line `// dash: <file>` naming the file that writes it
// (tests/test_frontend_words_match_dash.py). Every sentence about the data
// (each stage's label, level label, record sentence and details, what is on
// disk for it, the database's profile, mapping count and coverage warnings,
// the readiness rows, what runs, a job's progress and outcome and every
// refusal) comes from the API and is shown as sent. Keep one entry per line:
// the fence reads line by line.

export const WORDS = {
  /** The readiness checklist (build_readiness_checklist_card, render_readiness_checklist). */
  // dash: nanometa_live/app/layouts/preparation_layout.py
  readinessTitle: 'Readiness Checklist',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  checkEverything: 'Check Everything',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  noChecks: 'Run a readiness check to see results.',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  pass: 'PASS',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  fix: 'Fix',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  fixTitle: (name: string) => `Scroll to ${name} section`,
  // dash: nanometa_live/app/tabs/preparation_tab.py
  openConfiguration: 'Open Configuration',
  /** The Prepare sequence (build_run_preparation_card, the wizard's Run and Run All). */
  // dash: nanometa_live/app/layouts/preparation_layout.py
  runTitle: 'Run Preparation',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  runIntro: 'Run all eight preparation stages in order:',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  skipExisting: 'Skip already-completed steps',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  runAll: 'Run All Steps',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  run: 'Run',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  cancel: 'Cancel',
  /** The database section (_create_rescan_db_card, _profile_override_block). */
  // dash: nanometa_live/app/layouts/preparation_layout.py
  databaseTitle: 'Verify Watchlist Against Database',
  // dash: nanometa_live/app/tabs/preparation_tab.py
  lastScan: (at: string) => `Last scan: ${at}`,
  // dash: nanometa_live/app/tabs/preparation_tab.py
  lastScanNever: 'Last scan: Never',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  overrideTitle: 'Taxonomy profile override',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  overrideHelp: 'Detection is automatic; set this only when the detected profile above is wrong for your database build. The override persists across scans until cleared.',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  taxonomyIds: 'Taxonomy IDs',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  ncbiCompatible: 'NCBI-compatible (trust raw taxids)',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  databaseLocal: 'Database-local (match by name only)',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  organismNames: 'Organism names',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  ncbiNomenclature: 'NCBI nomenclature',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  gtdbNomenclature: 'GTDB nomenclature',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  unknownNomenclature: 'Unknown (query both)',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  applyOverride: 'Apply Override',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  clear: 'Clear',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  clearTitle: 'Remove the override and return to automatic detection',
}

// Words that the current (Dash) interface does not write; each carries its
// reason.
export const OWN_WORDS = {
  // Dash's tab is "Watchlist & Preparation"; the new interface has a page for each half, named as in the navigation.
  page: 'Preparation',
  // GET /preparation failed and nothing was received; Dash reads the preparation state in process.
  preparationError: 'The Preparation page could not be read.',
  // Accessible name of the page's notice region; Dash's toasts have none.
  notices: 'Preparation notices',
  // Accessible name of the Prepare sequence's job region; Dash's progress area has none.
  runNotices: 'Preparation task',
  // Accessible name of the list of stages; Dash's numbered list has none.
  stages: 'Preparation stages',
  // Accessible name of a stage's Run; Dash's wizard reads "Run" in every step.
  runStage: (label: string) => `Run ${label}`,
  // When a stage's last record was written; Dash shows no time per stage.
  finished: (at: string) => `finished ${at}`,
  // GET /run/readiness failed and nothing was received; Dash reads the readiness state in process.
  readinessError: 'The readiness checklist could not be read.',
  // Accessible name of the readiness rows; Dash's rows have none.
  readinessRows: 'Readiness checks',
  // The configured database by its folder name (no path is sent); Dash shows the path on the Configuration tab.
  databaseFolder: 'Database folder',
  // Closes a notice; Dash's toasts close by themselves.
  closeNotice: 'Close notice',
  // No answer, or an answer that is neither a change nor a refusal; Dash prepares in process.
  requestFailed: 'The request could not be completed. Reload the page to see the preparation as it is.',
  // A job's record could not be read and the server gave no sentence; Dash follows its jobs in process.
  jobUnreadable: 'The state of this task could not be read.',
}

/** The override's two choices, in Dash's order, as the values the API takes and their labels. */
export const TAXID_OPTIONS = [
  ['true', WORDS.ncbiCompatible], ['false', WORDS.databaseLocal],
] as const

export const NOMENCLATURE_OPTIONS = [
  ['ncbi', WORDS.ncbiNomenclature], ['gtdb', WORDS.gtdbNomenclature], ['unknown', WORDS.unknownNomenclature],
] as const
