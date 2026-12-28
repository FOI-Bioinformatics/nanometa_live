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
  /** The reference genomes (_create_genome_downloads_card, the genome rows, _create_remove_all_confirm_modal). */
  // dash: nanometa_live/app/layouts/preparation_layout.py
  genomesTitle: 'Reference Genomes for Confirmation Testing',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  downloaded: ' downloaded',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  missing: ' missing',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  withBlast: ' with search index',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  genomesHelp: 'Reference genomes are used to double-check species identifications. Bacterial genomes are downloaded from GTDB, other organisms from NCBI.',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  missingGenomes: 'Missing Genomes',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  downloadedGenomes: 'Downloaded Genomes',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  taxidOf: (taxid: number) => ` (taxid: ${taxid})`,
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  notDownloaded: 'Not downloaded',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  downloadGenome: 'Download genome',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  deleteGenome: 'Delete genome',
  // dash: nanometa_live/app/layouts/watchlist_layout.py
  blastDb: 'BLAST DB',
  // dash: nanometa_live/core/utils/genome_manager.py
  offlineDownload: 'Offline mode -- use Import to add genomes',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  removeAll: 'Remove All',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  removeAllHint: 'Delete all downloaded genomes and BLAST databases',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  removeAllTitle: 'Remove All Genomes',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  removeAllNote: 'Taxid mappings and watchlist configuration will not be affected.',
  /** Import Genomes (_create_import_genomes_card, _build_mapping_table). */
  // dash: nanometa_live/app/layouts/preparation_layout.py
  importTitle: 'Import Genomes',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  importIntro: 'Import reference genome files from a local folder or archive. Files named with their taxonomy ID (e.g. 562.fasta) are recognised automatically.',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  directory: 'Directory',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  directoryPlaceholder: '/path/to/genomes/',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  importFromDirectory: 'Import from Directory',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  archivePath: 'Archive path',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  archivePlaceholder: '/path/to/genomes.tar.gz',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  importFromArchive: 'Import from Archive',
  // dash: nanometa_live/app/components/config_form.py
  browse: 'Browse',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  unrecognised: 'Unrecognized Files',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  unrecognisedHelp: 'The following files could not be matched to a known organism. Enter the NCBI taxonomy ID for each file to import it (find IDs at ncbi.nlm.nih.gov/taxonomy).',
  // dash: nanometa_live/app/tabs/preparation_helpers.py
  taxidPlaceholder: 'Database ID',
  // dash: nanometa_live/app/layouts/preparation_layout.py
  importMapped: 'Import Mapped',
  /** The link at the page's end. */
  // dash: nanometa_live/app/layouts/watchlist_preparation_layout.py
  openDeployment: 'Moving to another computer or cloning this setup? Open Deployment',
}

// Words that the current (Dash) interface does not write; each carries its
// reason.
export const OWN_WORDS = {
  // Dash's tab is "Watchlist & Preparation"; the new interface has a page for each half, named as in the navigation.
  page: 'Preparation',
  // GET /preparation failed and nothing was received; Dash reads the preparation state in process.
  preparationError: 'The Preparation page could not be read.',
  // Accessible names of the notice regions beside each section that writes; Dash's toasts have none.
  readinessNotices: 'Readiness notices',
  // As above, for the database section's override.
  databaseNotices: 'Database notices',
  // As above, for the deletes of the reference genomes.
  genomeNotices: 'Genome notices',
  // Accessible name of the region of a genome download's job; Dash shows it in a dialog.
  downloadNotices: 'Genome download task',
  // Accessible name of the region of a genome import's job; Dash's result area has none.
  importNotices: 'Genome import task',
  // Accessible name of the Prepare sequence's job region; Dash's progress area has none.
  runNotices: 'Preparation task',
  // Accessible name of the list of stages; Dash's numbered list has none.
  stages: 'Preparation stages',
  // Runs every stage; Dash's wizard, which named it so, was removed (plan 4f), and Dash's Run Preparation card reads "Start Preparation".
  runAll: 'Run All Steps',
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

  // Accessible name of the genome counts; Dash's counts row has none.
  genomeCounts: 'Genome counts',
  // Accessible name of the shown genome list; Dash's lists are unnamed boxes.
  genomeRows: 'Genomes',
  // Accessible name of the choice between the two lists; Dash shows both lists at once.
  genomeList: 'Genome list',
  // Accessible name of a row's Download; Dash's icon button carries its title only.
  downloadOf: (name: string) => `Download the genome of ${name}`,
  // Accessible name of a row's Delete; Dash's icon button carries its title only.
  deleteOf: (name: string) => `Delete the genome of ${name}`,
  // The confirmation of a single delete; Dash deletes a genome without asking.
  deleteOneText: (name: string, taxid: number) => `The genome of ${name} (taxid ${taxid}) and its BLAST database will be deleted.`,
  // The confirming button of a single delete; Dash has no such dialog.
  deleteConfirm: 'Delete',
  // A present genome without a BLAST database; Dash fades the BLAST DB badge, which a screen reader cannot see.
  noBlastDb: 'BLAST DB not built',
  // Column headers of the unrecognised files; Dash's rows have no header.
  fileColumn: 'File',
  // As above.
  taxidColumn: 'Taxid',
  // Accessible name of a file's taxid box; Dash's boxes carry a placeholder only.
  taxidFor: (name: string) => `Taxid of ${name}`,
}

/** The override's two choices, in Dash's order, as the values the API takes and their labels. */
export const TAXID_OPTIONS = [
  ['true', WORDS.ncbiCompatible], ['false', WORDS.databaseLocal],
] as const

export const NOMENCLATURE_OPTIONS = [
  ['ncbi', WORDS.ncbiNomenclature], ['gtdb', WORDS.gtdbNomenclature], ['unknown', WORDS.unknownNomenclature],
] as const
